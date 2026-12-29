FUNCTION znd_fm_form_pdf
  IMPORTING
    VALUE(iv_form) TYPE fpname
    VALUE(iv_param) TYPE char30
    VALUE(iv_type) TYPE char30
    VALUE(iv_values) TYPE string OPTIONAL
    VALUE(iv_param2) TYPE char30 OPTIONAL
    VALUE(iv_type2) TYPE char30 OPTIONAL
    VALUE(iv_values2) TYPE string OPTIONAL
    VALUE(iv_country) TYPE land1 DEFAULT 'TR'
  EXPORTING
    VALUE(ev_rc) TYPE i
    VALUE(ev_message) TYPE string
    VALUE(ev_pdf_b64) TYPE string.

* Bir Adobe formunu verilen deger(ler)le ADS'den gecirip PDF'i base64
* dondurur. Yazici, spool ve classrun yok (GETPDF). adobe-gen'in "form
* bitti mi" sorusunun tek olcusu PDF'tir; bu FM o olcuyu tek cagriya indirir.
* MUSTERI-Q DEV'deki ekip kopyasindan alindi (2026), iki ekle:
*   - IV_PARAM2/IV_TYPE2/IV_VALUES2: ikinci arayuz parametresi. Tip bir
*     TABLO tipi ise IV_VALUES2 satirlari '#' ile ayrilir
*     ("ALAN=1|ALAN2=x#ALAN=2|ALAN2=y"); yapi ise tek satir gibi okunur.
*   - DOCPARAMS'a ulke de yazilir: dil tek basina verildiginde ADS'nin
*     BOS sayfa dondurdugu olculdu (adobe-gen SKILL.md, sorun tablosu).
* Yalniz Z/Y formu calistirir: test icindir, standart form ciktisi degil.
* Hicbir sey yazmaz; veritabanina dokunmaz.
*
* IV_VALUES: "ALAN=deger|ALAN=deger" (yapi bileseni adi buyuk harf).
* EV_RC: 0 PDF var | 4 PDF bos | 8 cagri/tip/form hatasi.

  DATA: lv_fm       TYPE rs38l_fnam,
        lr_data     TYPE REF TO data,
        lr_data2    TYPE REF TO data,
        ls_outpar   TYPE sfpoutputparams,
        ls_docpar   TYPE sfpdocparams,
        ls_out      TYPE fpformoutput,
        lt_ptab     TYPE abap_func_parmbind_tab,
        lt_etab     TYPE abap_func_excpbind_tab,
        lv_close_rc TYPE i,
        lv_skipped  TYPE string,
        lv_name     TYPE string,
        lv_val      TYPE string,
        lt_kv       TYPE STANDARD TABLE OF string.
* Doldurulacak her yapi (parametre ya da tablo satiri) ve onun metni.
  TYPES: BEGIN OF ty_fill,
           ref  TYPE REF TO data,
           text TYPE string,
         END OF ty_fill.
  DATA lt_fill TYPE STANDARD TABLE OF ty_fill WITH EMPTY KEY.
  FIELD-SYMBOLS: <ls2> TYPE any,
                 <lt2> TYPE STANDARD TABLE,
                 <lw2> TYPE any,
                 <lst> TYPE any,
                 <lf>  TYPE any.

  CLEAR: ev_rc, ev_message, ev_pdf_b64.

  IF iv_form(1) <> 'Z' AND iv_form(1) <> 'Y'.
    ev_rc = 8.
    ev_message = |Yalniz Z/Y formu calistirilir: { iv_form }|.
    RETURN.
  ENDIF.

  TRY.
      CREATE DATA lr_data TYPE (iv_type).
    CATCH cx_sy_create_data_error.
      ev_rc = 8.
      ev_message = |Tip bulunamadi: { iv_type }|.
      RETURN.
  ENDTRY.
  APPEND VALUE #( ref = lr_data text = iv_values ) TO lt_fill.

  IF iv_param2 IS NOT INITIAL.
    TRY.
        CREATE DATA lr_data2 TYPE (iv_type2).
      CATCH cx_sy_create_data_error.
        ev_rc = 8.
        ev_message = |Tip bulunamadi: { iv_type2 }|.
        RETURN.
    ENDTRY.
    ASSIGN lr_data2->* TO <ls2>.
    DATA(lo_descr) = cl_abap_typedescr=>describe_by_data( <ls2> ).
    IF lo_descr->kind = cl_abap_typedescr=>kind_table.
      ASSIGN lr_data2->* TO <lt2>.
      SPLIT iv_values2 AT '#' INTO TABLE DATA(lt_rows).
      LOOP AT lt_rows INTO DATA(lv_rowtxt).
        APPEND INITIAL LINE TO <lt2> ASSIGNING <lw2>.
        APPEND VALUE #( ref = REF #( <lw2> ) text = lv_rowtxt ) TO lt_fill.
      ENDLOOP.
    ELSE.
      APPEND VALUE #( ref = lr_data2 text = iv_values2 ) TO lt_fill.
    ENDIF.
  ENDIF.

* "ALAN=deger|ALAN=deger" -> yapinin bilesenleri. Tipte olmayan ad atlanir
* ve EV_MESSAGE'da soylenir: yanlis yazilmis bir ad sessizce bos kalmasin.
  LOOP AT lt_fill INTO DATA(ls_fill).
    ASSIGN ls_fill-ref->* TO <lst>.
    SPLIT ls_fill-text AT '|' INTO TABLE lt_kv.
    LOOP AT lt_kv INTO DATA(lv_kv).
      CHECK lv_kv IS NOT INITIAL.
      SPLIT lv_kv AT '=' INTO lv_name lv_val.
      TRANSLATE lv_name TO UPPER CASE.
      CONDENSE lv_name.
      ASSIGN COMPONENT lv_name OF STRUCTURE <lst> TO <lf>.
      IF sy-subrc = 0.
        <lf> = lv_val.
      ELSE.
        lv_skipped = |{ lv_skipped } { lv_name }|.
      ENDIF.
    ENDLOOP.
  ENDLOOP.

  TRY.
      CALL FUNCTION 'FP_FUNCTION_MODULE_NAME'
        EXPORTING
          i_name     = iv_form
        IMPORTING
          e_funcname = lv_fm
        EXCEPTIONS
          error_message = 98
          OTHERS        = 99.
      IF sy-subrc <> 0.
        ev_rc = 8.
        MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO ev_message.
        ev_message = |Form modulu bulunamadi (form aktif mi?): { ev_message }|.
        RETURN.
      ENDIF.
    CATCH cx_fp_api_repository cx_fp_api_usage cx_fp_api_internal INTO DATA(lx_fm).
      ev_rc = 8.
      ev_message = |Form modulu bulunamadi (form aktif mi?): { lx_fm->get_text( ) }|.
      RETURN.
  ENDTRY.

  ls_outpar-getpdf   = abap_true.
  ls_outpar-nodialog = abap_true.
  CALL FUNCTION 'FP_JOB_OPEN'
    CHANGING
      ie_outputparams = ls_outpar
    EXCEPTIONS
      error_message   = 98
      OTHERS          = 99.
  IF sy-subrc <> 0.
    ev_rc = 8.
    ev_message = |FP_JOB_OPEN subrc { sy-subrc } { sy-msgid }{ sy-msgno } { sy-msgv1 }|.
    RETURN.
  ENDIF.

  ls_docpar-langu   = sy-langu.
  ls_docpar-country = iv_country.
  APPEND VALUE #( name = '/1BCDWB/DOCPARAMS' kind = abap_func_exporting value = REF #( ls_docpar ) ) TO lt_ptab.
  APPEND VALUE #( name = iv_param kind = abap_func_exporting value = lr_data ) TO lt_ptab.
  IF iv_param2 IS NOT INITIAL.
    APPEND VALUE #( name = iv_param2 kind = abap_func_exporting value = lr_data2 ) TO lt_ptab.
  ENDIF.
  APPEND VALUE #( name = '/1BCDWB/FORMOUTPUT' kind = abap_func_importing value = REF #( ls_out ) ) TO lt_ptab.
  INSERT VALUE #( name = 'USAGE_ERROR' value = 1 ) INTO TABLE lt_etab.
  INSERT VALUE #( name = 'SYSTEM_ERROR' value = 2 ) INTO TABLE lt_etab.
  INSERT VALUE #( name = 'INTERNAL_ERROR' value = 3 ) INTO TABLE lt_etab.
  INSERT VALUE #( name = 'OTHERS' value = 4 ) INTO TABLE lt_etab.

  TRY.
      CALL FUNCTION lv_fm
        PARAMETER-TABLE lt_ptab
        EXCEPTION-TABLE lt_etab.
      ev_rc = sy-subrc.
    CATCH cx_root INTO DATA(lx_call).
      ev_rc = 8.
      ev_message = |Cagri hatasi (parametre adi/tipi arayuzle uyusuyor mu?): { lx_call->get_text( ) }|.
  ENDTRY.

  CALL FUNCTION 'FP_JOB_CLOSE'
    EXCEPTIONS
      error_message = 98
      OTHERS        = 99.
  lv_close_rc = sy-subrc.

  IF ev_rc <> 0.
    IF ev_message IS INITIAL.
      ev_message = |Form cagrisi rc={ ev_rc } { sy-msgid }{ sy-msgno } { sy-msgv1 } { sy-msgv2 }|.
    ENDIF.
    RETURN.
  ENDIF.

  IF ls_out-pdf IS INITIAL.
    ev_rc = 4.
    ev_message = |PDF bos (job_close rc={ lv_close_rc })|.
    RETURN.
  ENDIF.

  CALL FUNCTION 'SCMS_BASE64_ENCODE_STR'
    EXPORTING
      input  = ls_out-pdf
    IMPORTING
      output = ev_pdf_b64
    EXCEPTIONS
      error_message = 98
      OTHERS        = 99.
  IF sy-subrc <> 0.
    ev_rc = 8.
    MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO ev_message.
    ev_message = |PDF base64 cevrilemedi: { ev_message }|.
    CLEAR ev_pdf_b64.
    RETURN.
  ENDIF.
  ev_message = |PDF uretildi { xstrlen( ls_out-pdf ) } byte|.
  IF lv_skipped IS NOT INITIAL.
    ev_message = |{ ev_message }; tipte olmayan alan(lar) atlandi:{ lv_skipped }|.
  ENDIF.

ENDFUNCTION.
