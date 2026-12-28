# SAP ABAP Object Types Reference

## Supported Object Types

The `object_type` argument of `adt_get_source`, `adt_create`, `adt_push`, `adt_activate`
and `adt_syntax_check` takes any of these.

### Object Types

| Type | Aliases | Description | Can Create | Extension |
|------|---------|-------------|------------|-----------|
| **class** | clas | ABAP Class | ✅ Yes | .clas.abap |
| **interface** | intf | ABAP Interface | ✅ Yes | .intf.abap |
| **program** | prog, report | ABAP Program (Report) | ✅ Yes | .prog.abap |
| **include** | incl | ABAP Include | ✅ Yes | .prog.abap |
| **functiongroup** | fugr | Function Group | ✅ Yes | .fugr.abap |
| **function** | func | Function Module | ❌ No* | .func.abap |

*Function modules are created within function groups, not standalone.

**Enhancement implementations (ENHO)** are read-only: `adt_get_source(name="ZENH_X",
object_type="enhancement")` (also `enho`). A source plugin (implicit/explicit
enhancement, HOOK_IMPL) returns its code and `hooks` (where it is attached). A BAdI
implementation returns `classes`; the code is in those classes, read each with
`object_type="class"`. A class or function-group enhancement (CLASENH, FUGRENH) is read
from its code include's newest stored version (`code_include`, `version_date`). A Web
Dynpro enhancement (WDYENH) answers `not_readable_via_adt`. Never read the `<ENHNAME>===...E` include from
TRDIR: ADT answers 500. Measured on S25 2026-12-11.

## Usage

```
adt_get_source(name="Z_MY_REPORT", object_type="program")
adt_get_source(name="Z_MY_INCLUDE", object_type="include")
adt_create(name="ZCL_NEW", object_type="class", package=..., description=..., transport=...)
adt_push(name="Z_MY_REPORT", object_type="program", source_file=..., transport=...)
adt_syntax_check(name="Z_MY_REPORT", object_type="program")
adt_activate(name="Z_MY_FUNCGROUP", object_type="functiongroup")
```

The aliases (`prog`, `fugr`, ...) are accepted. A function module is read and written
under its group -- see "Function modules are the exception" in SKILL.md.

## Object Type Helper Module

The `object_types.py` module provides centralized object type management:

```python
from object_types import (
    get_object_url,
    get_source_url,
    get_adt_type,
    normalize_object_type,
    list_supported_types
)

# Get URL for any object type
url = get_object_url('Z_MY_REPORT', 'program')
# Returns: /sap/bc/adt/programs/programs/z_my_report

# Get source URL
source_url = get_source_url('ZCL_TEST', 'class')
# Returns: /sap/bc/adt/oo/classes/zcl_test/source/main

# Normalize type (handles aliases)
normalized = normalize_object_type('prog')
# Returns: 'program'

# List all supported types
types = list_supported_types()
# Returns: ['class', 'interface', 'program', 'include', 'functiongroup', 'function']
```

## File Naming Convention

When saving objects locally, use these naming patterns:

```
{OBJECT_NAME}{extension}

Examples:
  ZAI_CL_AI_CLIENT.clas.abap      # Class
  ZAI_IF_AI_PROVIDER.intf.abap    # Interface
  Z_MY_REPORT.prog.abap            # Program
  Z_MY_INCLUDE.prog.abap           # Include
  Z_MY_FUNCGROUP.fugr.abap         # Function Group
```

## SAP ADT URL Patterns

### Classes
- Object: `/sap/bc/adt/oo/classes/{name}`
- Source: `/sap/bc/adt/oo/classes/{name}/source/main`

### Interfaces
- Object: `/sap/bc/adt/oo/interfaces/{name}`
- Source: `/sap/bc/adt/oo/interfaces/{name}/source/main`

### Programs
- Object: `/sap/bc/adt/programs/programs/{name}`
- Source: `/sap/bc/adt/programs/programs/{name}/source/main`

### Includes
- Object: `/sap/bc/adt/programs/includes/{name}`
- Source: `/sap/bc/adt/programs/includes/{name}/source/main`

### Function Groups
- Object: `/sap/bc/adt/functions/groups/{name}`
- Source: `/sap/bc/adt/functions/groups/{name}/source/main`

### Function Modules

A function module has **no URI of its own** — it is addressed only under its group:

- Object: `/sap/bc/adt/functions/groups/{function_group}/fmodules/{name}`
- Source: `/sap/bc/adt/functions/groups/{function_group}/fmodules/{name}/source/main`

> Until 2026-08-19 this section documented `/sap/bc/adt/functions/modules/{name}` as
> fact. That path exists on no system; it returns 404, which reads as "the module is
> not there" and sends the reader looking for the object instead of the URL. The
> group-less form can no longer be built — `get_object_url()` raises and names the
> `function_group` argument.
>
> **Reading** an FM: `adt_get_source(name=…, object_type="function", function_group=…)`.
> **Writing** one: `adt_write_function_module` — `adt_push` cannot, and will say so.
> **Finding the group:** `adt_sql("SELECT pname FROM tfdir WHERE funcname = 'ZFM'")`,
> then drop the leading `SAPL` from `PNAME`.
>
> Do not reach for the group's generated include (`L<group>U01`, `L<group>U02`, …).
> Those are SAP's compile-time artefacts, and the engine's own Z/Y namespace guard
> rejects them before the request leaves the machine — the refusal looks like SAP's
> and is not.

## Adding New Object Types

To add support for additional object types, edit `object_types.py`:

```python
OBJECT_TYPES = {
    'newtype': {
        'adt_type': 'NEWT/NT',
        'url_path': 'path/to/objects',
        'xml_namespace': 'newtype',
        'description': 'New Object Type',
        'supports_create': True,
        'file_extension': '.newt.abap'
    }
}
```

---

## SQL dialect table and supported object types (from SKILL.md)

### Database operations & ABAP SQL (`adt_sql`)

Use SQL as a **last resort** — prefer the object-level tools. Results are business
(possibly personal) data: minimum quotes, no bulk dumps.

| Feature | Standard SQL | ABAP SQL |
|---------|-------------|----------|
| Sort | `ORDER BY col DESC` | `ORDER BY col DESCENDING` |
| Column qualifier | `table.column` | `table~column` (tilde!) |
| Row limit | `LIMIT N` | `max_rows` parameter (or `UP TO n ROWS`) |
| Boolean | `TRUE`/`FALSE` | `'X'`/`' '` |
| Statement end | `;` | none |

Examples: `adt_sql(query="SELECT DEVCLASS FROM TDEVC WHERE DEVCLASS LIKE 'ZMM%'")`,
`adt_sql(query="SELECT COUNT(*) FROM ZSD001_T_LOG", max_rows=1)`.
Full syntax: [references/ABAP_SQL_REFERENCE.md](ABAP_SQL_REFERENCE.md)

### Supported object types

| Category | Types |
|----------|-------|
| **Development** | class (CLAS), interface (INTF), program (PROG), include (INCL), functiongroup (FUGR), function (FUNC) |
| **DDIC** | Domain, Data Element, Structure, Table, CDS View (DDL), Metadata Extension (DDLX), Access Control (DCL) |
| **RAP** | Service Definition (SRVD), Service Binding (SRVB), Behavior Definition (BDEF), Annotation Definition (DDLA) |

> Endpoints: the tables above · RAP details:
> [references/RAP_CDS_OBJECTS.md](RAP_CDS_OBJECTS.md) · DDIC creation:
> [references/DDIC_OBJECTS.md](DDIC_OBJECTS.md)
