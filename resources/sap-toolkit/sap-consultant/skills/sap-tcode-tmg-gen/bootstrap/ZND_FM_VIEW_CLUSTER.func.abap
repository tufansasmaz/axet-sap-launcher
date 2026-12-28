FUNCTION znd_fm_view_cluster
  IMPORTING
    VALUE(iv_mode) TYPE char10 DEFAULT 'READ'
    VALUE(iv_vcl) TYPE vcl_name
    VALUE(iv_text) TYPE ddtext OPTIONAL
    VALUE(iv_objects) TYPE string OPTIONAL
    VALUE(iv_devclass) TYPE devclass DEFAULT '$TMP'
    VALUE(iv_transport) TYPE trkorr OPTIONAL
  EXPORTING
    VALUE(ev_rc) TYPE i
    VALUE(ev_message) TYPE string
    VALUE(ev_tree) TYPE string.

* View cluster (SE54 > Edit view cluster, maintained in SM34; TADIR R3TR VCLS), Remote-Enabled.
* SE54's editor is a dialog. The definition is written with VIEWCLUSTER_SAVE_DEFINITION, the call
* abapGit uses for the same object; that FM only fills VCLDIR(T), VCLSTRUC(T), VCLSTRUDEP and VCLMF,
* so the TADIR entry and the request are RS_CORR_INSERT's, and the customizing object (OBJH/OBJS type
* C, TADIR R3TR TOBJ <name>C) is OBJ_GENERATE's - VIEWCLUSTER_COPY_DEFINITION makes the same two
* calls. Without that object SM34 opens the cluster but dumps on save (OBJECTS_OBJREF_NOT_ASSIGNED_NO
* in CL_BCFG_CHANGE_LOG_SERVICE, measured on S25). Layout read from clusters SE54 made:
*   every object a maintenance dialog (TVDIR), OBJPOS 01.. in the order given, OBJLEVEL its depth
*   a header object: PREDOBJECT = itself, DEPENDENCY 'R', and one VCLSTRUDEP row with an empty
*     OBJFIELD and PREDOBJECT = itself; the first object is STARTOBJ 'X'
*   a dependent object: PREDOBJECT = its parent, DEPENDENCY 'S' (one parent entry) or 'M'
*     (several), and one VCLSTRUDEP row per key field it shares with the parent
*   VCLDIR-CHANGEDATE is what makes a cluster active: SM34 and VIEWCLUSTER_GET_DEFINITION
*     refuse one without it (SV 552). SE54's activation only checks and then sets it; the checks
*     it makes (dialogs exist, dependencies tie key fields) are made here before the save.
*
* IV_MODE:
*   READ    the cluster in EV_TREE, one line per object: <pos>|<level>|<object>|<parent>|<dep>|<text>
*           followed by one line per field dependency:   F|<object>|<field>|<parent>|<parent field>
*   CREATE  a new cluster IV_VCL titled IV_TEXT holding IV_OBJECTS; never overwrites one
* IV_OBJECTS: entries separated by '|', parents before children, each
*   "<object>"                    a header object
*   "<object><<parent>"           dependent, one parent entry   (DEPENDENCY S)
*   "<object><<<parent>"          dependent, several parents    (DEPENDENCY M)
*   any of these + "=<text>"      the object's text in the cluster's navigation (else DD02T)
* A dependent object's key fields are tied to the parent's key fields of the same name (client
* excluded); one that shares none is refused - SE54 is where a field mapping by hand is made.
* Only Z/Y clusters are written; every object must have a generated maintenance dialog.

  CONSTANTS lc_sep TYPE string VALUE `|`.   " EV_TREE's column separator

  TYPES: BEGIN OF ty_obj,
           object TYPE vim_name,
           parent TYPE vim_name,
           dep    TYPE objdep,
           text   TYPE vimdline,
           level  TYPE i,
         END OF ty_obj,
         BEGIN OF ty_key,
           obj   TYPE vim_name,
           field TYPE fieldname,
         END OF ty_key.
  DATA: ls_dir    TYPE v_vcldir,
        lt_struc  TYPE STANDARD TABLE OF v_vclstruc,
        lt_dep    TYPE STANDARD TABLE OF vclstrudep,
        lt_mf     TYPE STANDARD TABLE OF vclmf,
        lt_objs   TYPE STANDARD TABLE OF ty_obj WITH EMPTY KEY,
        ls_obj    TYPE ty_obj,
        lt_raw    TYPE STANDARD TABLE OF string WITH EMPTY KEY,
        lv_spec   TYPE string,
        lv_text   TYPE string,
        lv_name   TYPE string,
        lv_parent TYPE string,
        lt_keys   TYPE SORTED TABLE OF ty_key WITH UNIQUE KEY obj field,
        lt_names  TYPE STANDARD TABLE OF vim_name WITH EMPTY KEY,
        lv_pos    TYPE i,
        lv_shared TYPE i,
        lv_devc   TYPE devclass,
        lv_korr   TYPE trkorr,
        lv_object TYPE e071-obj_name,
        lv_line   TYPE string.

  CLEAR: ev_rc, ev_message, ev_tree.

  IF iv_mode <> 'READ' AND iv_mode <> 'CREATE'.
    ev_rc = 8.
    ev_message = |Unknown IV_MODE '{ iv_mode }' - READ / CREATE|.
    RETURN.
  ENDIF.

  SELECT SINGLE vclname FROM vcldir WHERE vclname = @iv_vcl INTO @DATA(lv_have).
  IF iv_mode = 'READ'.
    IF sy-subrc <> 0.
      ev_rc = 8.
      ev_message = |View cluster { iv_vcl } not found|.
      RETURN.
    ENDIF.
*   read from the tables, not VIEWCLUSTER_GET_DEFINITION: that one refuses a cluster SE54 never
*   activated (VCLDIR-CHANGEDATE initial), and those are exactly the ones worth looking at
    SELECT SINGLE changedate FROM vcldir WHERE vclname = @iv_vcl INTO @DATA(lv_changed).
    SELECT spras, text FROM vcldirt WHERE vclname = @iv_vcl INTO TABLE @DATA(lt_dirt).
    SELECT vclname, object, predobject, dependency, objpos, objlevel, startobj, suppress, cardinal
      FROM vclstruc WHERE vclname = @iv_vcl ORDER BY objpos
      INTO CORRESPONDING FIELDS OF TABLE @lt_struc.
    SELECT spras, object, objecttext FROM vclstruct WHERE vclname = @iv_vcl
      INTO TABLE @DATA(lt_strt).
    SELECT vclname, object, objfield, predobject, predfield, nokeyfield
      FROM vclstrudep WHERE vclname = @iv_vcl INTO CORRESPONDING FIELDS OF TABLE @lt_dep.
    SELECT SINGLE @abap_true FROM objh WHERE objectname = @iv_vcl AND objecttype = 'C'
      INTO @DATA(lv_has_objh).
    ls_dir-text = VALUE #( lt_dirt[ spras = sy-langu ]-text
                           DEFAULT VALUE #( lt_dirt[ 1 ]-text OPTIONAL ) ).
    LOOP AT lt_struc INTO DATA(ls_s).
      ls_s-objecttext = VALUE #( lt_strt[ spras = sy-langu object = ls_s-object ]-objecttext
                                 DEFAULT VALUE #( lt_strt[ object = ls_s-object ]-objecttext OPTIONAL ) ).
      ev_tree = ev_tree && |{ ls_s-objpos }{ lc_sep }{ ls_s-objlevel }{ lc_sep }{ ls_s-object }{ lc_sep }| &&
                |{ COND #( WHEN ls_s-predobject <> ls_s-object THEN ls_s-predobject ) }{ lc_sep }| &&
                |{ ls_s-dependency }{ lc_sep }{ ls_s-objecttext }{ cl_abap_char_utilities=>newline }|.
    ENDLOOP.
    LOOP AT lt_dep INTO DATA(ls_rd) WHERE objfield IS NOT INITIAL.
      ev_tree = ev_tree && |F{ lc_sep }{ ls_rd-object }{ lc_sep }{ ls_rd-objfield }{ lc_sep }{ ls_rd-predobject }{ lc_sep }| &&
                |{ ls_rd-predfield }{ cl_abap_char_utilities=>newline }|.
    ENDLOOP.
    ev_message = |{ iv_vcl } "{ ls_dir-text }": { lines( lt_struc ) } object(s)|.
    IF lv_changed IS INITIAL.
      ev_message = ev_message && `, not active (SE54 never activated it)`.
    ELSE.
      ev_message = ev_message && |, active since { lv_changed DATE = ISO }|.
    ENDIF.
    IF lv_has_objh IS INITIAL.
      ev_message = ev_message && `, no customizing object OBJH type C (SM34 dumps on save)`.
    ENDIF.
    RETURN.
  ENDIF.

* ---- CREATE ---------------------------------------------------------------------------------
  IF iv_vcl(1) <> 'Z' AND iv_vcl(1) <> 'Y'.
    ev_rc = 8.
    ev_message = |Only a Z/Y view cluster is written: { iv_vcl }|.
    RETURN.
  ENDIF.
  IF lv_have IS NOT INITIAL.
    ev_rc = 4.
    ev_message = |View cluster { iv_vcl } exists - CREATE never overwrites one (change it in SE54)|.
    RETURN.
  ENDIF.
  SELECT SINGLE obj_name FROM tadir
    WHERE pgmid = 'R3TR' AND object = 'VCLS' AND obj_name = @iv_vcl INTO @DATA(lv_tadir).
  IF sy-subrc = 0.
    ev_rc = 8.
    ev_message = |{ iv_vcl } has a TADIR entry but no definition - clean it up in SE54 first|.
    RETURN.
  ENDIF.
  IF iv_text IS INITIAL.
    ev_rc = 8.
    ev_message = |A view cluster needs a title: IV_TEXT|.
    RETURN.
  ENDIF.

  lv_devc = iv_devclass.
  IF lv_devc(1) <> '$' AND lv_devc(1) <> 'Z' AND lv_devc(1) <> 'Y'.
    ev_rc = 8.
    ev_message = |Package { lv_devc } is not a customer package - only $ or Z/Y packages are written|.
    RETURN.
  ENDIF.
  IF lv_devc(1) <> '$'.
    SELECT SINGLE devclass FROM tdevc WHERE devclass = @lv_devc INTO @DATA(lv_tdevc).
    IF sy-subrc <> 0.
      ev_rc = 8.
      ev_message = |Package { lv_devc } does not exist|.
      RETURN.
    ENDIF.
    IF iv_transport IS INITIAL.
      ev_rc = 8.
      ev_message = |Package { lv_devc } is transportable and needs IV_TRANSPORT (ask, never invent one)|.
      RETURN.
    ENDIF.
    SELECT SINGLE trstatus FROM e070 WHERE trkorr = @iv_transport INTO @DATA(lv_trst).
    IF sy-subrc <> 0 OR ( lv_trst <> 'D' AND lv_trst <> 'L' ).
      ev_rc = 8.
      ev_message = |Request { iv_transport } does not exist or is no longer modifiable|.
      RETURN.
    ENDIF.
  ENDIF.

* the objects, in the order given
  SPLIT iv_objects AT '|' INTO TABLE lt_raw.
  LOOP AT lt_raw INTO lv_spec.
    CONDENSE lv_spec.
    CHECK lv_spec IS NOT INITIAL.
    CLEAR: ls_obj, lv_text, lv_parent.
    lv_line = lv_spec.
    SPLIT lv_line AT '=' INTO lv_spec lv_text.
    IF lv_spec CS '<<'.
      SPLIT lv_spec AT '<<' INTO lv_name lv_parent.
      ls_obj-dep = 'M'.
    ELSEIF lv_spec CS '<'.
      SPLIT lv_spec AT '<' INTO lv_name lv_parent.
      ls_obj-dep = 'S'.
    ELSE.
      lv_name = lv_spec.
      ls_obj-dep = 'R'.
    ENDIF.
    ls_obj-object = to_upper( condense( lv_name ) ).
    ls_obj-parent = to_upper( condense( lv_parent ) ).
    ls_obj-text = condense( lv_text ).
    IF ls_obj-object IS INITIAL OR ( ls_obj-dep <> 'R' AND ls_obj-parent IS INITIAL ).
      ev_rc = 8.
      ev_message = |Entry "{ lv_spec }" names no object or no parent|.
      RETURN.
    ENDIF.
    IF line_exists( lt_objs[ object = ls_obj-object ] ).
      ev_rc = 8.
      ev_message = |{ ls_obj-object } is listed twice|.
      RETURN.
    ENDIF.
    IF ls_obj-dep = 'R'.
      ls_obj-level = 1.
    ELSE.
      READ TABLE lt_objs INTO DATA(ls_par) WITH KEY object = ls_obj-parent.
      IF sy-subrc <> 0.
        ev_rc = 8.
        ev_message = |{ ls_obj-object }: parent { ls_obj-parent } must be listed before it|.
        RETURN.
      ENDIF.
      ls_obj-level = ls_par-level + 1.
    ENDIF.
    APPEND ls_obj TO lt_objs.
    APPEND ls_obj-object TO lt_names.
  ENDLOOP.
  IF lt_objs IS INITIAL.
    ev_rc = 8.
    ev_message = |IV_OBJECTS names no object|.
    RETURN.
  ENDIF.
  IF lt_objs[ 1 ]-dep <> 'R'.
    ev_rc = 8.
    ev_message = |The first object is the start object and must be a header object (no parent)|.
    RETURN.
  ENDIF.

* every object a generated maintenance dialog (lt_names holds at least the first object)
  IF lt_names IS INITIAL.
    ev_rc = 8.
    ev_message = `IV_OBJECTS holds no object`.
    RETURN.
  ENDIF.
  SELECT tabname, area FROM tvdir FOR ALL ENTRIES IN @lt_names
    WHERE tabname = @lt_names-table_line INTO TABLE @DATA(lt_tvdir).
  LOOP AT lt_objs INTO ls_obj.
    IF NOT line_exists( lt_tvdir[ tabname = ls_obj-object ] ).
      ev_rc = 8.
      ev_message = |{ ls_obj-object } has no maintenance dialog (generate its TMG first)|.
      RETURN.
    ENDIF.
  ENDLOOP.

* key fields of every object: a table's from DD03L, a view's from DD27S; the client is no tie
  SELECT tabname, fieldname, datatype FROM dd03l FOR ALL ENTRIES IN @lt_names
    WHERE tabname = @lt_names-table_line AND as4local = 'A' AND keyflag = 'X'
    INTO TABLE @DATA(lt_tkey).
  SELECT viewname, viewfield, tabname, fieldname FROM dd27s FOR ALL ENTRIES IN @lt_names
    WHERE viewname = @lt_names-table_line AND as4local = 'A' AND keyflag = 'X'
    INTO TABLE @DATA(lt_vkey).
  LOOP AT lt_tkey INTO DATA(ls_tk) WHERE datatype <> 'CLNT'.
    INSERT VALUE #( obj = ls_tk-tabname field = ls_tk-fieldname ) INTO TABLE lt_keys.
  ENDLOOP.
  LOOP AT lt_vkey INTO DATA(ls_vk) WHERE fieldname <> 'MANDT' AND fieldname <> 'CLIENT'.
    INSERT VALUE #( obj = ls_vk-viewname field = ls_vk-viewfield ) INTO TABLE lt_keys.
  ENDLOOP.
  SELECT tabname, ddtext FROM dd02t FOR ALL ENTRIES IN @lt_names
    WHERE tabname = @lt_names-table_line AND ddlanguage = @sy-langu AND as4local = 'A'
    INTO TABLE @DATA(lt_ddtext).
  SELECT viewname, ddtext FROM dd25t FOR ALL ENTRIES IN @lt_names
    WHERE viewname = @lt_names-table_line AND ddlanguage = @sy-langu AND as4local = 'A'
    INTO TABLE @DATA(lt_vtext).

* the definition
  ls_dir-vclname = iv_vcl.
  ls_dir-text = iv_text.
  ls_dir-author = sy-uname.
  ls_dir-changedate = sy-datum.
  LOOP AT lt_objs INTO ls_obj.
    lv_pos = sy-tabix.
    IF ls_obj-text IS INITIAL.
      ls_obj-text = VALUE #( lt_ddtext[ tabname = ls_obj-object ]-ddtext
                             DEFAULT VALUE #( lt_vtext[ viewname = ls_obj-object ]-ddtext OPTIONAL ) ).
    ENDIF.
    APPEND VALUE #( vclname = iv_vcl object = ls_obj-object objecttext = ls_obj-text
                    predobject = COND #( WHEN ls_obj-dep = 'R' THEN ls_obj-object ELSE ls_obj-parent )
                    dependency = ls_obj-dep objpos = lv_pos objlevel = ls_obj-level
                    startobj = COND #( WHEN lv_pos = 1 THEN 'X' ) ) TO lt_struc.
    IF ls_obj-dep = 'R'.
      APPEND VALUE #( vclname = iv_vcl object = ls_obj-object predobject = ls_obj-object ) TO lt_dep.
      CONTINUE.
    ENDIF.
    lv_shared = 0.
    LOOP AT lt_keys INTO DATA(ls_key) WHERE obj = ls_obj-object.
      IF line_exists( lt_keys[ obj = ls_obj-parent field = ls_key-field ] ).
        APPEND VALUE #( vclname = iv_vcl object = ls_obj-object objfield = ls_key-field
                        predobject = ls_obj-parent predfield = ls_key-field ) TO lt_dep.
        lv_shared = lv_shared + 1.
      ENDIF.
    ENDLOOP.
    IF lv_shared = 0.
      ev_rc = 8.
      ev_message = |{ ls_obj-object } shares no key field with { ls_obj-parent } - | &&
                   |map the fields by hand in SE54|.
      RETURN.
    ENDIF.
  ENDLOOP.

* TADIR entry and request first: if the package or the request refuses, nothing is written
  lv_object = iv_vcl.
  lv_korr = iv_transport.
  CALL FUNCTION 'RS_CORR_INSERT'
    EXPORTING
      object              = lv_object
      object_class        = 'VCLS'
      mode                = 'I'
      global_lock         = 'X'
      devclass            = lv_devc
      korrnum             = lv_korr
      use_korrnum_immediatedly = COND #( WHEN lv_korr IS NOT INITIAL THEN 'X' )
      master_language     = sy-langu
      suppress_dialog     = 'X'
    IMPORTING
      korrnum             = lv_korr
    EXCEPTIONS
      cancelled           = 1
      permission_failure  = 2
      unknown_objectclass = 3
      error_message       = 98
      OTHERS              = 99.
  IF sy-subrc <> 0.
    ev_rc = 8.
    MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
      WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO lv_line.
    ev_message = |RS_CORR_INSERT { iv_vcl } subrc { sy-subrc }: { lv_line }|.
    RETURN.
  ENDIF.

  CALL FUNCTION 'VIEWCLUSTER_SAVE_DEFINITION'
    EXPORTING
      vcldir_entry   = ls_dir
    TABLES
      vclstruc_tab   = lt_struc
      vclstrudep_tab = lt_dep
      vclmf_tab      = lt_mf
    EXCEPTIONS
      error_message  = 98
      OTHERS         = 99.
  IF sy-subrc <> 0.
    DATA(lv_save_rc) = sy-subrc.
    MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
      WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO DATA(lv_save_msg).
    ROLLBACK WORK.
    ev_rc = 8.
    ev_message = |VIEWCLUSTER_SAVE_DEFINITION { iv_vcl } subrc { lv_save_rc }: { lv_save_msg } - nothing saved|.
    RETURN.
  ENDIF.
  CALL FUNCTION 'OBJ_GENERATE'
    EXPORTING
      iv_korrnum            = lv_korr
      iv_objectname         = iv_vcl
      iv_objecttype         = 'C'
      iv_maint_mode         = 'I'
      iv_devclass           = lv_devc
    EXCEPTIONS
      illegal_call          = 1
      object_not_found      = 2
      generate_error        = 3
      transport_error       = 4
      object_enqueue_failed = 5
      error_message         = 98
      OTHERS                = 99.
  IF sy-subrc <> 0.
    DATA(lv_gen_rc) = sy-subrc.
    MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno
      WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO DATA(lv_gen_msg).
    ROLLBACK WORK.
    ev_rc = 8.
    ev_message = |OBJ_GENERATE { iv_vcl } subrc { lv_gen_rc }: { lv_gen_msg } - nothing saved; | &&
                 |the TADIR entry RS_CORR_INSERT wrote may remain (SE54 deletes it)|.
    RETURN.
  ENDIF.
  COMMIT WORK AND WAIT.

  LOOP AT lt_struc INTO DATA(ls_out).
    ev_tree = ev_tree && |{ ls_out-objpos }{ lc_sep }{ ls_out-objlevel }{ lc_sep }{ ls_out-object }{ lc_sep }| &&
              |{ COND #( WHEN ls_out-predobject <> ls_out-object THEN ls_out-predobject ) }{ lc_sep }| &&
              |{ ls_out-dependency }{ lc_sep }{ ls_out-objecttext }{ cl_abap_char_utilities=>newline }|.
  ENDLOOP.
  LOOP AT lt_dep INTO DATA(ls_d) WHERE objfield IS NOT INITIAL.
    ev_tree = ev_tree && |F{ lc_sep }{ ls_d-object }{ lc_sep }{ ls_d-objfield }{ lc_sep }{ ls_d-predobject }{ lc_sep }| &&
              |{ ls_d-predfield }{ cl_abap_char_utilities=>newline }|.
  ENDLOOP.
  ev_message = |{ iv_vcl } created: { lines( lt_struc ) } object(s), | &&
               |{ COND #( WHEN lv_korr IS INITIAL THEN |package { lv_devc }| ELSE |request { lv_korr }| ) }|.
ENDFUNCTION.
