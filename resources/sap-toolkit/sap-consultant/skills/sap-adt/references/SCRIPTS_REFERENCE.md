# The old CLI scripts are gone

Until v1.3.0 every SAP operation had its own script (`push_object.py`,
`download_object.py`, `list_transports.py`, `run_sql_query.py`, `create_*.py`, ...).
They were retired when the engine became one long-lived server, kept for a while under
`scripts/_archived_cli/`, and **removed from the kit on 2026-11-19**. There is no CLI
fallback: a fresh process per call loses the session and produces false
`NO_LOCK_SUPPORT` / 403 results that read like a system lockdown. The scripts are in
the repository's git history for anyone working on the engine.

**If an old document names one of them, use the tool with the same stem:**

| old script | tool |
|---|---|
| `download_object.py` | `adt_get_source` |
| `push_object.py` | `adt_push` (or `adt_edit_source` / `adt_edit_method` for a change) |
| `create_object.py`, `create_<type>.py` | `adt_create`, or the type's own tool (`adt_create_domain`, `adt_create_cds_view`, ...) |
| `activate_object.py` | `adt_activate` |
| `syntax_check.py`, `run_atc_check.py` | `adt_syntax_check`, `adt_atc_check` |
| `delete_object.py` | `adt_delete_object` |
| `list_transports.py`, `create_transport.py`, `delete_transport.py` | `adt_list_transports`, `adt_create_transport`, `adt_delete_transport` |
| `run_sql_query.py`, `run_data_preview.py` | `adt_sql` |
| `search_objects.py`, `where_used.py`, `list_package_contents.py` | `adt_search`, `adt_where_used`, `adt_list_package` |
| `check_package.py` | `adt_search` on the package name; create with `adt_create_package` |
| `list_inactive_objects.py`, `list_revisions.py` | `adt_inactive_objects`, `adt_revisions` |
| `clear_lock.py`, `check_scatter.py` | `adt_clear_lock`, `adt_check_scatter` |
| `get_system_info.py` | `adt_logon`, `adt_doctor` |

Where MCP is not available (aXet.code), the same tools are called through
`adt_call.py` -- the one fixed command, described in the block the installer adds to
SKILL.md.

**Scripts that still exist and are run directly** (not tools): `run_check_logon.py`,
`sap_doctor.py`, `login_saml_sso.py`, `setup_credentials.py`, `sapgui_landscape.py`.
`create_package.py` is the library behind `adt_create_package`; call the tool.

Driving `SAPClient` from Python is for work ON the engine only:
[SAPCLIENT_API.md](SAPCLIENT_API.md).
