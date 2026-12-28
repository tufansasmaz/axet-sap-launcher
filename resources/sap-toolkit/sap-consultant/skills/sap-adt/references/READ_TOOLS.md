# Reading for analysis

Shared by `sap-adt` and `sap-adt-readonly` (byte-identical copies; the read-only
surface test holds them equal). A read never needs a transport: do not ask for one.

**Read-only tool palette** (all safe under the pin):

| Need | Tool |
|---|---|
| What is in this package? | `adt_list_package` |
| Find an object by name | `adt_search` |
| Find code by content (literal/keyword) | `adt_code_search` (degrades to "use adt_search" where the textSearch ICF service is off) |
| Read source (class/program/CDS/table def) | `adt_get_source` — pass `grep="<regex>"` (matching lines + context) or `method="<name>"` (one method/FORM body) to cut tokens on big objects; `include=` for a class's local types (see below) |
| Where is this object/field used? | `adt_where_used` (`positions=True`: line and code of each use) |
| Which program does this include belong to? | `adt_include_main_programs` |
| Where is this variable / type / method defined (F3)? | `adt_find_definition(name, symbol, line=)` |
| Look at the data | `adt_sql` (read-only SELECT, row-capped) |
| Who changed it, when? What changed since the last release? | `adt_revisions`; `adt_revision_diff` (old version vs active, or two versions) |
| What does this transport change, object by object? | `adt_transport_diff(transport)` (layout-only changes ignored; open request = active vs last stored version) |
| Recent runtime errors, then one dump's ST22 chapters | `adt_dumps` (`group=True`: one row per error + program, with `new`), then `adt_dumps(dump=<link from the list>)` |
| What failed without a dump: IDocs (WE02), RFC queues (SM58, SMQ1/2), updates (SM13), application log (SLG1), OData (/IWFND/ERROR_LOG) | `adt_runtime_errors(kind="idoc"\|"queue"\|"update"\|"applog"\|"odata", name=, user=, days=)`, then `key=<entry's key>` for one in detail |
| Background jobs (SM37): failed, running, scheduled; each step's program | `adt_jobs(job_name=, user=, status=, days=)` |
| What did that job / report print (SP01)? | `adt_spool_list(job=, owner=, days=)`, then `adt_spool_read(number)` -- list spools decoded to lines; another client's spool is refused, not "empty" |
| What's inactive? (yours; `all_users=true`: everybody's) | `adt_inactive_objects` |
| Which BAdI / exit fits ("where do we put this check?") | `adt_find_enhancement(target=, words=)`, ranked; recipe 5 in [ANALYSIS_RECIPES.md](ANALYSIS_RECIPES.md) |
| One BAdI you can name: interface, methods, who implements it (classic and new-style) | `adt_badi_discovery` |
| Quality signal on existing code | `adt_atc_check`, `adt_syntax_check` (read-only check run; checks the pending version, else the active one) |
| Run existing unit tests (executes ABAP, writes nothing) | `adt_unit_test` |
| Connection health | `adt_logon`, `adt_doctor`, `ping` |

**Analysis recipes.** Read
[ANALYSIS_RECIPES.md](ANALYSIS_RECIPES.md) before one of these five
jobs: finding the extension point for a new check or default ("hangi BAdI", "nereye yazarız"), profiling a table ("tabloyu profille"), an as-is process analysis for an FS, an
impact analysis ("bunu değiştirirsek ne etkilenir"), an inventory of existing Z
developments. Every statement in the result is traceable to an object you actually read.

**Read-only conduct:**

- The data you SELECT is business (possibly personal) data. Quote the minimum the
  analysis needs, prefer counts/aggregates over row dumps, and never paste large
  result sets into documents or chat.
- A refused mutation is the design working (sap-adt's "Project brief first") — report it
  as such and route the change to a technical consultant / the abapGit path.
- Read operations never need a transport; do not ask for one.
