FUNCTION znd_fm_area_menu
  IMPORTING
    VALUE(iv_mode) TYPE char10 DEFAULT 'READ'
    VALUE(iv_menu) TYPE hier_treeg
    VALUE(iv_text) TYPE hier_text OPTIONAL
    VALUE(iv_items) TYPE string OPTIONAL
    VALUE(iv_devclass) TYPE devclass DEFAULT '$TMP'
    VALUE(iv_transport) TYPE trkorr OPTIONAL
  EXPORTING
    VALUE(ev_rc) TYPE i
    VALUE(ev_message) TYPE string
    VALUE(ev_tree) TYPE string.

* Area menu (SE43, TADIR R3TR SHI3, TTREE type BMENU), Remote-Enabled. SE43's own
* BMENU_CREATE_TREE is a dialog, so the tree is written with STREE_HIERARCHY_SAVE, the call
* abapGit uses for the same object. The layout was read from an area menu SE43 made:
*   root node <MENU>_T, NODE_TYPE 'NULL' (the text, not an empty field), level 01,
*     reference BMFR HLB0009009
*   folder node, NODE_TYPE 'NULL', reference BMFR HLA0009999, a text
*   (an empty NODE_TYPE saves and reads back, but SE43 then answers 1X 131 "The selected
*   structure cannot be displayed" - measured on S25)
*   t-code node, NODE_TYPE TCOD, references BMFR HLA0009999 and TCOD <t-code>, a text
*   siblings are chained by BROTHER_ID = the node to their left (initial for the first).
*
* IV_MODE:
*   READ    the tree in EV_TREE, one node per line: <level>|<F or T>|<text>|<t-code>
*   CREATE  a new menu IV_MENU titled IV_TEXT holding IV_ITEMS; never overwrites one
*   ADD     IV_ITEMS into an existing menu: a folder found by its text is reused, a t-code
*           already in that folder is skipped, new nodes go after the last child
* IV_ITEMS: entries separated by '|', each "<folder>><folder>:<TCODE>". Folders are created as
*   needed; "<folder>:" is a folder alone, ":<TCODE>" a t-code directly under the root. A
*   t-code node takes its text from TSTCT in the logon language.
* Only Z/Y menus are written, every t-code must exist (TSTC), nothing is deleted.
* The package is a local ($) or Z/Y one. An existing menu keeps the package it is in
* (TADIR), whatever IV_DEVCLASS says. A transportable package needs IV_TRANSPORT, a request
* that exists and is still modifiable; the menu's dependent entries (SHI6, SHI7, TABU, SAP
* note 455542) then go into it as abapGit records them. ADD keeps the menu's title in every
* language it has and refuses IV_TEXT (a rename is SE43's). The menu is locked
* (STREE_STRUCTURE_ENQUEUE) from the read to the save.

  TYPES: BEGIN OF ty_item,
           folders TYPE STANDARD TABLE OF hier_text WITH EMPTY KEY,
           tcode   TYPE tcode,
         END OF ty_item.
  DATA: lt_nodes  TYPE STANDARD TABLE OF hier_iface,
        lt_refs   TYPE STANDARD TABLE OF hier_ref,
        lt_texts  TYPE STANDARD TABLE OF hier_texts,
        lt_titles TYPE STANDARD TABLE OF ttreet,
        ls_msg    TYPE hier_mess,
        ls_head   TYPE ttree,
        lt_items  TYPE STANDARD TABLE OF ty_item WITH EMPTY KEY,
        ls_item   TYPE ty_item,
        lt_raw    TYPE STANDARD TABLE OF string WITH EMPTY KEY,
        lv_raw    TYPE string,
        lv_path   TYPE string,
        lv_code   TYPE string,
        lt_seg    TYPE STANDARD TABLE OF string WITH EMPTY KEY,
        lv_seg    TYPE string,
        lv_root   TYPE hier_guid,
        lv_parent TYPE hier_guid,
        lv_found  TYPE hier_guid,
        lv_last   TYPE hier_guid,
        lv_new    TYPE hier_guid,
        lv_level  TYPE seu_level,
        lv_lang   TYPE sy-langu,
        lv_added  TYPE i,
        lv_skip   TYPE i,
        lt_codes  TYPE STANDARD TABLE OF tcode WITH EMPTY KEY,
        lt_tstc   TYPE STANDARD TABLE OF tstc WITH EMPTY KEY,
        lt_tstct  TYPE STANDARD TABLE OF tstct WITH EMPTY KEY,
        lt_objs   TYPE STANDARD TABLE OF e071 WITH EMPTY KEY,
*       TR_RECORD_OBJ_CHANGE_TO_REQ types IT_OBJECTS / IT_KEYS with TREDT_OBJECTS
*       (KO200 lines) and TREDT_KEYS (E071K lines), read from the FM on a routed S/4
*       system. Any other table type - WITH EMPTY KEY, or TR_OBJECTS with E071
*       lines - dumps CALL_FUNCTION_CONFLICT_TAB_TYP ("Type conflict in a function
*       module call"), 10.12.2026.
        lt_keys   TYPE tredt_keys,
        lt_ko200  TYPE tredt_objects,
        ls_tadir  TYPE tadir,
        lv_devc   TYPE devclass,
        lv_guard  TYPE i,
        lv_locked TYPE abap_bool,
        lv_line   TYPE string.

  CLEAR: ev_rc, ev_message, ev_tree.

  IF iv_mode <> 'READ' AND iv_mode <> 'CREATE' AND iv_mode <> 'ADD'.
    ev_rc = 8.
    ev_message = |Unknown IV_MODE '{ iv_mode }' - READ / CREATE / ADD|.
    RETURN.
  ENDIF.
  IF iv_mode <> 'READ' AND iv_menu(1) <> 'Z' AND iv_menu(1) <> 'Y'.
    ev_rc = 8.
    ev_message = |Only a Z/Y area menu is written: { iv_menu }|.
    RETURN.
  ENDIF.
  IF iv_mode = 'ADD' AND iv_text IS NOT INITIAL.
    ev_rc = 8.
    ev_message = |ADD does not rename { iv_menu }: leave IV_TEXT empty (a new title is SE43's)|.
    RETURN.
  ENDIF.

  CALL FUNCTION 'STREE_STRUCTURE_EXIST'
    EXPORTING
      structure_id       = iv_menu
      read_from_database = 'X'
    IMPORTING
      structure_header   = ls_head
      structure_tadir    = ls_tadir
    EXCEPTIONS
      error_message      = 98
      OTHERS             = 99.
  IF sy-subrc <> 0.
    ev_rc = 8.
    ev_message = |STREE_STRUCTURE_EXIST failed for { iv_menu }: { sy-msgid }{ sy-msgno }|.
    RETURN.
  ENDIF.
  IF ls_head-id IS NOT INITIAL AND ls_head-type <> 'BMENU'.
    ev_rc = 8.
    ev_message = |{ iv_menu } is a structure of type { ls_head-type }, not an area menu|.
    RETURN.
  ENDIF.
  IF iv_mode = 'CREATE' AND ls_head-id IS NOT INITIAL.
    ev_rc = 4.
    ev_message = |Area menu { iv_menu } exists - CREATE never overwrites one; use ADD|.
    RETURN.
  ENDIF.
  IF iv_mode <> 'CREATE' AND ls_head-id IS INITIAL.
    ev_rc = 8.
    ev_message = |Area menu { iv_menu } not found|.
    RETURN.
  ENDIF.
  lv_lang = COND #( WHEN ls_head-masterlang IS NOT INITIAL THEN ls_head-masterlang ELSE sy-langu ).

* The package: an existing menu's own (TADIR), else the one asked for. Local ($) or Z/Y only,
* and a transportable one needs a request that exists and is still modifiable.
  IF iv_mode <> 'READ'.
    lv_devc = COND #( WHEN ls_tadir-devclass IS NOT INITIAL THEN ls_tadir-devclass ELSE iv_devclass ).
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
        ev_message = |{ iv_menu } goes into package { lv_devc }, which needs IV_TRANSPORT (ask, never invent one)|.
        RETURN.
      ENDIF.
    ENDIF.
    IF iv_transport IS NOT INITIAL.
      SELECT SINGLE trstatus FROM e070 WHERE trkorr = @iv_transport INTO @DATA(lv_trst).
      IF sy-subrc <> 0 OR ( lv_trst <> 'D' AND lv_trst <> 'L' ).
        ev_rc = 8.
        ev_message = |Request { iv_transport } does not exist or is no longer modifiable|.
        RETURN.
      ENDIF.
    ENDIF.
*   locked from the read to the save: a parallel SE43 edit is not overwritten silently
    IF ls_head-id IS NOT INITIAL.
      CALL FUNCTION 'STREE_STRUCTURE_ENQUEUE'
        EXPORTING
          id      = iv_menu
        IMPORTING
          message = ls_msg
        EXCEPTIONS
          error_message = 98
          OTHERS        = 99.
      IF sy-subrc <> 0 OR ls_msg-msgty = 'E' OR ls_msg-msgty = 'A'.
        ev_rc = 8.
        ev_message = |{ iv_menu } is locked (open in SE43?): { ls_msg-msgid }{ ls_msg-msgno } { ls_msg-msgv1 }|.
        RETURN.
      ENDIF.
      lv_locked = abap_true.   " released below, or with this RFC session on an early RETURN
    ENDIF.
  ENDIF.

* Items: parse, then check every t-code at once.
  IF iv_mode <> 'READ'.
    IF iv_items IS INITIAL AND iv_mode = 'ADD'.
      ev_rc = 8.
      ev_message = 'ADD needs IV_ITEMS'.
      RETURN.
    ENDIF.
    SPLIT iv_items AT '|' INTO TABLE lt_raw.
    LOOP AT lt_raw INTO lv_raw.
      lv_raw = condense( lv_raw ).
      CHECK lv_raw IS NOT INITIAL.
      CLEAR ls_item.
      SPLIT lv_raw AT ':' INTO lv_path lv_code.
      IF lv_path IS NOT INITIAL.
        SPLIT lv_path AT '>' INTO TABLE lt_seg.
        LOOP AT lt_seg INTO lv_seg.
          lv_seg = condense( lv_seg ).
          CHECK lv_seg IS NOT INITIAL.
          APPEND CONV hier_text( lv_seg ) TO ls_item-folders.
        ENDLOOP.
      ENDIF.
      ls_item-tcode = to_upper( condense( lv_code ) ).
      IF ls_item-folders IS INITIAL AND ls_item-tcode IS INITIAL.
        ev_rc = 8.
        ev_message = |Item "{ lv_raw }" names no folder and no t-code|.
        RETURN.
      ENDIF.
      APPEND ls_item TO lt_items.
    ENDLOOP.
    LOOP AT lt_items INTO ls_item WHERE tcode IS NOT INITIAL.
      APPEND ls_item-tcode TO lt_codes.
    ENDLOOP.
    IF lt_codes IS NOT INITIAL.
      SELECT tcode FROM tstc FOR ALL ENTRIES IN @lt_codes WHERE tcode = @lt_codes-table_line
        INTO CORRESPONDING FIELDS OF TABLE @lt_tstc.
*     the menu's language first, English where that has no text
      SELECT sprsl, tcode, ttext FROM tstct FOR ALL ENTRIES IN @lt_codes
        WHERE ( sprsl = @lv_lang OR sprsl = 'E' ) AND tcode = @lt_codes-table_line
        INTO CORRESPONDING FIELDS OF TABLE @lt_tstct.
      SORT lt_tstct BY tcode sprsl.
      LOOP AT lt_tstct INTO DATA(ls_tt) WHERE sprsl <> lv_lang.
        IF line_exists( lt_tstct[ tcode = ls_tt-tcode sprsl = lv_lang ] ).
          DELETE lt_tstct.
        ENDIF.
      ENDLOOP.
    ENDIF.
    LOOP AT lt_items INTO ls_item WHERE tcode IS NOT INITIAL.
      IF NOT line_exists( lt_tstc[ tcode = ls_item-tcode ] ).
        ev_rc = 8.
        ev_message = |Transaction { ls_item-tcode } does not exist (TSTC) - create it first|.
        RETURN.
      ENDIF.
    ENDLOOP.
  ENDIF.

  IF ls_head-id IS NOT INITIAL.
    CALL FUNCTION 'STREE_HIERARCHY_READ'
      EXPORTING
        structure_id       = iv_menu
        read_also_texts    = 'X'
        all_languages      = 'X'
      IMPORTING
        message            = ls_msg
      TABLES
        list_of_nodes      = lt_nodes
        list_of_references = lt_refs
        list_of_texts      = lt_texts
      EXCEPTIONS
        error_message      = 98
        OTHERS             = 99.
    IF sy-subrc <> 0 OR ls_msg-msgty = 'E' OR ls_msg-msgty = 'A'.
      ev_rc = 8.
      ev_message = |STREE_HIERARCHY_READ { ls_msg-msgid }{ ls_msg-msgno } { ls_msg-msgv1 } { ls_msg-msgv2 }|.
      RETURN.
    ENDIF.
    lv_root = VALUE #( lt_nodes[ node_level = '01' ]-node_id OPTIONAL ).
    IF lv_root IS INITIAL.
      ev_rc = 8.
      ev_message = |{ iv_menu } has no root node (level 01) - check it in SE43|.
      RETURN.
    ENDIF.
*   ADD keeps the title in every language the menu has
    SELECT id, spras, text FROM ttreet WHERE id = @iv_menu INTO CORRESPONDING FIELDS OF TABLE @lt_titles.
  ELSE.
    lv_root = |{ iv_menu }_T|.
    APPEND VALUE hier_iface( node_id = lv_root tree_id = iv_menu node_level = '01' node_type = 'NULL' ) TO lt_nodes.
    APPEND VALUE hier_ref( node_id = lv_root ref_type = 'BMFR' ref_object = 'HLB0009009' ) TO lt_refs.
    APPEND VALUE hier_texts( spras = lv_lang node_id = lv_root
                             text = COND #( WHEN iv_text IS NOT INITIAL THEN iv_text ELSE iv_menu ) ) TO lt_texts.
  ENDIF.

* Place every item: walk its folders from the root, reuse a child folder with the same text,
* create what is missing, then the t-code as the folder's last child unless it is there.
  LOOP AT lt_items INTO ls_item.
    lv_parent = lv_root.
    lv_level = '01'.
    LOOP AT ls_item-folders INTO DATA(lv_folder).
      lv_level = lv_level + 1.
      CLEAR: lv_found, lv_last.
      LOOP AT lt_nodes INTO DATA(ls_child) WHERE parent_id = lv_parent.
        IF ls_child-node_type <> 'TCOD'
           AND to_upper( VALUE hier_text( lt_texts[ node_id = ls_child-node_id spras = lv_lang ]-text OPTIONAL ) )
               = to_upper( lv_folder ).
          lv_found = ls_child-node_id.
        ENDIF.
      ENDLOOP.
*     the last child is the one no other child points to as its left brother
      LOOP AT lt_nodes INTO ls_child WHERE parent_id = lv_parent.
        IF NOT line_exists( lt_nodes[ parent_id = lv_parent brother_id = ls_child-node_id ] ).
          lv_last = ls_child-node_id.
        ENDIF.
      ENDLOOP.
      IF lv_found IS INITIAL.
        TRY.
            lv_new = cl_system_uuid=>create_uuid_c32_static( ).
          CATCH cx_uuid_error.
            ev_rc = 8.
            ev_message = 'No GUID for a new node'.
            RETURN.
        ENDTRY.
        APPEND VALUE hier_iface( node_id = lv_new tree_id = iv_menu node_level = lv_level node_type = 'NULL'
                                 parent_id = lv_parent brother_id = lv_last ) TO lt_nodes.
        APPEND VALUE hier_ref( node_id = lv_new ref_type = 'BMFR' ref_object = 'HLA0009999' ) TO lt_refs.
        APPEND VALUE hier_texts( spras = lv_lang node_id = lv_new text = lv_folder ) TO lt_texts.
        lv_found = lv_new.
        lv_added = lv_added + 1.
      ENDIF.
      lv_parent = lv_found.
    ENDLOOP.
    CHECK ls_item-tcode IS NOT INITIAL.
    lv_level = lv_level + 1.
    CLEAR lv_last.
    DATA(lv_dup) = abap_false.
    LOOP AT lt_nodes INTO ls_child WHERE parent_id = lv_parent.
      IF line_exists( lt_refs[ node_id = ls_child-node_id ref_type = 'TCOD' ref_object = ls_item-tcode ] ).
        lv_dup = abap_true.
      ENDIF.
      IF NOT line_exists( lt_nodes[ parent_id = lv_parent brother_id = ls_child-node_id ] ).
        lv_last = ls_child-node_id.
      ENDIF.
    ENDLOOP.
    IF lv_dup = abap_true.
      lv_skip = lv_skip + 1.
      CONTINUE.
    ENDIF.
    TRY.
        lv_new = cl_system_uuid=>create_uuid_c32_static( ).
      CATCH cx_uuid_error.
        ev_rc = 8.
        ev_message = 'No GUID for a new node'.
        RETURN.
    ENDTRY.
    APPEND VALUE hier_iface( node_id = lv_new tree_id = iv_menu node_level = lv_level node_type = 'TCOD'
                             parent_id = lv_parent brother_id = lv_last ) TO lt_nodes.
    APPEND VALUE hier_ref( node_id = lv_new ref_type = 'BMFR' ref_object = 'HLA0009999' ) TO lt_refs.
    APPEND VALUE hier_ref( node_id = lv_new ref_type = 'TCOD' ref_object = ls_item-tcode ) TO lt_refs.
    APPEND VALUE hier_texts( spras = lv_lang node_id = lv_new
                             text = COND #( WHEN line_exists( lt_tstct[ tcode = ls_item-tcode ] )
                                            THEN lt_tstct[ tcode = ls_item-tcode ]-ttext
                                            ELSE ls_item-tcode ) ) TO lt_texts.
    lv_added = lv_added + 1.
  ENDLOOP.

* STREE_HIERARCHY_SAVE places a node by its row: the list must be depth first in sibling
* order, each node's children right after it (measured: a t-code appended at the end of the
* list was saved under the folder before it, whatever its PARENT_ID). So the list is put in
* that order from PARENT_ID / BROTHER_ID first, and printed from the same order.
  DATA lt_stack TYPE STANDARD TABLE OF hier_guid WITH EMPTY KEY.
  DATA lt_kids TYPE STANDARD TABLE OF hier_guid WITH EMPTY KEY.
  DATA lt_sorted LIKE lt_nodes.
  DATA lv_cur TYPE hier_guid.
  APPEND lv_root TO lt_stack.
  WHILE lt_stack IS NOT INITIAL.
    lv_cur = lt_stack[ lines( lt_stack ) ].
    DELETE lt_stack INDEX lines( lt_stack ).
    APPEND VALUE #( lt_nodes[ node_id = lv_cur ] OPTIONAL ) TO lt_sorted.
    CLEAR lt_kids.
    DATA(lv_kid) = VALUE hier_guid( lt_nodes[ parent_id = lv_cur brother_id = '' ]-node_id OPTIONAL ).
    WHILE lv_kid IS NOT INITIAL.
*     a BROTHER_ID chain that loops (a damaged menu) would never end: no walk is longer
*     than the list itself
      lv_guard = lv_guard + 1.
      IF lv_guard > lines( lt_nodes ).
        ev_rc = 8.
        ev_message = |{ iv_menu }: the node chain loops - nothing saved, check it in SE43|.
        RETURN.
      ENDIF.
      APPEND lv_kid TO lt_kids.
      lv_kid = VALUE #( lt_nodes[ parent_id = lv_cur brother_id = lv_kid ]-node_id OPTIONAL ).
    ENDWHILE.
*   pushed last-first, so the first child comes off the stack first
    LOOP AT lt_kids INTO lv_kid STEP -1.
      APPEND lv_kid TO lt_stack.
    ENDLOOP.
  ENDWHILE.
  IF lines( lt_sorted ) <> lines( lt_nodes ).
    ev_rc = 8.
    ev_message = |{ iv_menu }: { lines( lt_nodes ) - lines( lt_sorted ) } node(s) not reachable from the root - | &&
                 |nothing saved, check it in SE43|.
    RETURN.
  ENDIF.
  lt_nodes = lt_sorted.

  IF iv_mode <> 'READ'.
    IF lv_added = 0 AND iv_mode = 'ADD'.
      ev_message = |Nothing new for { iv_menu }: { lv_skip } t-code(s) already in their folders|.
    ELSE.
      IF NOT line_exists( lt_titles[ spras = lv_lang ] ).
        APPEND VALUE ttreet( spras = lv_lang id = iv_menu
                             text = COND #( WHEN iv_text IS NOT INITIAL THEN iv_text
                                            ELSE VALUE #( lt_texts[ node_id = lv_root spras = lv_lang ]-text OPTIONAL ) ) )
          TO lt_titles.
      ENDIF.
      CALL FUNCTION 'STREE_HIERARCHY_SAVE'
        EXPORTING
          structure_id             = iv_menu
          structure_type           = 'BMENU'
          structure_description    = lt_titles[ spras = lv_lang ]-text
          structure_masterlanguage = lv_lang
          structure_responsible    = sy-uname
          structure_buffermode     = '1'
          transport_order          = iv_transport
          development_class        = lv_devc
        IMPORTING
          message                  = ls_msg
        TABLES
          list_of_nodes            = lt_nodes
          list_of_references       = lt_refs
          list_of_texts            = lt_texts
          structure_descriptions   = lt_titles
        EXCEPTIONS
          no_nodes_given           = 1
          error_message            = 98
          OTHERS                   = 99.
      IF sy-subrc <> 0 OR ls_msg-msgty = 'E' OR ls_msg-msgty = 'A'.
        ev_rc = 8.
        ev_message = |STREE_HIERARCHY_SAVE subrc={ sy-subrc } { ls_msg-msgid }{ ls_msg-msgno } | &&
                     |{ ls_msg-msgv1 } { ls_msg-msgv2 } { ls_msg-msgtxt }|.
        ROLLBACK WORK.
        RETURN.
      ENDIF.
      IF iv_transport IS NOT INITIAL.
*       SHI6/SHI7/TABU entries of the menu (SAP note 455542), recorded as abapGit does.
        CALL FUNCTION 'STREE_INSERT_ALL_IN_TRANSPORT'
          EXPORTING
            structure_id               = iv_menu
            iv_return_objects_and_keys = 'X'
          IMPORTING
            message                    = ls_msg
          TABLES
            et_objects                 = lt_objs
            et_keys                    = lt_keys
          EXCEPTIONS
            error_message              = 98
            OTHERS                     = 99.
        DATA(lv_tr_ok) = xsdbool( sy-subrc = 0 AND ls_msg-msgty <> 'E' AND ls_msg-msgty <> 'A'
                                  AND lt_objs IS NOT INITIAL ).
        IF lv_tr_ok = abap_true.
          lt_ko200 = CORRESPONDING #( lt_objs ).
          CALL FUNCTION 'TR_RECORD_OBJ_CHANGE_TO_REQ'
            EXPORTING
              iv_request = iv_transport
              it_objects = lt_ko200
              it_keys    = lt_keys
            EXCEPTIONS
              cancel     = 1
              error_message = 98
              OTHERS        = 99.
          lv_tr_ok = xsdbool( sy-subrc = 0 ).
        ENDIF.
        IF lv_tr_ok = abap_false.
*         Not committed: roll the save back, then say what the database really holds.
          ROLLBACK WORK.
          CLEAR ls_head.
          CALL FUNCTION 'STREE_STRUCTURE_EXIST'
            EXPORTING
              structure_id       = iv_menu
              read_from_database = 'X'
            IMPORTING
              structure_header   = ls_head
            EXCEPTIONS
              error_message      = 98
              OTHERS             = 99.
          IF iv_mode = 'CREATE' AND ls_head-id IS INITIAL.
            ev_rc = 8.
            ev_message = |The menu's entries did not go into { iv_transport } ({ sy-msgid }{ sy-msgno } | &&
                         |{ ls_msg-msgid }{ ls_msg-msgno }) - nothing saved|.
          ELSE.
            ev_rc = 4.
            ev_message = |{ iv_menu } is saved but its entries are NOT in { iv_transport } | &&
                         |({ sy-msgid }{ sy-msgno } { ls_msg-msgid }{ ls_msg-msgno }): add R3TR SHI3 { iv_menu } | &&
                         |to the request in SE09/SE03 before release|.
          ENDIF.
          RETURN.
        ENDIF.
      ENDIF.
      COMMIT WORK AND WAIT.
      IF ev_message IS INITIAL.
        ev_message = |{ iv_menu }: { lv_added } node(s) added| &&
                     COND string( WHEN lv_skip > 0 THEN |, { lv_skip } t-code(s) already there| ELSE `` ) &&
                     COND string( WHEN iv_mode = 'CREATE' THEN ` - created` ELSE `` ).
      ENDIF.
    ENDIF.
  ENDIF.

  IF lv_locked = abap_true.
    CALL FUNCTION 'STREE_STRUCTURE_DEQUEUE'
      EXPORTING
        id     = iv_menu
      EXCEPTIONS
        error_message = 98
        OTHERS        = 99.
  ENDIF.

  LOOP AT lt_nodes INTO DATA(ls_n).
    lv_line = |{ ls_n-node_level }\|{ COND string( WHEN ls_n-node_type = 'TCOD' THEN `T` ELSE `F` ) }\|| &&
              |{ VALUE hier_text( lt_texts[ node_id = ls_n-node_id spras = lv_lang ]-text OPTIONAL ) }\|| &&
              |{ VALUE hier_robje( lt_refs[ node_id = ls_n-node_id ref_type = 'TCOD' ]-ref_object OPTIONAL ) }|.
    ev_tree = ev_tree && lv_line && cl_abap_char_utilities=>newline.
  ENDLOOP.
  IF iv_mode = 'READ'.
    ev_message = |{ iv_menu }: { lines( lt_nodes ) } node(s), master language { lv_lang }|.
  ENDIF.

ENDFUNCTION.
