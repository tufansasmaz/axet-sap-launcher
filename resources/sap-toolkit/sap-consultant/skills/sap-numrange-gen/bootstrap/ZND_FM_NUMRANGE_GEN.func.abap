FUNCTION znd_fm_numrange_gen
  IMPORTING
    VALUE(iv_action) TYPE char12 DEFAULT 'READ'
    VALUE(iv_object) TYPE tnro-object
    VALUE(iv_domlen) TYPE tnro-domlen OPTIONAL
    VALUE(iv_langu) TYPE sy-langu OPTIONAL
    VALUE(iv_txtshort) TYPE tnrot-txtshort OPTIONAL
    VALUE(iv_txt) TYPE tnrot-txt OPTIONAL
    VALUE(iv_percentage) TYPE tnro-percentage DEFAULT '10'
    VALUE(iv_buffer) TYPE tnro-buffer OPTIONAL
    VALUE(iv_noivbuffer) TYPE tnro-noivbuffer OPTIONAL
    VALUE(iv_yearind) TYPE tnro-yearind OPTIONAL
    VALUE(iv_nrrangenr) TYPE inriv-nrrangenr DEFAULT '01'
    VALUE(iv_from) TYPE inriv-fromnumber OPTIONAL
    VALUE(iv_to) TYPE inriv-tonumber OPTIONAL
    VALUE(iv_toyear) TYPE inriv-toyear OPTIONAL
    VALUE(iv_external) TYPE inriv-externind OPTIONAL
    VALUE(iv_devclass) TYPE devclass DEFAULT '$TMP'
    VALUE(iv_transport) TYPE trkorr OPTIONAL
  EXPORTING
    VALUE(ev_ok) TYPE char1
    VALUE(ev_message) TYPE string
    VALUE(ev_lines) TYPE string
    VALUE(ev_rolled_back) TYPE char1.

* Number range object (SNRO) generator, Remote-Enabled.
*   iv_action  READ          read-only: the object, its texts, its intervals, its package
*              CREATE        a new Z/Y object + its text + (optional) first interval
*              ADD_INTERVAL  one more interval on an existing Z/Y object
*
* The standard number range API is not Remote-Enabled and keeps its state in function
* group memory (INIT -> UPDATE -> CLOSE), so one RFC call runs the whole sequence:
*   ENQUEUE_ESTNRO -> NUMBER_RANGE_OBJECT_UPDATE 'I' (checks only, memory) ->
*   TADIR (+ request when the package is transportable) -> NUMBER_RANGE_OBJECT_CLOSE
*   (the INSERT into TNRO/TNROT) -> NUMBER_RANGE_INTERVAL_INIT/_UPDATE ->
*   NUMBER_RANGE_UPDATE_CLOSE -> COMMIT.
* A failure at any step ends in ROLLBACK WORK (ev_rolled_back = X); nothing is committed
* before the last step. Intervals (NRIV) are client-dependent customizing and are NOT put
* on a request. Z/Y namespace only; the authority checks of SNRO (S_DEVELOP, S_NUMBER)
* run here under the calling user.
*
* ev_message is a CODE, never a sentence: the code, then the arguments, a bar between. The caller holds
* the texts (gen_numrange.py), so this module carries no translatable literal (ATC ZZNDBS_ATC).
* iv_toyear: the year of the interval. Required when the object is year-dependent (TNRO-YEARIND), refused
* when it is not: SAP answers message 570 on INTERVAL-TOYEAR otherwise (DAD -> NR4 2026-12-16).
* ev_lines (READ): one line per record, tagged OBJ, TXT, IV or PKG, fields separated by a bar.

  CONSTANTS: lc_nl         TYPE string VALUE cl_abap_char_utilities=>newline,
             lc_sep        TYPE string VALUE `|`,
             lc_e_ns       TYPE string VALUE `E_NS`,
             lc_e_noexist  TYPE string VALUE `E_NOEXIST`,
             lc_e_exists   TYPE string VALUE `E_EXISTS`,
             lc_e_action   TYPE string VALUE `E_ACTION`,
             lc_e_ivboth   TYPE string VALUE `E_IVBOTH`,
             lc_e_ivorder  TYPE string VALUE `E_IVORDER`,
             lc_e_toyear   TYPE string VALUE `E_TOYEAR`,
             lc_e_noyear   TYPE string VALUE `E_NOTYEAR`,
             lc_e_auth_nr  TYPE string VALUE `E_AUTH_NUMBER`,
             lc_e_auth_dev TYPE string VALUE `E_AUTH_DEVELOP`,
             lc_e_nodom    TYPE string VALUE `E_NODOM`,
             lc_e_domain   TYPE string VALUE `E_DOMAIN`,
             lc_e_domtype  TYPE string VALUE `E_DOMTYPE`,
             lc_e_domlen   TYPE string VALUE `E_DOMLEN`,
             lc_e_tolen    TYPE string VALUE `E_TOLEN`,
             lc_e_notext   TYPE string VALUE `E_NOTEXT`,
             lc_e_buffer   TYPE string VALUE `E_BUFFER`,
             lc_e_pkg      TYPE string VALUE `E_PKG`,
             lc_e_noreq    TYPE string VALUE `E_NOREQ`,
             lc_e_req      TYPE string VALUE `E_REQ`,
             lc_e_locked   TYPE string VALUE `E_LOCKED`,
             lc_e_objchk   TYPE string VALUE `E_OBJCHK`,
             lc_e_tadir    TYPE string VALUE `E_TADIR`,
             lc_e_reqins   TYPE string VALUE `E_REQINS`,
            lc_e_noton    TYPE string VALUE `E_NOTONREQ`,
             lc_e_save     TYPE string VALUE `E_SAVE`,
             lc_e_ivinit   TYPE string VALUE `E_IVINIT`,
             lc_e_ivrefuse TYPE string VALUE `E_IVREFUSED`,
             lc_e_ivsave   TYPE string VALUE `E_IVSAVE`,
             lc_ok_read    TYPE string VALUE `OK_READ`,
             lc_ok_created TYPE string VALUE `OK_CREATED`,
             lc_ok_ivadded TYPE string VALUE `OK_INTERVAL`,
             lc_t_obj      TYPE string VALUE `OBJ`,
             lc_t_txt      TYPE string VALUE `TXT`,
             lc_t_iv       TYPE string VALUE `IV`,
             lc_t_pkg      TYPE string VALUE `PKG`,
            lc_t_req      TYPE string VALUE `REQ`.

  DATA: lv_object   TYPE tnro-object,
        lv_chk      TYPE tnro-object,
        lv_devc_chk TYPE tdevc-devclass,
        lv_msg      TYPE string,
        lv_rc       TYPE c LENGTH 1,
        ls_tnro     TYPE tnro,
        ls_tnrot    TYPE tnrot,
        lt_tnrot    TYPE STANDARD TABLE OF tnrot,
        lt_nriv     TYPE STANDARD TABLE OF nriv,
        lt_errors   TYPE STANDARD TABLE OF inoer,
        lt_err_by   TYPE SORTED TABLE OF inoer WITH NON-UNIQUE KEY msgtype,
        ls_error    TYPE inoer,
        lt_interval TYPE STANDARD TABLE OF inriv,
        ls_interval TYPE inriv,
        lt_error_iv TYPE STANDARD TABLE OF inriv,
        ls_err_info TYPE inrer,
        lv_err_occ  TYPE c LENGTH 1,
        lv_warn_occ TYPE c LENGTH 1,
        lv_datatype TYPE dd01l-datatype,
        lv_leng     TYPE dd01l-leng,
        lv_len      TYPE i,
        lv_to_len   TYPE i,
        lv_devclass TYPE devclass,
        lv_obj_name TYPE tadir-obj_name,   "TR_TADIR_INTERFACE wants CHAR 40, not NROBJ CHAR 10
        lv_trstatus TYPE e070-trstatus,
        lv_langu    TYPE sy-langu,
        lv_enqueued TYPE abap_bool,
        lv_failed   TYPE abap_bool,
        lv_exists   TYPE abap_bool,
        ls_ko200    TYPE ko200,
        lt_ko200    TYPE tredt_objects,
        lt_tadir    TYPE scts_tadir,
        lv_order    TYPE trkorr,
        lv_task     TYPE trkorr,
        lt_e071     TYPE STANDARD TABLE OF trkorr WITH EMPTY KEY.

  CLEAR: ev_ok, ev_message, ev_lines, ev_rolled_back.
  lv_object = to_upper( iv_object ).
  lv_langu  = COND #( WHEN iv_langu IS INITIAL THEN sy-langu ELSE iv_langu ).

* ---- namespace -------------------------------------------------------------
  IF lv_object IS INITIAL OR ( lv_object(1) <> 'Z' AND lv_object(1) <> 'Y' ).
    ev_message = |{ lc_e_ns }{ lc_sep }{ lv_object }|.
    RETURN.
  ENDIF.

* ---- READ ------------------------------------------------------------------
  IF iv_action = 'READ'.
    SELECT SINGLE object, domlen, percentage, buffer, noivbuffer, yearind FROM tnro
      WHERE object = @lv_object INTO CORRESPONDING FIELDS OF @ls_tnro.
    IF sy-subrc <> 0.
      ev_message = |{ lc_e_noexist }{ lc_sep }{ lv_object }|.
      RETURN.
    ENDIF.
    ev_lines = |{ lc_t_obj }{ lc_sep }{ ls_tnro-object }{ lc_sep }{ ls_tnro-domlen }{ lc_sep }{ ls_tnro-percentage }{ lc_sep }{ ls_tnro-buffer }{ lc_sep }{ ls_tnro-noivbuffer }{ lc_sep }{ ls_tnro-yearind }|.
    SELECT langu, txtshort, txt FROM tnrot WHERE object = @lv_object ORDER BY langu
      INTO CORRESPONDING FIELDS OF TABLE @lt_tnrot.
    LOOP AT lt_tnrot ASSIGNING FIELD-SYMBOL(<ls_tnrot>).
      ev_lines = |{ ev_lines }{ lc_nl }{ lc_t_txt }{ lc_sep }{ <ls_tnrot>-langu }{ lc_sep }{ <ls_tnrot>-txtshort }{ lc_sep }{ <ls_tnrot>-txt }|.
    ENDLOOP.
    SELECT subobject, nrrangenr, toyear, fromnumber, tonumber, nrlevel, externind FROM nriv
      WHERE object = @lv_object
      ORDER BY subobject, nrrangenr, toyear INTO CORRESPONDING FIELDS OF TABLE @lt_nriv.
    LOOP AT lt_nriv ASSIGNING FIELD-SYMBOL(<ls_nriv>).
      ev_lines = |{ ev_lines }{ lc_nl }{ lc_t_iv }{ lc_sep }{ <ls_nriv>-subobject }{ lc_sep }{ <ls_nriv>-nrrangenr }|.
      ev_lines = |{ ev_lines }{ lc_sep }{ <ls_nriv>-toyear }{ lc_sep }{ <ls_nriv>-fromnumber }{ lc_sep }{ <ls_nriv>-tonumber }|.
      ev_lines = |{ ev_lines }{ lc_sep }{ <ls_nriv>-nrlevel }{ lc_sep }{ <ls_nriv>-externind }|.
    ENDLOOP.
    SELECT SINGLE devclass FROM tadir
      WHERE pgmid = 'R3TR' AND object = 'NROB' AND obj_name = @lv_object
      INTO @lv_devclass.
    ev_lines = |{ ev_lines }{ lc_nl }{ lc_t_pkg }{ lc_sep }{ lv_devclass }|.
*   The request(s) the object is recorded on: the task and its request (a read-back proves it).
    lv_obj_name = lv_object.
    SELECT e~trkorr, h~strkorr FROM e071 AS e LEFT OUTER JOIN e070 AS h ON h~trkorr = e~trkorr
      WHERE e~pgmid = 'R3TR' AND e~object = 'NROB' AND e~obj_name = @lv_obj_name
      INTO TABLE @DATA(lt_req).
    LOOP AT lt_req ASSIGNING FIELD-SYMBOL(<ls_req>).
      ev_lines = |{ ev_lines }{ lc_nl }{ lc_t_req }{ lc_sep }{ <ls_req>-trkorr }{ lc_sep }{ <ls_req>-strkorr }|.
    ENDLOOP.
    ev_ok = 'X'.
    ev_message = |{ lc_ok_read }{ lc_sep }{ lv_object }|.
    RETURN.
  ENDIF.

  IF iv_action <> 'CREATE' AND iv_action <> 'ADD_INTERVAL'.
    ev_message = |{ lc_e_action }{ lc_sep }{ iv_action }|.
    RETURN.
  ENDIF.

* ---- interval input check (CREATE with an interval, and ADD_INTERVAL) -------
  IF iv_action = 'ADD_INTERVAL' OR iv_from IS NOT INITIAL OR iv_to IS NOT INITIAL.
    IF iv_from IS INITIAL OR iv_to IS INITIAL.
      ev_message = lc_e_ivboth.
      RETURN.
    ENDIF.
    IF iv_from > iv_to.
      ev_message = |{ lc_e_ivorder }{ lc_sep }{ iv_from }{ lc_sep }{ iv_to }|.
      RETURN.
    ENDIF.
  ENDIF.

  SELECT SINGLE object, yearind FROM tnro WHERE object = @lv_object INTO (@lv_chk, @DATA(lv_yearind)).
  lv_exists = xsdbool( sy-subrc = 0 ).

* ---- the year of an interval: the setting of the object decides -------------
  IF iv_from IS NOT INITIAL.
    IF iv_action = 'CREATE'.
      lv_yearind = iv_yearind.
    ENDIF.
    IF lv_yearind IS NOT INITIAL AND ( iv_toyear IS INITIAL OR iv_toyear = '0000' ).
      ev_message = |{ lc_e_toyear }{ lc_sep }{ lv_object }|.
      RETURN.
    ENDIF.
    IF lv_yearind IS INITIAL AND iv_toyear IS NOT INITIAL AND iv_toyear <> '0000'.
      ev_message = |{ lc_e_noyear }{ lc_sep }{ lv_object }{ lc_sep }{ iv_toyear }|.
      RETURN.
    ENDIF.
  ENDIF.

  IF iv_action = 'ADD_INTERVAL'.
* ---- ADD_INTERVAL preconditions ---------------------------------------------
    IF lv_exists = abap_false.
      ev_message = |{ lc_e_noexist }{ lc_sep }{ lv_object }|.
      RETURN.
    ENDIF.
    AUTHORITY-CHECK OBJECT 'S_NUMBER' ID 'NROBJ' FIELD lv_object ID 'ACTVT' FIELD '02'.
    IF sy-subrc <> 0.
      ev_message = |{ lc_e_auth_nr }{ lc_sep }{ lv_object }|.
      RETURN.
    ENDIF.
  ELSE.
* ---- CREATE preconditions ---------------------------------------------------
    IF lv_exists = abap_true.
      ev_message = |{ lc_e_exists }{ lc_sep }{ lv_object }|.
      RETURN.
    ENDIF.
    IF iv_domlen IS INITIAL.
      ev_message = lc_e_nodom.
      RETURN.
    ENDIF.
    SELECT SINGLE datatype, leng FROM dd01l
      WHERE domname = @iv_domlen AND as4local = 'A' AND as4vers = '0000'
      INTO (@lv_datatype, @lv_leng).
    IF sy-subrc <> 0.
      ev_message = |{ lc_e_domain }{ lc_sep }{ iv_domlen }|.
      RETURN.
    ENDIF.
    IF lv_datatype <> 'NUMC' AND lv_datatype <> 'CHAR'.
      ev_message = |{ lc_e_domtype }{ lc_sep }{ iv_domlen }{ lc_sep }{ lv_datatype }|.
      RETURN.
    ENDIF.
    lv_len = lv_leng.
    IF lv_len > 20.
      ev_message = |{ lc_e_domlen }{ lc_sep }{ iv_domlen }{ lc_sep }{ lv_len }|.
      RETURN.
    ENDIF.
    lv_to_len = strlen( condense( iv_to ) ).
    IF iv_to IS NOT INITIAL AND lv_to_len > lv_len.
      ev_message = |{ lc_e_tolen }{ lc_sep }{ iv_to }{ lc_sep }{ lv_len }|.
      RETURN.
    ENDIF.
    IF iv_txtshort IS INITIAL OR iv_txt IS INITIAL.
      ev_message = lc_e_notext.
      RETURN.
    ENDIF.
    IF iv_noivbuffer IS NOT INITIAL AND iv_noivbuffer <> '00000000' AND iv_buffer IS INITIAL.
      ev_message = lc_e_buffer.
      RETURN.
    ENDIF.

    lv_devclass = to_upper( iv_devclass ).
    IF lv_devclass <> '$TMP'.
      SELECT SINGLE devclass FROM tdevc WHERE devclass = @lv_devclass INTO @lv_devc_chk.
      IF sy-subrc <> 0.
        ev_message = |{ lc_e_pkg }{ lc_sep }{ lv_devclass }|.
        RETURN.
      ENDIF.
      IF iv_transport IS INITIAL.
        ev_message = |{ lc_e_noreq }{ lc_sep }{ lv_devclass }|.
        RETURN.
      ENDIF.
      SELECT SINGLE trstatus FROM e070 WHERE trkorr = @iv_transport INTO @lv_trstatus.
      IF sy-subrc <> 0 OR lv_trstatus <> 'D'.
        ev_message = |{ lc_e_req }{ lc_sep }{ iv_transport }|.
        RETURN.
      ENDIF.
    ENDIF.

    AUTHORITY-CHECK OBJECT 'S_DEVELOP' ID 'DEVCLASS' FIELD lv_devclass
                                       ID 'OBJTYPE'  FIELD 'NROB'
                                       ID 'OBJNAME'  FIELD lv_object
                                       ID 'P_GROUP'  DUMMY
                                       ID 'ACTVT'    FIELD '01'.
    IF sy-subrc <> 0.
      ev_message = |{ lc_e_auth_dev }{ lc_sep }{ lv_object }{ lc_sep }{ lv_devclass }|.
      RETURN.
    ENDIF.
  ENDIF.

* ---- lock ------------------------------------------------------------------
  CALL FUNCTION 'ENQUEUE_ESTNRO'
    EXPORTING
      object       = lv_object
    EXCEPTIONS
      foreign_lock = 1
      error_message = 98
      OTHERS        = 99.
  IF sy-subrc <> 0.
    ev_message = |{ lc_e_locked }{ lc_sep }{ lv_object }|.
    RETURN.
  ENDIF.
  lv_enqueued = abap_true.

* ---- the writing sequence: one pass, EXIT on the first failure ----------------
  DO 1 TIMES.

    IF iv_action = 'CREATE'.
      ls_tnro-object     = lv_object.
      ls_tnro-domlen     = iv_domlen.
      ls_tnro-percentage = iv_percentage.
      ls_tnro-buffer     = iv_buffer.
      ls_tnro-noivbuffer = iv_noivbuffer.
      ls_tnro-yearind    = iv_yearind.
      ls_tnrot-langu     = lv_langu.
      ls_tnrot-object    = lv_object.
      ls_tnrot-txtshort  = iv_txtshort.
      ls_tnrot-txt       = iv_txt.

      CALL FUNCTION 'NUMBER_RANGE_OBJECT_UPDATE'
        EXPORTING
          indicator                 = 'I'
          object_attributes         = ls_tnro
          object_text               = ls_tnrot
        IMPORTING
          returncode                = lv_rc
        TABLES
          errors                    = lt_errors
        EXCEPTIONS
          object_already_exists     = 1
          object_attributes_missing = 2
          object_not_found          = 3
          object_text_missing       = 4
          wrong_indicator           = 5
          error_message             = 98
          OTHERS                    = 99.
      IF sy-subrc <> 0.
        MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
                WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_msg.
        ev_message = |{ lc_e_objchk }{ lc_sep }{ sy-subrc }{ lc_sep }{ lv_msg }|.
        lv_failed = abap_true.
        EXIT.
      ENDIF.

*     The first error of the check, if any (a table expression, not a loop: ATC)
      lt_err_by = lt_errors.
      ls_error = COND #( WHEN line_exists( lt_err_by[ msgtype = 'E' ] ) THEN lt_err_by[ msgtype = 'E' ]
                         WHEN line_exists( lt_err_by[ msgtype = 'A' ] ) THEN lt_err_by[ msgtype = 'A' ]
                         WHEN line_exists( lt_err_by[ msgtype = 'X' ] ) THEN lt_err_by[ msgtype = 'X' ] ).
      IF ls_error IS NOT INITIAL.
        MESSAGE ID ls_error-msgid TYPE 'S' NUMBER ls_error-msgnumber
                WITH ls_error-msgvar1 ls_error-msgvar2 ls_error-msgvar3 ls_error-msgvar4
                INTO lv_msg.
        ev_message = |{ lc_e_objchk }{ lc_sep }{ ls_error-fieldname }{ lc_sep }{ lv_msg }|.
        lv_failed = abap_true.
        EXIT.
      ENDIF.
      IF lv_rc = 'E'.
        ev_message = |{ lc_e_objchk }{ lc_sep }{ lv_rc }{ lc_sep }|.
        lv_failed = abap_true.
        EXIT.
      ENDIF.

*     Object directory entry (+ request), before CLOSE, which reads the package from TADIR
      lv_obj_name = lv_object.
      CALL FUNCTION 'TR_TADIR_INTERFACE'
        EXPORTING
          wi_test_modus       = space
          wi_tadir_pgmid      = 'R3TR'
          wi_tadir_object     = 'NROB'
          wi_tadir_obj_name   = lv_obj_name
          wi_tadir_devclass   = lv_devclass
          wi_tadir_author     = sy-uname
          wi_tadir_masterlang = lv_langu
        EXCEPTIONS
          error_message       = 98
          OTHERS              = 99.
      IF sy-subrc <> 0.
        MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
                WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_msg.
        ev_message = |{ lc_e_tadir }{ lc_sep }{ lv_msg }|.
        lv_failed = abap_true.
        EXIT.
      ENDIF.

      IF lv_devclass <> '$TMP'.
*       TRINT_OBJECTS_CHECK_AND_INSERT without a dialog answered 0 on NS4 and recorded nothing
*       (2026-11-26, the object stood in a transportable package on no request). RS_CORR_INSERT
*       with suppress_dialog is how the view and search help generators of the kit record theirs.
        CALL FUNCTION 'RS_CORR_INSERT'
          EXPORTING
            object                   = lv_obj_name
            object_class             = 'NROB'
            mode                     = 'I'
            global_lock              = 'X'
            devclass                 = lv_devclass
            korrnum                  = iv_transport
            use_korrnum_immediatedly = 'X'
            suppress_dialog          = 'X'
          EXCEPTIONS
            cancelled                = 1
            permission_failure       = 2
            unknown_objectclass      = 3
            error_message            = 98
            OTHERS                   = 99.
        IF sy-subrc <> 0.
          MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
                  WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_msg.
          ev_message = |{ lc_e_reqins }{ lc_sep }{ sy-subrc } { lv_msg }|.
          lv_failed = abap_true.
          EXIT.
        ENDIF.
        SELECT e~trkorr FROM e071 AS e INNER JOIN e070 AS h ON h~trkorr = e~trkorr "#R001 the DO runs once: a block to EXIT from
          WHERE e~pgmid = 'R3TR' AND e~object = 'NROB' AND e~obj_name = @lv_obj_name
            AND ( e~trkorr = @iv_transport OR h~strkorr = @iv_transport )
          INTO TABLE @lt_e071.
        IF lt_e071 IS INITIAL.
          ev_message = |{ lc_e_noton }{ lc_sep }{ lv_obj_name }{ lc_sep }{ iv_transport }|.
          lv_failed = abap_true.
          EXIT.
        ENDIF.
      ENDIF.

      CALL FUNCTION 'NUMBER_RANGE_OBJECT_CLOSE'
        EXPORTING
          object                 = lv_object
        EXCEPTIONS
          object_not_initialized = 1
          error_message          = 98
          OTHERS                 = 99.
      IF sy-subrc <> 0.
        MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
                WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_msg.
        ev_message = |{ lc_e_save }{ lc_sep }{ sy-subrc }{ lc_sep }{ lv_msg }|.
        lv_failed = abap_true.
        EXIT.
      ENDIF.
    ENDIF.

    IF iv_from IS NOT INITIAL.
      CALL FUNCTION 'NUMBER_RANGE_INTERVAL_INIT'
        EXPORTING
          object            = lv_object
        EXCEPTIONS
          no_interval_found = 1
          object_not_found  = 2
          error_message     = 98
          OTHERS            = 99.
      IF sy-subrc > 1.
        MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
                WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_msg.
        ev_message = |{ lc_e_ivinit }{ lc_sep }{ sy-subrc }{ lc_sep }{ lv_msg }|.
        lv_failed = abap_true.
        EXIT.
      ENDIF.

      CLEAR ls_interval.
      ls_interval-nrrangenr  = iv_nrrangenr.
      ls_interval-toyear     = COND #( WHEN iv_toyear IS INITIAL THEN '0000' ELSE iv_toyear ).
      ls_interval-fromnumber = iv_from.
      ls_interval-tonumber   = iv_to.
      ls_interval-externind  = iv_external.
      ls_interval-procind    = 'I'.
      APPEND ls_interval TO lt_interval.

      CALL FUNCTION 'NUMBER_RANGE_INTERVAL_UPDATE'
        EXPORTING
          object           = lv_object
        IMPORTING
          error            = ls_err_info
          error_occured    = lv_err_occ
          warning_occured  = lv_warn_occ
        TABLES
          error_iv         = lt_error_iv
          interval         = lt_interval
        EXCEPTIONS
          object_not_found = 1
          error_message    = 98
          OTHERS           = 99.
      IF sy-subrc <> 0 OR lv_err_occ = 'X'.
        ev_message = |{ lc_e_ivrefuse }{ lc_sep }{ iv_nrrangenr }{ lc_sep }{ iv_from }{ lc_sep }{ iv_to }|.
        ev_message = |{ ev_message }{ lc_sep }{ ls_err_info-msgnr }{ lc_sep }{ ls_err_info-tablename }|.
        ev_message = |{ ev_message }{ lc_sep }{ ls_err_info-fieldname }{ lc_sep }{ ls_err_info-tabix }|.
        lv_failed = abap_true.
        EXIT.
      ENDIF.

      CALL FUNCTION 'NUMBER_RANGE_UPDATE_CLOSE'
        EXPORTING
          object                 = lv_object
        EXCEPTIONS
          no_changes_made        = 1
          object_not_initialized = 2
          error_message          = 98
          OTHERS                 = 99.
      IF sy-subrc <> 0.
        MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
                WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_msg.
        ev_message = |{ lc_e_ivsave }{ lc_sep }{ sy-subrc }{ lc_sep }{ lv_msg }|.
        lv_failed = abap_true.
        EXIT.
      ENDIF.
    ENDIF.

  ENDDO.

  IF lv_failed = abap_true.
    ROLLBACK WORK.
    IF lv_enqueued = abap_true.
      CALL FUNCTION 'DEQUEUE_ESTNRO' "#R009 releasing our own lock: the session ends it anyway
        EXPORTING
          object = lv_object
        EXCEPTIONS
          error_message = 98
          OTHERS        = 99.
    ENDIF.
    ev_rolled_back = 'X'.
    RETURN.
  ENDIF.

  COMMIT WORK AND WAIT.
  CALL FUNCTION 'DEQUEUE_ESTNRO' "#R009 releasing our own lock: the session ends it anyway
    EXPORTING
      object = lv_object
    EXCEPTIONS
      error_message = 98
      OTHERS        = 99.
  ev_ok = 'X'.
  ev_message = SWITCH #( iv_action
    WHEN 'CREATE'       THEN |{ lc_ok_created }{ lc_sep }{ lv_object }|
    WHEN 'ADD_INTERVAL' THEN |{ lc_ok_ivadded }{ lc_sep }{ iv_nrrangenr }{ lc_sep }{ lv_object }| ).

ENDFUNCTION.
