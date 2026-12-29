FUNCTION znd_fm_screen_fields
  IMPORTING
    VALUE(iv_program) TYPE scrhprog
    VALUE(iv_dynpro) TYPE scrfdynnr DEFAULT '0100'
    VALUE(iv_transport) TYPE trkorr OPTIONAL
    VALUE(iv_title) TYPE rsmpe_titt-text DEFAULT 'Ekran'
    VALUE(iv_fields) TYPE string OPTIONAL
    VALUE(iv_lines) TYPE i DEFAULT 20
    VALUE(iv_columns) TYPE i DEFAULT 100
    VALUE(iv_mode) TYPE char10 DEFAULT 'WRITE_FULL'
    VALUE(iv_recreate) TYPE char1 DEFAULT ' '
    VALUE(iv_subscreen) TYPE char1 DEFAULT ' '
  EXPORTING
    VALUE(ev_rc) TYPE i
    VALUE(ev_message) TYPE string.

* Flexible classic Dynpro generator (free layout). RFC-enabled; called over
* /sap/bc/soap/rfc (dialog context; classrun/ADT answer "400 Session Timed
* Out").
*
* IV_MODE: WRITE_FULL (generate) / READ (inspect) / DELETE (remove).
*
* IV_FIELDS: rows are separated by '|', columns by ';'. The mandatory columns
* are the same as the engine's layout format:
*   FRAME;name;title;line;column[;length[;height]]
*   TEXT;name;text;line;column
*   RADIO;name;line;column;group
*   CHECK;name;line;column
*   TEMPL;name;line;column;length[;visible_length[;I|O]]
*   CUST;name;line;column;height;length
*   PUSH;name;fcode;text;line;column[;length]
* For TEXT and PUSH a name of '-' generates LBLn / BTNn from the row number.
*
* Any row can carry trailing KEY=VALUE columns. KEY is a component name of the
* screen field structure (RPY_DYFATC), so every attribute can be passed without
* a code change: REQU_ENTRY=O (required; its values are N, blank, R, O - an X is
* not a value), UP_LOWER=X (lower case),
* VISLENGTH=20, INVISIBLE=X, LEAD_ZEROS=X, GROUP1=ABC, FIXED_FONT=X and the like.
* An unknown key is not skipped silently; it is counted in EV_MESSAGE.
*
* The root container row ('SCREEN'/'SCREEN') MUST NOT be removed: without it
* RPY_DYNPRO_INSERT answers rc=0 but writes none of the fields.

  DATA: ls_header  TYPE rpy_dyhead,
        lt_cont    TYPE dycatt_tab,
        lt_f2c     TYPE dyfatc_tab,
        ls_f2c     TYPE LINE OF dyfatc_tab,
        lt_flow    TYPE STANDARD TABLE OF rpy_dyflow,
        ls_flow    TYPE rpy_dyflow,
        lt_native  TYPE STANDARD TABLE OF d021s,
        ls_native  TYPE d021s,
        lt_rows    TYPE STANDARD TABLE OF string,
        lt_cols    TYPE STANDARD TABLE OF string,
        lt_pos     TYPE STANDARD TABLE OF string,
        lt_attr    TYPE STANDARD TABLE OF string,
        lv_row     TYPE string,
        lv_col     TYPE string,
        lv_key     TYPE string,
        lv_val     TYPE string,
        lv_off     TYPE i,
        lv_cnt     TYPE i,
        lv_need    TYPE i,
        lv_kind    TYPE string,
        lv_p1      TYPE string,
        lv_p2      TYPE string,
        lv_idx     TYPE i VALUE 0,
        lv_bad     TYPE i,
        lv_badrows TYPE string,
        lv_del_rc  TYPE i.

  FIELD-SYMBOLS <lv_component> TYPE any.

  CLEAR: ev_rc, ev_message.

*--- READ: inspect only ---------------------------------------------------
  IF iv_mode = 'READ'.
    CALL FUNCTION 'RPY_DYNPRO_READ'
      EXPORTING
        progname              = iv_program
        dynnr                 = iv_dynpro
        suppress_exist_checks = 'X'
        suppress_corr_checks  = 'X'
      IMPORTING
        header                = ls_header
      TABLES
        containers            = lt_cont
        fields_to_containers  = lt_f2c
        flow_logic            = lt_flow
        fields_list           = lt_native
      EXCEPTIONS
        error_message         = 98
        OTHERS                = 99.
    ev_rc = sy-subrc.
    ev_message = |RPY_DYNPRO_READ subrc={ sy-subrc } type={ ls_header-type } ext_fields={ lines( lt_f2c ) } native={ lines( lt_native ) }|.
    LOOP AT lt_f2c INTO ls_f2c.
      ev_message = ev_message && | [{ ls_f2c-type } { ls_f2c-name } L{ ls_f2c-line } C{ ls_f2c-column } len={ ls_f2c-length } vis={ ls_f2c-vislength }|
                 && |{ COND string( WHEN ls_f2c-input_fld = 'X' THEN ' in' ) }|
                 && |{ COND string( WHEN ls_f2c-requ_entry = 'O' THEN ' req' ) }|
                 && |{ COND string( WHEN ls_f2c-push_fcode IS NOT INITIAL THEN | fc={ ls_f2c-push_fcode }| ) }]|.
    ENDLOOP.
    LOOP AT lt_native INTO ls_native.
      ev_message = ev_message && | N[{ ls_native-fnam } t={ ls_native-type } L{ ls_native-line } C{ ls_native-coln } len={ ls_native-leng }]|.
    ENDLOOP.
    RETURN.
  ENDIF.

*--- DELETE: remove the dynpro only ---------------------------------------
  IF iv_mode = 'DELETE'.
    CALL FUNCTION 'RS_SCRP_DELETE'
      EXPORTING
        dynnr           = iv_dynpro
        progname        = iv_program
        suppress_checks = 'X'
        with_popup      = space
      CHANGING
        corrnum         = iv_transport
      EXCEPTIONS
        error_message   = 98
        OTHERS          = 99.
    ev_rc = sy-subrc.
    ev_message = |Dynpro { iv_program }/{ iv_dynpro } { COND string( WHEN ev_rc = 0 THEN 'silindi' ELSE |silinemedi rc={ ev_rc }| ) }|.
    RETURN.
  ENDIF.

  IF iv_mode <> 'WRITE_FULL'.
    ev_rc = 8.
    ev_message = |Bilinmeyen IV_MODE '{ iv_mode }' - WRITE_FULL / READ / DELETE|.
    RETURN.
  ENDIF.

*--- WRITE_FULL: header, flow logic, root container -----------------------
  ls_header-program    = iv_program.
  ls_header-screen     = iv_dynpro.
  ls_header-language   = sy-langu.
  ls_header-descript   = iv_title.
  ls_header-type       = COND #( WHEN iv_subscreen = 'X' THEN 'I' ELSE 'N' ).
  ls_header-nextscreen = iv_dynpro.
  ls_header-lines      = iv_lines.
  ls_header-columns    = iv_columns.

  ls_flow-line = 'PROCESS BEFORE OUTPUT.'.
  APPEND ls_flow TO lt_flow.
  IF iv_subscreen <> 'X'.
    ls_flow-line = |  MODULE status_{ iv_dynpro }.|.
    APPEND ls_flow TO lt_flow.
  ENDIF.
  ls_flow-line = 'PROCESS AFTER INPUT.'.
  APPEND ls_flow TO lt_flow.
  IF iv_subscreen <> 'X'.
    ls_flow-line = |  MODULE user_command_{ iv_dynpro }.|.
    APPEND ls_flow TO lt_flow.
  ENDIF.

  APPEND VALUE #( type = 'SCREEN' name = 'SCREEN' ) TO lt_cont.

  IF iv_recreate = 'X'.
    CALL FUNCTION 'RS_SCRP_DELETE'
      EXPORTING
        dynnr           = iv_dynpro
        progname        = iv_program
        suppress_checks = 'X'
        with_popup      = space
      CHANGING
        corrnum         = iv_transport
      EXCEPTIONS
        error_message   = 98
        OTHERS          = 99.
    lv_del_rc = sy-subrc.   " not fatal: a first write has nothing to delete; reported below
  ENDIF.

  SPLIT iv_fields AT '|' INTO TABLE lt_rows.
  LOOP AT lt_rows INTO lv_row.
    CONDENSE lv_row.
    CHECK lv_row IS NOT INITIAL.
    CLEAR: lt_cols, lt_pos, lt_attr.
    SPLIT lv_row AT ';' INTO TABLE lt_cols.
    lv_cnt  = lines( lt_cols ).
    lv_kind = to_upper( lt_cols[ 1 ] ).
    lv_need = SWITCH i( lv_kind WHEN 'FRAME' THEN 5 WHEN 'TEXT' THEN 5
                                WHEN 'RADIO' THEN 5 WHEN 'TEMPL' THEN 5
                                WHEN 'CHECK' THEN 4 WHEN 'CUST'  THEN 6
                                WHEN 'PUSH'  THEN 6 ELSE 0 ).
    IF lv_need = 0 OR lv_cnt < lv_need.
      lv_bad = lv_bad + 1.
      lv_badrows = |{ lv_badrows } [{ lv_row }]|.
      CONTINUE.
    ENDIF.

*   Columns after the mandatory ones: KEY=VALUE is an attribute, anything else
*   is an ordered optional column.
    LOOP AT lt_cols INTO lv_col FROM lv_need + 1. "#R011 the columns of one row, a handful of entries
      lv_off = find( val = lv_col sub = '=' ).
      IF lv_off > 0 AND to_upper( substring( val = lv_col len = lv_off ) ) CO 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_*'.
        APPEND lv_col TO lt_attr.
      ELSE.
        APPEND lv_col TO lt_pos.
      ENDIF.
    ENDLOOP.
    lv_p1 = COND #( WHEN lines( lt_pos ) >= 1 THEN lt_pos[ 1 ] ).
    lv_p2 = COND #( WHEN lines( lt_pos ) >= 2 THEN lt_pos[ 2 ] ).

    lv_idx = lv_idx + 1.
    CLEAR ls_f2c.
    ls_f2c-cont_type = 'SCREEN'.
    ls_f2c-cont_name = 'SCREEN'.
    ls_f2c-name      = to_upper( lt_cols[ 2 ] ).

    CASE lv_kind.
      WHEN 'FRAME'.
        ls_f2c-type   = 'FRAME'.
        ls_f2c-text   = lt_cols[ 3 ].
        ls_f2c-line   = lt_cols[ 4 ].
        ls_f2c-column = lt_cols[ 5 ].
        ls_f2c-length = COND #( WHEN lv_p1 IS NOT INITIAL THEN lv_p1 ELSE iv_columns - lt_cols[ 5 ] ).
        ls_f2c-height = COND #( WHEN lv_p2 IS NOT INITIAL THEN lv_p2 ELSE 5 ).
      WHEN 'TEXT'.
        IF ls_f2c-name = '-'.
          ls_f2c-name = |LBL{ lv_idx }|.
        ENDIF.
        ls_f2c-type   = 'TEXT'.
        ls_f2c-text   = lt_cols[ 3 ].
        ls_f2c-line   = lt_cols[ 4 ].
        ls_f2c-column = lt_cols[ 5 ].
        ls_f2c-length = strlen( lt_cols[ 3 ] ).
      WHEN 'RADIO' OR 'CHECK'.
        ls_f2c-type       = COND #( WHEN lv_kind = 'RADIO' THEN 'RADIO' ELSE 'CHECK' ).
        ls_f2c-line       = lt_cols[ 3 ].
        ls_f2c-column     = lt_cols[ 4 ].
        ls_f2c-length     = 1.
        ls_f2c-input_fld  = 'X'.
        ls_f2c-output_fld = 'X'.
        IF lv_kind = 'RADIO'.
          ls_f2c-group1 = to_upper( lt_cols[ 5 ] ).
        ENDIF.
      WHEN 'TEMPL'.
        ls_f2c-type       = 'TEMPLATE'.
        ls_f2c-line       = lt_cols[ 3 ].
        ls_f2c-column     = lt_cols[ 4 ].
        ls_f2c-length     = lt_cols[ 5 ].
        ls_f2c-vislength  = COND #( WHEN lv_p1 IS NOT INITIAL THEN lv_p1 ELSE lt_cols[ 5 ] ).
        ls_f2c-output_fld = 'X'.
        IF to_upper( lv_p2 ) = 'I'.
          ls_f2c-input_fld = 'X'.
        ELSE.
          ls_f2c-outputonly = 'X'.
        ENDIF.
      WHEN 'CUST'.
        APPEND VALUE #( type = 'CUST_CTRL' name = ls_f2c-name cu_cc_name = ls_f2c-name
                        line = lt_cols[ 3 ] column = lt_cols[ 4 ]
                        height = lt_cols[ 5 ] length = lt_cols[ 6 ]
                        c_resize_v = 'X' c_resize_h = 'X'
                        c_line_min = 1 c_coln_min = 1 ) TO lt_cont.
        CONTINUE.
      WHEN 'PUSH'.
        IF ls_f2c-name = '-'.
          ls_f2c-name = |BTN{ lv_idx }|.
        ENDIF.
        ls_f2c-type       = 'PUSH'.
        ls_f2c-push_fcode = to_upper( lt_cols[ 3 ] ).
        ls_f2c-text       = lt_cols[ 4 ].
        ls_f2c-line       = lt_cols[ 5 ].
        ls_f2c-column     = lt_cols[ 6 ].
        ls_f2c-length     = COND #( WHEN lv_p1 IS NOT INITIAL THEN lv_p1 ELSE strlen( lt_cols[ 4 ] ) + 2 ).
    ENDCASE.

*   KEY=VALUE attributes: the key is a component name of the field structure.
    LOOP AT lt_attr INTO lv_col. "#R011 the KEY=VALUE columns of one row, a handful of entries
      lv_off = find( val = lv_col sub = '=' ).
      lv_key = to_upper( substring( val = lv_col len = lv_off ) ).
      lv_val = substring( val = lv_col off = lv_off + 1 ).
      ASSIGN COMPONENT lv_key OF STRUCTURE ls_f2c TO <lv_component>.
      IF sy-subrc = 0.
        <lv_component> = lv_val.
      ELSE.
        lv_bad = lv_bad + 1.
        lv_badrows = |{ lv_badrows } [bilinmeyen özellik { lv_key }]|.
      ENDIF.
    ENDLOOP.

    APPEND ls_f2c TO lt_f2c.
  ENDLOOP.

  IF lv_bad > 0 AND lt_f2c IS INITIAL AND lines( lt_cont ) <= 1.
    ev_rc = 8.
    ev_message = |WRITE_FULL: okunabilir satır yok; okunamayan { lv_bad }:{ lv_badrows }|.
    RETURN.
  ENDIF.

  CALL FUNCTION 'RPY_DYNPRO_INSERT'
    EXPORTING
      header                 = ls_header
      corrnum                = iv_transport
      suppress_corr_checks   = space
    TABLES
      containers             = lt_cont
      fields_to_containers   = lt_f2c
      flow_logic             = lt_flow
    EXCEPTIONS
      cancelled              = 1
      already_exists         = 2
      program_not_exists     = 3
      not_executed           = 4
      missing_required_field = 5
      illegal_field_value    = 6
      field_not_allowed      = 7
      not_generated          = 8
      illegal_field_position = 9
      error_message          = 98
      OTHERS                 = 99.
  ev_rc = sy-subrc.
  ev_message = |screen({ iv_program }/{ iv_dynpro }) type={ ls_header-type } rc={ sy-subrc } fields={ lines( lt_f2c ) } controls={ lines( lt_cont ) - 1 }|.
  IF lv_bad > 0.
    ev_message = |{ ev_message } okunamayan_satir={ lv_bad }:{ lv_badrows }|.
  ENDIF.
  IF iv_recreate = 'X' AND lv_del_rc <> 0 AND ev_rc = 2.
    ev_message = |{ ev_message } recreate: eski ekran silinemedi (rc={ lv_del_rc }), mevcut ekran degismedi|.
  ENDIF.
  IF ev_rc <> 0.
    ev_message = ev_message && | msg={ sy-msgid }{ sy-msgno } { sy-msgv1 } { sy-msgv2 } { sy-msgv3 } { sy-msgv4 }|.
  ENDIF.

ENDFUNCTION.
