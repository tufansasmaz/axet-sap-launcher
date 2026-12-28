FUNCTION znd_fm_cust_data
  IMPORTING
    VALUE(iv_action) TYPE char12 DEFAULT 'READ'
    VALUE(iv_table) TYPE tabname
    VALUE(iv_fields) TYPE string OPTIONAL
    VALUE(iv_transport) TYPE trkorr OPTIONAL
    VALUE(iv_test) TYPE char1 OPTIONAL
    VALUE(iv_maxrows) TYPE int4 DEFAULT 200
  EXPORTING
    VALUE(ev_ok) TYPE char1
    VALUE(ev_message) TYPE string
    VALUE(ev_lines) TYPE string
    VALUE(ev_rolled_back) TYPE char1.

* Customizing and maintenance-table entries for the HR consultant role, Remote-Enabled.
*   iv_action READ  rows that match every given field (equality, AND), at most iv_maxrows
*             INS   one new row; every key field given
*             UPD   one existing row: the key fields find it, the other given fields change
*             DEL   one existing row, found by its full key
*   iv_fields one FIELD=VALUE per line, values in the internal format (dates YYYYMMDD,
*             amounts with a point). The client field is never given: it is this client.
*   iv_test   X: every check runs, nothing is written (the caller's preview).
*
* Refused, before anything is read or written:
*   - a table that is not transparent, or of delivery class other than C, E or G
*     (A only for Z/Y tables: an application table of the customer's own);
*   - HR master, org-management and payroll data (PA*, PB*, PCL*, HRP*, HRT*, HRPY*):
*     those go through ZND_FM_HR_DATA, whose infotype checks a row write would skip;
*   - basis tables that are customizing by class but configure the system itself;
*   - a client of the production category, or one closed for customizing (T000).
* Every non-empty value is checked against its field's check table (DD08L/DD05S): the
* check SM30 makes on the screen, which a direct write would otherwise skip. A generic value
* made only of '*' is not (rules and control tables use it for "any").
* A client with automatic recording, or a cross-client table, needs iv_transport; one without
* recording uses it when given (not with "no transport allowed", nor for class A). The row's
* key is put on it (E071K) and proven from the database before COMMIT. A failure after the
* write rolls the whole call back (ev_rolled_back = X).
*
* ev_message is a CODE, never a sentence: the code, then the arguments, a bar between. The
* caller holds the texts, so this module carries no translatable literal.
* ev_lines: KEY, COL, ROW, OLD, NEW and REQ lines, fields separated by a TAB.

  TYPES: BEGIN OF ty_field,
           fieldname  TYPE dd03l-fieldname,
           keyflag    TYPE dd03l-keyflag,
           inttype    TYPE dd03l-inttype,
           leng       TYPE dd03l-leng,
           datatype   TYPE dd03l-datatype,
           checktable TYPE dd03l-checktable,
         END OF ty_field,
         ty_fields TYPE STANDARD TABLE OF ty_field WITH EMPTY KEY,
         BEGIN OF ty_pair,
           name  TYPE fieldname,
           value TYPE string,
         END OF ty_pair,
         ty_pairs TYPE STANDARD TABLE OF ty_pair WITH EMPTY KEY,
         BEGIN OF ty_fk,
           fieldname TYPE dd05s-fieldname,
           primpos   TYPE dd05s-primpos,
           fortable  TYPE dd05s-fortable,
           forkey    TYPE dd05s-forkey,
         END OF ty_fk,
         ty_fks TYPE SORTED TABLE OF ty_fk WITH NON-UNIQUE KEY fieldname primpos,
         BEGIN OF ty_ckey,
           tabname   TYPE dd03l-tabname,
           fieldname TYPE dd03l-fieldname,
           position  TYPE dd03l-position,
           datatype  TYPE dd03l-datatype,
         END OF ty_ckey,
         ty_ckeys TYPE SORTED TABLE OF ty_ckey WITH NON-UNIQUE KEY tabname position,
         BEGIN OF ty_ctab,
           tabname TYPE dd03l-tabname,
         END OF ty_ctab.

  CONSTANTS: lc_nl          TYPE string VALUE cl_abap_char_utilities=>newline,
             lc_tab         TYPE string VALUE cl_abap_char_utilities=>horizontal_tab,
             lc_sep         TYPE string VALUE `|`,
             lc_e_action    TYPE string VALUE `E_ACTION`,
             lc_e_notable   TYPE string VALUE `E_NOTABLE`,
             lc_e_tabclass  TYPE string VALUE `E_TABCLASS`,
             lc_e_delivery  TYPE string VALUE `E_DELIVCLASS`,
             lc_e_hrdata    TYPE string VALUE `E_HRDATA`,
             lc_e_basis     TYPE string VALUE `E_BASIS`,
             lc_e_field     TYPE string VALUE `E_FIELD`,
             lc_e_pair      TYPE string VALUE `E_PAIR`,
             lc_e_client    TYPE string VALUE `E_CLIENTFIELD`,
             lc_e_keymiss   TYPE string VALUE `E_KEYMISSING`,
             lc_e_nofields  TYPE string VALUE `E_NOFIELDS`,
             lc_e_value     TYPE string VALUE `E_VALUE`,
             lc_e_prodcl    TYPE string VALUE `E_PRODCLIENT`,
             lc_e_cllock    TYPE string VALUE `E_CLIENTLOCKED`,
             lc_e_xcllock   TYPE string VALUE `E_XCLIENTLOCKED`,
             lc_e_noreq     TYPE string VALUE `E_NOREQ`,
             lc_e_req       TYPE string VALUE `E_REQ`,
             lc_e_reqtype   TYPE string VALUE `E_REQTYPE`,
             lc_e_exists    TYPE string VALUE `E_EXISTS`,
             lc_e_notfound  TYPE string VALUE `E_NOTFOUND`,
             lc_e_checktab  TYPE string VALUE `E_CHECKTAB`,
             lc_e_keytype   TYPE string VALUE `E_KEYTYPE`,
             lc_e_keylong   TYPE string VALUE `E_KEYLONG`,
             lc_e_locked    TYPE string VALUE `E_LOCKED`,
             lc_e_write     TYPE string VALUE `E_WRITE`,
             lc_e_reqins    TYPE string VALUE `E_REQINS`,
             lc_e_task      TYPE string VALUE `E_TASK`,
             lc_e_noton     TYPE string VALUE `E_NOTONREQ`,
             lc_e_sql       TYPE string VALUE `E_SQL`,
             lc_ok_read     TYPE string VALUE `OK_READ`,
             lc_ok_test     TYPE string VALUE `OK_TEST`,
             lc_ok_written  TYPE string VALUE `OK_WRITTEN`,
             lc_t_key       TYPE string VALUE `KEY`,
             lc_t_col       TYPE string VALUE `COL`,
             lc_t_row       TYPE string VALUE `ROW`,
             lc_t_old       TYPE string VALUE `OLD`,
             lc_t_new       TYPE string VALUE `NEW`,
             lc_t_req       TYPE string VALUE `REQ`,
             lc_t_norec     TYPE string VALUE `NOREC`.

  DATA: lv_table    TYPE tabname,
        lv_action   TYPE char12,
        lv_tabclass TYPE dd02l-tabclass,
        lv_contflag TYPE dd02l-contflag,
        lt_fields   TYPE ty_fields,
        lt_pairs    TYPE ty_pairs,
        lt_raw      TYPE STANDARD TABLE OF string WITH EMPTY KEY,
        lv_name     TYPE string,
        lv_value    TYPE string,
        lv_client   TYPE fieldname,
        lv_cols     TYPE string,
        lv_where    TYPE string,
        lv_line     TYPE string,
        lv_count    TYPE i,
        lv_max      TYPE i,
        lr_tab      TYPE REF TO data,
        lr_row      TYPE REF TO data,
        lv_category TYPE t000-cccategory,
        lv_coractiv TYPE t000-cccoractiv,
        lv_nocliind TYPE t000-ccnocliind,
        lv_trfunc   TYPE e070-trfunction,
        lv_trstatus TYPE e070-trstatus,
        lv_needreq  TYPE abap_bool,
        lv_failed   TYPE abap_bool,
        lv_written  TYPE abap_bool,
        lv_locked   TYPE abap_bool,
        lt_fks      TYPE ty_fks,
        lt_ckeys    TYPE ty_ckeys,
        lt_ctabs    TYPE STANDARD TABLE OF ty_ctab WITH EMPTY KEY,
        lv_ckwhere  TYPE string,
        lv_ckfield  TYPE string,
        lv_ckval    TYPE string,
        lv_tabkey   TYPE e071k-tabkey,
        lv_offset   TYPE i,
        lv_len      TYPE i,
        lv_keystr   TYPE string,
        lt_e071     TYPE STANDARD TABLE OF e071,
        lt_e071k    TYPE STANDARD TABLE OF e071k,
        lt_proof    TYPE STANDARD TABLE OF trkorr WITH EMPTY KEY,
        lv_msg      TYPE string,
        ls_f        TYPE ty_field,
        lv_cr       TYPE c LENGTH 1,
        lv_task     TYPE trkorr,
        lt_owners   TYPE STANDARD TABLE OF bapiscts12,
        lt_tasks    TYPE STANDARD TABLE OF bapiscts07,
        ls_bapiret  TYPE bapiret2,
        lv_dbcnt    TYPE i,
        lv_keyok    TYPE abap_bool,
        lx_root     TYPE REF TO cx_root.

  FIELD-SYMBOLS: <lt_tab> TYPE STANDARD TABLE,
                 <ls_row> TYPE any,
                 <lv_f>   TYPE any.

  CLEAR: ev_ok, ev_message, ev_lines, ev_rolled_back.
  lv_table  = to_upper( iv_table ).
  lv_action = to_upper( iv_action ).
  lv_max    = COND #( WHEN iv_maxrows > 0 AND iv_maxrows <= 5000 THEN iv_maxrows ELSE 200 ).

  IF lv_action <> 'READ' AND lv_action <> 'INS' AND lv_action <> 'UPD' AND lv_action <> 'DEL'
     AND lv_action <> 'PROG_RUN'.
    ev_message = |{ lc_e_action }{ lc_sep }{ lv_action }|.
    RETURN.
  ENDIF.

* ---- SAP's own customizing programs (2026-11-30) -------------------------------
* PROG_RUN runs ONE program of a fixed list in this session, its list returned as LOG lines,
* with only the parameters that program is listed with; iv_table carries the program's name.
* A test run unless iv_test is space: RPUCTP00 (payroll periods, T549Q / T549S) then inserts
* only the periods that are missing. The client must be open for customizing, never production.
  IF lv_action = 'PROG_RUN'.
    DATA lt_ppairs TYPE STANDARD TABLE OF string WITH EMPTY KEY.
    DATA lt_psel TYPE STANDARD TABLE OF rsparams WITH EMPTY KEY.
    SPLIT replace( val = iv_fields sub = |\r| with = `` occ = 0 ) AT |\n| INTO TABLE lt_ppairs.
    DATA(lv_prog) = to_upper( condense( iv_table ) ).
    IF lv_prog <> 'RPUCTP00'.
      ev_message = |E_PROGRAM{ lc_sep }{ lv_prog }|.
      RETURN.
    ENDIF.
    SELECT SINGLE cccategory, cccoractiv FROM t000 WHERE mandt = @sy-mandt
      INTO (@DATA(lv_pcat), @DATA(lv_pcor)).
    IF lv_pcat = 'P'.
      ev_message = |{ lc_e_prodcl }{ lc_sep }{ sy-mandt }|.
      RETURN.
    ENDIF.
    IF lv_pcor = '2'.
      ev_message = |{ lc_e_cllock }{ lc_sep }{ sy-mandt }{ lc_sep }{ lv_pcor }|.
      RETURN.
    ENDIF.
    LOOP AT lt_ppairs INTO DATA(lv_pp).
      CHECK condense( lv_pp ) <> ``.
      SPLIT lv_pp AT '=' INTO DATA(lv_pk) DATA(lv_pv).
      DATA(lv_pname) = to_upper( condense( lv_pk ) ).
*     The country grouping RPUCTP00 otherwise asks in a popup (user parameter MOL): set for
*     this session only, never on the user master.
      IF lv_pname = 'MOLGA'.
        DATA(lv_pmolga) = CONV molga( condense( lv_pv ) ).
        SET PARAMETER ID 'MOL' FIELD lv_pmolga.
        CONTINUE.
      ENDIF.
      IF lv_pname <> 'PERMO' AND lv_pname <> 'DATMO' AND lv_pname <> 'BEGDT' AND lv_pname <> 'ENDYR'
         AND lv_pname <> 'TAXYR' AND lv_pname <> 'PRULE'.
        ev_message = |E_PARAM{ lc_sep }{ lv_prog }{ lc_sep }{ lv_pname }|.
        RETURN.
      ENDIF.
      APPEND VALUE #( selname = lv_pname kind = 'P' low = condense( lv_pv ) ) TO lt_psel.
    ENDLOOP.
    APPEND VALUE #( selname = 'UPDFLAG' kind = 'P'
                    low = COND #( WHEN iv_test = abap_true THEN space ELSE abap_true ) ) TO lt_psel.
*   In this session, not a background job: a job starts a session of its own, where the
*   country grouping set above is gone and RPUCTP00's popup aborts it (measured on NS4).
    DATA lt_plist TYPE STANDARD TABLE OF abaplist WITH EMPTY KEY.
    DATA lt_pascii TYPE STANDARD TABLE OF char255 WITH EMPTY KEY.
*   DEFAULT KEY, not EMPTY KEY: TR_TASK_GET hands the table to a FORM typed LIKE ... OCCURS,
*   and an empty key dumps there (PERFORM_CONFLICT_TAB_TYPE, NS4 2026-11-30).
    DATA lt_puse TYPE STANDARD TABLE OF e070use WITH DEFAULT KEY.
    DATA lv_pset TYPE abap_bool.
*   An update in a recording client asks for a customizing request in a popup
*   (TR_ORDER_CHOICE_CORRECTION). With a standard request set for this user it chooses that
*   request without a dialog, so the caller's request becomes the standard for this run and
*   the previous standard is put back afterwards.
    IF iv_test <> abap_true AND lv_pcor = '1'.
      IF iv_transport IS INITIAL.
        ev_message = |{ lc_e_noreq }{ lc_sep }{ lv_prog }|.
        RETURN.
      ENDIF.
      SELECT SINGLE trfunction, trstatus FROM e070 WHERE trkorr = @iv_transport
        INTO (@lv_trfunc, @lv_trstatus).
      IF sy-subrc <> 0 OR lv_trstatus <> 'D'.
        ev_message = |{ lc_e_req }{ lc_sep }{ iv_transport }{ lc_sep }{ lv_trstatus }|.
        RETURN.
      ENDIF.
      IF lv_trfunc <> 'W'.
        ev_message = |{ lc_e_reqtype }{ lc_sep }{ iv_transport }{ lc_sep }{ lv_trfunc }|.
        RETURN.
      ENDIF.
      SELECT SINGLE trkorr FROM e070
        WHERE strkorr = @iv_transport AND as4user = @sy-uname AND trstatus = 'D'
        INTO @lv_task.
      IF sy-subrc <> 0.
        lt_owners = VALUE #( ( task_owner = sy-uname ) ).
        CALL FUNCTION 'BAPI_CTREQUEST_CREATE_TASKS'
          EXPORTING
            requestid  = iv_transport
          IMPORTING
            return     = ls_bapiret
          TABLES
            authorlist = lt_owners
            task_list  = lt_tasks
          EXCEPTIONS
            error_message = 98
            OTHERS        = 99.
        IF sy-subrc <> 0.
          ls_bapiret-type = 'E'.
          MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO ls_bapiret-message.
        ENDIF.
        lv_task = VALUE #( lt_tasks[ 1 ]-taskid OPTIONAL ).
        IF ls_bapiret-type CA 'EAX' OR lv_task IS INITIAL.
          ev_message = |{ lc_e_task }{ lc_sep }{ iv_transport }{ lc_sep }{ ls_bapiret-message }|.
          RETURN.
        ENDIF.
      ENDIF.
      CALL FUNCTION 'TR_TASK_GET'
        EXPORTING
          iv_username = sy-uname
          iv_category = 'CUST'
          iv_client   = sy-mandt
        TABLES
          tt_e070use  = lt_puse
        EXCEPTIONS
          error_message = 98
          OTHERS        = 99.
      CALL FUNCTION 'TR_TASK_SET'
        EXPORTING
          iv_username  = sy-uname
          iv_category  = 'CUST'
          iv_client    = sy-mandt
          iv_order     = iv_transport
          iv_task      = lv_task
          iv_validdays = 1
        EXCEPTIONS
          error_message = 98
          OTHERS        = 99.
      IF sy-subrc <> 0.
        ev_message = |{ lc_e_task }{ lc_sep }{ iv_transport }{ lc_sep }TR_TASK_SET { sy-subrc }|.
        RETURN.
      ENDIF.
      lv_pset = abap_true.
    ENDIF.
    SUBMIT rpuctp00 WITH SELECTION-TABLE lt_psel EXPORTING LIST TO MEMORY AND RETURN.
    IF lv_pset = abap_true.
      DATA(ls_pold) = VALUE #( lt_puse[ 1 ] OPTIONAL ).
      IF ls_pold-validity < sy-datum.
        CLEAR ls_pold.
      ENDIF.
      DATA(lv_pdays) = COND i( WHEN ls_pold-ordernum IS INITIAL THEN 0
                               ELSE ls_pold-validity - sy-datum + 1 ).
      CALL FUNCTION 'TR_TASK_SET'
        EXPORTING
          iv_username  = sy-uname
          iv_category  = 'CUST'
          iv_client    = sy-mandt
          iv_order     = ls_pold-ordernum
          iv_task      = ls_pold-tasknum
          iv_validdays = lv_pdays
        EXCEPTIONS
          error_message = 98
          OTHERS        = 99.
    ENDIF.
    CALL FUNCTION 'LIST_FROM_MEMORY'
      TABLES
        listobject = lt_plist
      EXCEPTIONS
        error_message = 98
        OTHERS        = 99.
    IF sy-subrc = 0.
      CALL FUNCTION 'LIST_TO_ASCI'
        TABLES
          listasci   = lt_pascii
          listobject = lt_plist
        EXCEPTIONS
          error_message = 98
          OTHERS        = 99.
      CALL FUNCTION 'LIST_FREE_MEMORY' "#R009 freeing the list memory: nothing to report when it fails
        TABLES
          listobject = lt_plist
        EXCEPTIONS
          error_message = 98
          OTHERS        = 99.
    ENDIF.
    LOOP AT lt_pascii INTO DATA(lv_pasc).
      DATA(lv_pl) = translate( val = CONV string( lv_pasc ) from = |{ lc_tab }| to = ` ` ).
      ev_lines = COND #( WHEN ev_lines IS INITIAL THEN |LOG{ lc_tab }{ lv_pl }|
                         ELSE |{ ev_lines }{ lc_nl }LOG{ lc_tab }{ lv_pl }| ).
    ENDLOOP.
    ev_ok = abap_true.
    ev_message = |OK_PROGDONE{ lc_sep }{ lv_prog }{ lc_sep }{ COND string( WHEN iv_test = abap_true THEN `TEST` ELSE `UPDATE` ) }|
              && |{ lc_sep }{ lines( lt_pascii ) }|.
    RETURN.
  ENDIF.

* ---- which tables at all -----------------------------------------------------
  IF lv_table CP 'PA*' OR lv_table CP 'PB*' OR lv_table CP 'PCL*' OR lv_table CP 'HRP*'
     OR lv_table CP 'HRT*' OR lv_table CP 'HRPY*'.
    ev_message = |{ lc_e_hrdata }{ lc_sep }{ lv_table }|.
    RETURN.
  ENDIF.
  IF lv_table CP 'T000*' OR lv_table CP 'USR*' OR lv_table CP 'UST*' OR lv_table CP 'AGR*'
     OR lv_table CP 'RFC*' OR lv_table CP 'TBTC*' OR lv_table CP 'E07*' OR lv_table CP 'TADIR*'
     OR lv_table CP 'TDEVC*' OR lv_table CP 'TRDIR*' OR lv_table CP 'SSF*' OR lv_table CP 'PRGN*'.
    ev_message = |{ lc_e_basis }{ lc_sep }{ lv_table }|.
    RETURN.
  ENDIF.

  SELECT SINGLE tabclass, contflag FROM dd02l
    WHERE tabname = @lv_table AND as4local = 'A' AND as4vers = '0000'
    INTO (@lv_tabclass, @lv_contflag).
  IF sy-subrc <> 0.
    ev_message = |{ lc_e_notable }{ lc_sep }{ lv_table }|.
    RETURN.
  ENDIF.
  IF lv_tabclass <> 'TRANSP'.
    ev_message = |{ lc_e_tabclass }{ lc_sep }{ lv_table }{ lc_sep }{ lv_tabclass }|.
    RETURN.
  ENDIF.
  IF NOT ( lv_contflag = 'C' OR lv_contflag = 'E' OR lv_contflag = 'G'
           OR ( lv_contflag = 'A' AND ( lv_table(1) = 'Z' OR lv_table(1) = 'Y' ) ) ).
    ev_message = |{ lc_e_delivery }{ lc_sep }{ lv_table }{ lc_sep }{ lv_contflag }|.
    RETURN.
  ENDIF.

  SELECT fieldname, keyflag, inttype, leng, datatype, checktable FROM dd03l
    WHERE tabname = @lv_table AND as4local = 'A' AND as4vers = '0000'
      AND fieldname NOT LIKE '.%' AND depth = 0
    ORDER BY position
    INTO CORRESPONDING FIELDS OF TABLE @lt_fields.
  IF lt_fields IS INITIAL.
    ev_message = |{ lc_e_notable }{ lc_sep }{ lv_table }|.
    RETURN.
  ENDIF.
  lv_client = VALUE #( lt_fields[ keyflag = 'X' datatype = 'CLNT' ]-fieldname OPTIONAL ).

* ---- the given fields --------------------------------------------------------
* Lines may arrive with CR LF, CR or LF (SOAP-RFC passes what the caller sent).
  lv_cr = cl_abap_char_utilities=>cr_lf(1).
  lv_line = replace( val = iv_fields sub = cl_abap_char_utilities=>cr_lf with = lc_nl occ = 0 ).
  lv_line = replace( val = lv_line sub = lv_cr with = lc_nl occ = 0 ).
  SPLIT lv_line AT lc_nl INTO TABLE lt_raw.
  LOOP AT lt_raw INTO lv_line.
    IF lv_line IS INITIAL.
      CONTINUE.
    ENDIF.
    FIND FIRST OCCURRENCE OF `=` IN lv_line MATCH OFFSET lv_offset.
    IF sy-subrc <> 0 OR lv_offset = 0.
      ev_message = |{ lc_e_pair }{ lc_sep }{ lv_line }|.
      RETURN.
    ENDIF.
    lv_name  = to_upper( condense( substring( val = lv_line len = lv_offset ) ) ).
    lv_value = substring( val = lv_line off = lv_offset + 1 ).
    IF NOT line_exists( lt_fields[ fieldname = lv_name ] ).
      ev_message = |{ lc_e_field }{ lc_sep }{ lv_table }{ lc_sep }{ lv_name }|.
      RETURN.
    ENDIF.
    IF lv_name = lv_client.
      ev_message = |{ lc_e_client }{ lc_sep }{ lv_name }|.
      RETURN.
    ENDIF.
*   A character value longer than its column would end the call in a dump (SAPSQL_DATA_LOSS).
    ls_f = lt_fields[ fieldname = lv_name ].
    IF ( ls_f-inttype = 'C' OR ls_f-inttype = 'N' OR ls_f-inttype = 'D' OR ls_f-inttype = 'T' )
       AND strlen( lv_value ) > ls_f-leng.
      ev_message = |{ lc_e_value }{ lc_sep }{ lv_name }{ lc_sep }{ lv_value }|.
      RETURN.
    ENDIF.
    APPEND VALUE #( name = lv_name value = lv_value ) TO lt_pairs.
  ENDLOOP.

* KEY and COL lines: what the rows below mean
  lv_line = lc_t_key.
  LOOP AT lt_fields INTO ls_f WHERE keyflag = 'X' AND fieldname <> lv_client.
    lv_line = |{ lv_line }{ lc_tab }{ ls_f-fieldname }|.
  ENDLOOP.
  ev_lines = lv_line.
  lv_line = lc_t_col.
  LOOP AT lt_fields INTO ls_f WHERE fieldname <> lv_client.
    lv_line = |{ lv_line }{ lc_tab }{ ls_f-fieldname }|.
    lv_cols = COND #( WHEN lv_cols IS INITIAL THEN |{ ls_f-fieldname }| ELSE |{ lv_cols }, { ls_f-fieldname }| ).
  ENDLOOP.
  ev_lines = |{ ev_lines }{ lc_nl }{ lv_line }|.

  CREATE DATA lr_tab TYPE STANDARD TABLE OF (lv_table).
  ASSIGN lr_tab->* TO <lt_tab>.
  CREATE DATA lr_row TYPE (lv_table).
  ASSIGN lr_row->* TO <ls_row>.

* ---- READ ----------------------------------------------------------------------
  IF lv_action = 'READ'.
    LOOP AT lt_pairs INTO DATA(ls_p).
      lv_where = COND #( WHEN lv_where IS INITIAL THEN `` ELSE |{ lv_where } AND | ).
      lv_where = |{ lv_where }{ ls_p-name } = { cl_abap_dyn_prg=>quote( ls_p-value ) }|.
    ENDLOOP.
    TRY.
        SELECT (lv_cols) FROM (lv_table) WHERE (lv_where)
          INTO CORRESPONDING FIELDS OF TABLE @<lt_tab> UP TO @lv_max ROWS.
      CATCH cx_sy_open_sql_error INTO lx_root.
        ev_message = |{ lc_e_sql }{ lc_sep }{ lx_root->get_text( ) }|.
        RETURN.
    ENDTRY.
    LOOP AT <lt_tab> ASSIGNING <ls_row>.
      lv_line = lc_t_row.
      LOOP AT lt_fields INTO ls_f WHERE fieldname <> lv_client.
        ASSIGN COMPONENT ls_f-fieldname OF STRUCTURE <ls_row> TO <lv_f>.
        lv_value = COND #( WHEN <lv_f> IS ASSIGNED THEN |{ <lv_f> }| ELSE `` ).
        lv_value = translate( val = lv_value from = |{ lc_tab }{ lc_nl }| to = `  ` ).
        lv_line = |{ lv_line }{ lc_tab }{ lv_value }|.
      ENDLOOP.
      ev_lines = |{ ev_lines }{ lc_nl }{ lv_line }|.
    ENDLOOP.
    ev_ok = abap_true.
    ev_message = |{ lc_ok_read }{ lc_sep }{ lv_table }{ lc_sep }{ lines( <lt_tab> ) }|.
    RETURN.
  ENDIF.

* ---- a write: the client, the request, the key ---------------------------------
  IF lt_pairs IS INITIAL.
    ev_message = |{ lc_e_nofields }{ lc_sep }{ lv_table }|.
    RETURN.
  ENDIF.
  LOOP AT lt_fields INTO ls_f WHERE keyflag = 'X' AND fieldname <> lv_client.
    IF NOT line_exists( lt_pairs[ name = ls_f-fieldname ] ).
      ev_message = |{ lc_e_keymiss }{ lc_sep }{ ls_f-fieldname }|.
      RETURN.
    ENDIF.
  ENDLOOP.

  SELECT SINGLE cccategory, cccoractiv, ccnocliind FROM t000 WHERE mandt = @sy-mandt
    INTO (@lv_category, @lv_coractiv, @lv_nocliind).
  IF sy-subrc <> 0 OR lv_category = 'P'.
    ev_message = |{ lc_e_prodcl }{ lc_sep }{ sy-mandt }|.
    RETURN.
  ENDIF.
  IF lv_client IS NOT INITIAL.
*   T000-CCCORACTIV: space = no recording, 1 = automatic recording, 2 = no changes,
*   3 = no recording and no transport (read from DD07T on NS4, 2026-11-27).
    IF lv_coractiv = '2'.
      ev_message = |{ lc_e_cllock }{ lc_sep }{ sy-mandt }|.
      RETURN.
    ENDIF.
*   A client without automatic recording asks for no request, but the one the person named is
*   used: SM30's own "Transport" does the same. It was dropped without a word before 2026-12-26.
    lv_needreq = xsdbool( lv_contflag <> 'A' AND ( lv_coractiv = '1'
                          OR ( iv_transport IS NOT INITIAL AND lv_coractiv <> '3' ) ) ).
  ELSE.
*   T000-CCNOCLIIND 1 and 3 close cross-client customizing; 2 closes the repository only.
    IF lv_nocliind = '1' OR lv_nocliind = '3'.
      ev_message = |{ lc_e_xcllock }{ lc_sep }{ sy-mandt }{ lc_sep }{ lv_nocliind }|.
      RETURN.
    ENDIF.
    lv_needreq = xsdbool( lv_contflag <> 'A' ).
  ENDIF.

  IF lv_needreq = abap_true.
    IF iv_transport IS INITIAL.
      ev_message = |{ lc_e_noreq }{ lc_sep }{ lv_table }|.
      RETURN.
    ENDIF.
    SELECT SINGLE trfunction, trstatus FROM e070 WHERE trkorr = @iv_transport
      INTO (@lv_trfunc, @lv_trstatus).
    IF sy-subrc <> 0 OR lv_trstatus <> 'D'.
      ev_message = |{ lc_e_req }{ lc_sep }{ iv_transport }{ lc_sep }{ lv_trstatus }|.
      RETURN.
    ENDIF.
*   W = customizing request, K = workbench. Client-specific customizing travels on W only.
    IF ( lv_client IS NOT INITIAL AND lv_trfunc <> 'W' )
       OR ( lv_client IS INITIAL AND lv_trfunc <> 'W' AND lv_trfunc <> 'K' ).
      ev_message = |{ lc_e_reqtype }{ lc_sep }{ iv_transport }{ lc_sep }{ lv_trfunc }|.
      RETURN.
    ENDIF.
  ENDIF.

* ---- the row as it is now --------------------------------------------------------
  LOOP AT lt_fields INTO ls_f WHERE keyflag = 'X' AND fieldname <> lv_client.
    lv_where = COND #( WHEN lv_where IS INITIAL THEN `` ELSE |{ lv_where } AND | ).
    lv_where = |{ lv_where }{ ls_f-fieldname } = { cl_abap_dyn_prg=>quote( lt_pairs[ name = ls_f-fieldname ]-value ) }|.
  ENDLOOP.
  TRY.
      SELECT SINGLE (lv_cols) FROM (lv_table) WHERE (lv_where)
        INTO CORRESPONDING FIELDS OF @<ls_row>.
      lv_count = sy-dbcnt.
    CATCH cx_sy_open_sql_error INTO lx_root.
      ev_message = |{ lc_e_sql }{ lc_sep }{ lx_root->get_text( ) }|.
      RETURN.
  ENDTRY.
  IF lv_action = 'INS' AND lv_count > 0.
    ev_message = |{ lc_e_exists }{ lc_sep }{ lv_table }|.
    RETURN.
  ENDIF.
  IF lv_action <> 'INS' AND lv_count = 0.
    ev_message = |{ lc_e_notfound }{ lc_sep }{ lv_table }|.
    RETURN.
  ENDIF.
  lv_line = COND #( WHEN lv_count > 0 THEN lc_t_old ELSE lc_t_norec ).
  IF lv_count > 0.
    LOOP AT lt_fields INTO ls_f WHERE fieldname <> lv_client.
      ASSIGN COMPONENT ls_f-fieldname OF STRUCTURE <ls_row> TO <lv_f>.
      lv_value = translate( val = |{ <lv_f> }| from = |{ lc_tab }{ lc_nl }| to = `  ` ).
      lv_line = |{ lv_line }{ lc_tab }{ lv_value }|.
    ENDLOOP.
  ENDIF.
  ev_lines = |{ ev_lines }{ lc_nl }{ lv_line }|.

* ---- the row as it will be -------------------------------------------------------
  IF lv_client IS NOT INITIAL.
    ASSIGN COMPONENT lv_client OF STRUCTURE <ls_row> TO <lv_f>.
    <lv_f> = sy-mandt.
  ENDIF.
  IF lv_action <> 'DEL'.
    LOOP AT lt_pairs INTO ls_p.
      ASSIGN COMPONENT ls_p-name OF STRUCTURE <ls_row> TO <lv_f>.
      TRY.
          <lv_f> = ls_p-value.
        CATCH cx_sy_conversion_error INTO lx_root.
          ev_message = |{ lc_e_value }{ lc_sep }{ ls_p-name }{ lc_sep }{ ls_p-value }|.
          RETURN.
      ENDTRY.
    ENDLOOP.
  ELSE.
    LOOP AT lt_fields INTO ls_f WHERE keyflag = 'X' AND fieldname <> lv_client.
      ASSIGN COMPONENT ls_f-fieldname OF STRUCTURE <ls_row> TO <lv_f>.
      <lv_f> = lt_pairs[ name = ls_f-fieldname ]-value.
    ENDLOOP.
  ENDIF.

* ---- check tables: what SM30 checks on the screen ----------------------------------
  IF lv_action <> 'DEL'.
    SELECT fieldname, primpos, fortable, forkey FROM dd05s
      WHERE tabname = @lv_table AND as4local = 'A' AND as4vers = '0000'
      INTO CORRESPONDING FIELDS OF TABLE @lt_fks.
    LOOP AT lt_fields INTO ls_f WHERE checktable IS NOT INITIAL AND checktable <> '*'
                                  AND fieldname <> lv_client.
      APPEND VALUE #( tabname = ls_f-checktable ) TO lt_ctabs.
    ENDLOOP.
    IF lt_ctabs IS NOT INITIAL.
      SELECT tabname, fieldname, position, datatype FROM dd03l
        FOR ALL ENTRIES IN @lt_ctabs
        WHERE tabname = @lt_ctabs-tabname AND as4local = 'A' AND as4vers = '0000'
          AND keyflag = 'X' AND fieldname NOT LIKE '.%'
        INTO CORRESPONDING FIELDS OF TABLE @lt_ckeys.
    ENDIF.
    LOOP AT lt_fields INTO ls_f WHERE checktable IS NOT INITIAL AND checktable <> '*'
                                  AND fieldname <> lv_client.
      ASSIGN COMPONENT ls_f-fieldname OF STRUCTURE <ls_row> TO <lv_f>.
*     An empty value, and a generic one made only of '*' (HR rule and control tables use '*'
*     and '****' for "any", which no check table holds: T52C5 on NS4, 2026-11-27), is not checked.
      IF <lv_f> IS INITIAL OR condense( val = |{ <lv_f> }| del = `*` ) = ``.
        CONTINUE.
      ENDIF.
      CLEAR lv_ckwhere.
      LOOP AT lt_fks INTO DATA(ls_fk) WHERE fieldname = ls_f-fieldname.
        DATA(lt_ck_one) = FILTER #( lt_ckeys WHERE tabname = ls_f-checktable ).
        lv_ckfield = VALUE #( lt_ck_one[ ls_fk-primpos ]-fieldname OPTIONAL ).
        IF lv_ckfield IS INITIAL
           OR VALUE #( lt_ck_one[ ls_fk-primpos ]-datatype OPTIONAL ) = 'CLNT'
           OR ls_fk-fortable = '*'.
          CONTINUE.
        ENDIF.
        IF ls_fk-fortable(1) = ''''.
          lv_ckval = ls_fk-fortable.
        ELSEIF ls_fk-fortable = lv_table.
          ASSIGN COMPONENT ls_fk-forkey OF STRUCTURE <ls_row> TO FIELD-SYMBOL(<lv_fv>).
          IF sy-subrc <> 0.
            CONTINUE.
          ENDIF.
          lv_ckval = cl_abap_dyn_prg=>quote( |{ <lv_fv> }| ).
        ELSE.
          CONTINUE.
        ENDIF.
        lv_ckwhere = COND #( WHEN lv_ckwhere IS INITIAL THEN `` ELSE |{ lv_ckwhere } AND | ).
        lv_ckwhere = |{ lv_ckwhere }{ lv_ckfield } = { lv_ckval }|.
      ENDLOOP.
      IF lv_ckwhere IS INITIAL.
        CONTINUE.
      ENDIF.
      TRY.
          SELECT COUNT(*) FROM (ls_f-checktable) WHERE (lv_ckwhere) INTO @lv_count. "#R001 one check per foreign-key field; the table name is dynamic
        CATCH cx_sy_open_sql_error INTO lx_root.
          ev_message = |{ lc_e_sql }{ lc_sep }{ ls_f-checktable }{ lc_sep }{ lx_root->get_text( ) }|.
          RETURN.
      ENDTRY.
      IF lv_count = 0.
        ev_message = |{ lc_e_checktab }{ lc_sep }{ ls_f-fieldname }{ lc_sep }{ <lv_f> }{ lc_sep }{ ls_f-checktable }|.
        RETURN.
      ENDIF.
    ENDLOOP.
  ENDIF.

* ---- the key as the request records it (E071K-TABKEY), also the lock argument ------
* Character-like key fields side by side at their full length. A key that cannot be
* written so locks the whole table and cannot go on a request.
  CLEAR: lv_tabkey, lv_offset.
  lv_keyok = abap_true.
  LOOP AT lt_fields INTO ls_f WHERE keyflag = 'X'.
    lv_len = ls_f-leng.
    IF ( ls_f-inttype <> 'C' AND ls_f-inttype <> 'N' AND ls_f-inttype <> 'D' AND ls_f-inttype <> 'T' )
       OR lv_offset + lv_len > 120.
      lv_keyok = abap_false.
      EXIT.
    ENDIF.
    ASSIGN COMPONENT ls_f-fieldname OF STRUCTURE <ls_row> TO <lv_f>.
    lv_tabkey+lv_offset(lv_len) = <lv_f>.
    lv_offset = lv_offset + lv_len.
  ENDLOOP.
  IF lv_keyok = abap_false.
    CLEAR lv_tabkey.
    IF lv_needreq = abap_true.
      ev_message = |{ lc_e_keytype }{ lc_sep }{ ls_f-fieldname }{ lc_sep }{ ls_f-inttype }{ lc_sep }{ ls_f-leng }|.
      RETURN.
    ENDIF.
  ENDIF.

  lv_line = lc_t_new.
  LOOP AT lt_fields INTO ls_f WHERE fieldname <> lv_client.
    ASSIGN COMPONENT ls_f-fieldname OF STRUCTURE <ls_row> TO <lv_f>.
    lv_value = translate( val = |{ <lv_f> }| from = |{ lc_tab }{ lc_nl }| to = `  ` ).
    lv_line = |{ lv_line }{ lc_tab }{ lv_value }|.
  ENDLOOP.
  ev_lines = |{ ev_lines }{ lc_nl }{ lv_line }|.

  IF iv_test = abap_true.
    ev_ok = abap_true.
    ev_message = |{ lc_ok_test }{ lc_sep }{ lv_action }{ lc_sep }{ lv_table }{ lc_sep }{ lv_needreq }|.
    RETURN.
  ENDIF.

* ---- the caller's task under the request ---------------------------------------------
* A key goes on a TASK: given the request itself, TR_APPEND_TO_COMM_OBJS_KEYS answers
* "only allowed in correction/repair" (NS4, 2026-11-27). A missing task is created, before
* the write, because creating it commits.
  IF lv_needreq = abap_true.
    SELECT SINGLE trkorr FROM e070
      WHERE strkorr = @iv_transport AND as4user = @sy-uname AND trstatus = 'D'
      INTO @lv_task.
    IF sy-subrc <> 0.
      lt_owners = VALUE #( ( task_owner = sy-uname ) ).
      CALL FUNCTION 'BAPI_CTREQUEST_CREATE_TASKS'
        EXPORTING
          requestid  = iv_transport
        IMPORTING
          return     = ls_bapiret
        TABLES
          authorlist = lt_owners
          task_list  = lt_tasks
        EXCEPTIONS
          error_message = 98
          OTHERS        = 99.
      IF sy-subrc <> 0.
        ls_bapiret-type = 'E'.
        MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO ls_bapiret-message.
      ENDIF.
      lv_task = VALUE #( lt_tasks[ 1 ]-taskid OPTIONAL ).
      IF ls_bapiret-type CA 'EAX' OR lv_task IS INITIAL.
        ev_message = |{ lc_e_task }{ lc_sep }{ iv_transport }{ lc_sep }{ ls_bapiret-message }|.
        RETURN.
      ENDIF.
    ENDIF.
  ENDIF.

* ---- the write: one pass, EXIT on the first failure --------------------------------
  lv_keystr = lv_tabkey.
  DO 1 TIMES.
    CALL FUNCTION 'ENQUEUE_E_TABLE'
      EXPORTING
        mode_rstable   = 'E'
        tabname        = lv_table
        varkey         = lv_tabkey
      EXCEPTIONS
        foreign_lock   = 1
        system_failure = 2
        error_message  = 98
        OTHERS         = 99.
    IF sy-subrc <> 0.
      MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
              WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_msg.
      ev_message = |{ lc_e_locked }{ lc_sep }{ lv_table }{ lc_sep }{ lv_msg }|.
      lv_failed = abap_true.
      EXIT.
    ENDIF.
    lv_locked = abap_true.

    TRY.
        CASE lv_action.
          WHEN 'INS'.
            INSERT (lv_table) FROM @<ls_row>. "#R014 a customizing row written on purpose, after the checks above
          WHEN 'UPD'.
            UPDATE (lv_table) FROM @<ls_row>. "#R014 a customizing row written on purpose, after the checks above
          WHEN 'DEL'.
            DELETE (lv_table) FROM @<ls_row>. "#R014 a customizing row written on purpose, after the checks above
        ENDCASE.
        lv_dbcnt = sy-dbcnt.
      CATCH cx_sy_open_sql_error INTO lx_root.
        ev_message = |{ lc_e_write }{ lc_sep }{ lv_table }{ lc_sep }{ lx_root->get_text( ) }|.
        lv_failed = abap_true.
        EXIT.
    ENDTRY.
    IF lv_dbcnt <> 1.
      ev_message = |{ lc_e_write }{ lc_sep }{ lv_table }{ lc_sep }{ lv_dbcnt }|.
      lv_failed = abap_true.
      EXIT.
    ENDIF.
    lv_written = abap_true.

    IF lv_needreq = abap_true.
      lt_e071 = VALUE #( ( trkorr = lv_task pgmid = 'R3TR' object = 'TABU'
                           obj_name = lv_table objfunc = 'K' ) ).
      lt_e071k = VALUE #( ( trkorr = lv_task pgmid = 'R3TR' object = 'TABU'
                            objname = lv_table mastertype = 'TABU' mastername = lv_table
                            tabkey = lv_tabkey ) ).
      CALL FUNCTION 'TR_APPEND_TO_COMM_OBJS_KEYS'
        EXPORTING
          wi_trkorr = lv_task
          iv_dialog = space
        TABLES
          wt_e071   = lt_e071
          wt_e071k  = lt_e071k
        EXCEPTIONS
          error_message = 98
          OTHERS        = 99.
      IF sy-subrc <> 0.
        MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
                WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_msg.
        ev_message = |{ lc_e_reqins }{ lc_sep }{ lv_task }{ lc_sep }{ lv_msg }|.
        lv_failed = abap_true.
        EXIT.
      ENDIF.
*     The key must stand on the request or one of its tasks, or nothing happened (the lesson
*     of sap-numrange-gen: a call that answers 0 and records nothing).
      SELECT k~trkorr FROM e071k AS k INNER JOIN e070 AS h ON h~trkorr = k~trkorr "#R001 the DO runs once: a block to EXIT from
        WHERE k~pgmid = 'R3TR' AND k~object = 'TABU' AND k~objname = @lv_table
          AND k~tabkey = @lv_tabkey
          AND ( k~trkorr = @iv_transport OR h~strkorr = @iv_transport )
        INTO TABLE @lt_proof.
      IF lt_proof IS INITIAL.
        ev_message = |{ lc_e_noton }{ lc_sep }{ lv_table }{ lc_sep }{ iv_transport }|.
        lv_failed = abap_true.
        EXIT.
      ENDIF.
      ev_lines = |{ ev_lines }{ lc_nl }{ lc_t_req }{ lc_tab }{ lt_proof[ 1 ] }{ lc_tab }{ iv_transport }{ lc_tab }{ lv_keystr }|.
    ENDIF.
  ENDDO.

  IF lv_failed = abap_true.
    IF lv_written = abap_true.
      ROLLBACK WORK.
      ev_rolled_back = abap_true.
    ENDIF.
  ELSE.
    COMMIT WORK AND WAIT.
    ev_ok = abap_true.
    ev_message = |{ lc_ok_written }{ lc_sep }{ lv_action }{ lc_sep }{ lv_table }|.
  ENDIF.
  IF lv_locked = abap_true.
    CALL FUNCTION 'DEQUEUE_E_TABLE' "#R009 releasing our own lock at the end: the session ends it anyway
      EXPORTING
        mode_rstable = 'E'
        tabname      = lv_table
        varkey       = lv_tabkey
      EXCEPTIONS
        error_message = 98
        OTHERS        = 99.
  ENDIF.

ENDFUNCTION.
