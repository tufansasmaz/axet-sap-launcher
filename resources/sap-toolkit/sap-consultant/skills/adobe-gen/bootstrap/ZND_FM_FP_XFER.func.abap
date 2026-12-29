FUNCTION znd_fm_fp_xfer
  IMPORTING
    VALUE(iv_mode) TYPE char10 DEFAULT 'EXPORT'
    VALUE(iv_kind) TYPE char10 DEFAULT 'FORM'
    VALUE(iv_name) TYPE fpname
    VALUE(iv_xml_base64) TYPE string OPTIONAL
    VALUE(iv_devclass) TYPE devclass DEFAULT '$TMP'
    VALUE(iv_transport) TYPE trkorr OPTIONAL
    VALUE(iv_language) TYPE langu DEFAULT sy-langu
  EXPORTING
    VALUE(ev_rc) TYPE i
    VALUE(ev_message) TYPE string
    VALUE(ev_xml_base64) TYPE string.

* Adobe form (SFPF) / interface (SFPI) whole, as SAP serialises it: the way abapGit
* carries them (CL_FP_HELPER=>CONVERT_*_TO_XSTRING and back). The interface keeps every
* parameter, its global data, initialization code and types; the form its context with
* conditions, its layout and its interface name. ADT does not know either type.
*
* IV_MODE
*   EXPORT  IV_KIND FORM or INTERFACE, IV_NAME -> EV_XML_BASE64 (the object, base64)
*   IMPORT  IV_XML_BASE64 -> a NEW object IV_NAME in IV_DEVCLASS (IV_TRANSPORT for a
*           transportable package; never invented by the caller), saved and activated.
*           An existing name is refused, never overwritten. Names inside the XML (the
*           interface of a form, DDIC types) are the caller's to translate beforehand.
* Z/Y names only for IMPORT. Activation goes through CL_FP_WB_HELPER, the dialog-free
* path ZND_FM_ADOBE_GEN found (a workbench activate sends a dynpro and fails over RFC).
* EV_RC: 0 done, 4 written but not activated or not generated, 8 refused or failed.

  DATA: lv_xstr    TYPE xstring,
        lo_form    TYPE REF TO if_fp_form,
        lo_intf    TYPE REF TO if_fp_interface,
        lo_wb_form TYPE REF TO if_fp_wb_form,
        lo_wb_intf TYPE REF TO if_fp_wb_interface,
        lv_step    TYPE string.

  CLEAR: ev_rc, ev_message, ev_xml_base64.

  IF iv_kind <> 'FORM' AND iv_kind <> 'INTERFACE'.
    ev_rc = 8.
    ev_message = |IV_KIND { iv_kind }: FORM or INTERFACE|.
    RETURN.
  ENDIF.

  IF iv_mode = 'EXPORT'.
    TRY.
        IF iv_kind = 'FORM'.
          lo_wb_form = cl_fp_wb_form=>load( i_name = iv_name i_dark = abap_true ).
          lo_form ?= lo_wb_form->get_object( ).
          lv_xstr = cl_fp_helper=>convert_form_to_xstring( lo_form ).
          lo_wb_form->free( ).
        ELSE.
          lo_wb_intf = cl_fp_wb_interface=>load( i_name = iv_name ).
          lo_intf ?= lo_wb_intf->get_object( ).
          lv_xstr = cl_fp_helper=>convert_interface_to_xstring( lo_intf ).
          lo_wb_intf->free( ).
        ENDIF.
      CATCH cx_root INTO DATA(lx_exp).
        ev_rc = 8.
        ev_message = |EXPORT { iv_kind } { iv_name }: { lx_exp->get_text( ) }|.
        RETURN.
    ENDTRY.
    ev_xml_base64 = cl_http_utility=>encode_x_base64( lv_xstr ).
    ev_message = |EXPORT { iv_kind } { iv_name }: { xstrlen( lv_xstr ) } bytes|.
    RETURN.
  ENDIF.

  IF iv_mode <> 'IMPORT'.
    ev_rc = 8.
    ev_message = |IV_MODE { iv_mode }: EXPORT or IMPORT|.
    RETURN.
  ENDIF.

* ---- IMPORT: every refusal before anything is created -------------------------
  IF iv_name IS INITIAL OR NOT ( iv_name CP 'Z*' OR iv_name CP 'Y*' ).
    ev_rc = 8.
    ev_message = |Only a Z/Y name is written: { iv_name }|.
    RETURN.
  ENDIF.
  IF iv_xml_base64 IS INITIAL.
    ev_rc = 8.
    ev_message = 'IV_XML_BASE64 is empty'.
    RETURN.
  ENDIF.
  IF iv_devclass(1) <> '$' AND iv_transport IS INITIAL.
    ev_rc = 8.
    ev_message = |Package { iv_devclass } is transportable: IV_TRANSPORT is required (ask, never invent)|.
    RETURN.
  ENDIF.
  SELECT SINGLE name FROM fplayout WHERE name = @iv_name INTO @DATA(lv_f_exists).
  IF sy-subrc = 0.
    ev_rc = 8.
    ev_message = |{ iv_name } already exists as a form: nothing written|.
    RETURN.
  ENDIF.
  SELECT SINGLE name FROM fpinterface WHERE name = @iv_name INTO @DATA(lv_i_exists).
  IF sy-subrc = 0.
    ev_rc = 8.
    ev_message = |{ iv_name } already exists as an interface: nothing written|.
    RETURN.
  ENDIF.

  TRY.
      lv_step = 'DECODE'.
      lv_xstr = cl_http_utility=>decode_x_base64( iv_xml_base64 ).
      IF iv_kind = 'FORM'.
        lv_step = 'CONVERT'.
        lo_form = cl_fp_helper=>convert_xstring_to_form( i_xstring = lv_xstr i_language = iv_language ).
        lv_step = 'CREATE'.
        lo_wb_form = cl_fp_wb_form=>create( i_name     = iv_name
                                            i_form     = lo_form
                                            i_devclass = iv_devclass
                                            i_ordernum = iv_transport
                                            i_dark     = abap_true ).
        lv_step = 'SAVE'.
        lo_wb_form->save( ).
        lo_wb_form->free( ).
        lv_step = 'ACTIVATE'.
        cl_fp_wb_helper=>form_activate( i_name = CONV e071-obj_name( iv_name ) ).
      ELSE.
        lv_step = 'CONVERT'.
        lo_intf = cl_fp_helper=>convert_xstring_to_interface( i_xstring = lv_xstr i_language = iv_language ).
        lv_step = 'CREATE'.
        lo_wb_intf = cl_fp_wb_interface=>create( i_name      = iv_name
                                                 i_interface = lo_intf
                                                 i_devclass  = iv_devclass
                                                 i_ordernum  = iv_transport ).
        lv_step = 'SAVE'.
        lo_wb_intf->save( ).
        lo_wb_intf->free( ).
        lv_step = 'ACTIVATE'.
        cl_fp_wb_helper=>interface_activate( i_name = CONV e071-obj_name( iv_name ) ).
      ENDIF.
    CATCH cx_root INTO DATA(lx_imp).
      ev_rc = 8.
      IF lv_step = 'ACTIVATE'.
        ev_rc = 4.
      ENDIF.
      ev_message = |IMPORT { iv_kind } { iv_name } [{ lv_step }]: { lx_imp->get_text( ) }|.
      RETURN.
  ENDTRY.

  ev_message = |IMPORT { iv_kind } { iv_name }: saved and activated in { iv_devclass }|.
  IF iv_kind = 'FORM'.
    TRY.
        cl_fp_wb_form=>generate( i_name = iv_name ).
      CATCH cx_root INTO DATA(lx_gen).
        ev_rc = 4.
        ev_message = |{ ev_message }; generate skipped ({ lx_gen->get_text( ) }), SFP generates it on first use|.
    ENDTRY.
  ENDIF.

ENDFUNCTION.
