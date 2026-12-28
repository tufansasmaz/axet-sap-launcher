# Common ABAP Cloud Replacements

Quick reference for replacing forbidden SAP objects with ABAP Cloud alternatives.

> **Read with the project's profile** ([`PROFILES.md`](PROFILES.md)). "Forbidden" below
> means *not released for ABAP Cloud* — that is forbidden on `public` and `s4-strict`,
> a written reason on `s4-balanced`, and a listed item on `s4-legacy`. The examples are
> illustrations written before the checker took a target: the successor and the level the
> checker returns for the project's own release win over anything on this page, and a
> code sample here is not verified syntax.

## Material Master (MARA, MARC, MAKT)

### Forbidden Objects
- `MARA` - Material master (client)
- `MARC` - Material master (plant)
- `MAKT` - Material descriptions
- `MARM` - Material units of measure
- `MVKE` - Material sales data

### Clean Core Alternatives

```abap
" Use I_PRODUCT CDS interface instead
SELECT *
  FROM I_Product
  FIELDS Product, ProductType, CreationDate
  INTO TABLE @DATA(lt_products).

" With parameters
SELECT *
  FROM I_Product( p_sLanguage = @sy-langu )
  FIELDS Product, ProductType
  INTO TABLE @DATA(lt_products_local).
```

### Business Object
- **RAP BO:** `I_ProductSrv` (Product Service)
- **OData Service:** `API_PRODUCT_SRV` or `OP_API_PRODUCT_SRV`

## Accounting Documents (BSEG, BKPF)

### Forbidden Objects
- `BSEG` - Document segment (line items)
- `BKPF` - Document header

### Clean Core Alternatives

```abap
" Use I_OperationalAcctgDocItem API
SELECT *
  FROM I_OperationalAcctgDocItem
  FIELDS CompanyCode, AccountingDocument, Ledger
  INTO TABLE @DATA(lt_doc_items).
```

### Business Object
- **RAP BO:** `I_OperationalAcctgDocItemSrv`
- **OData Service:** `API_JOURNAL_ENTRY_ITEM_SRV`

## Customer Master (KNA1, KNVV, KNVP)

### Forbidden Objects
- `KNA1` - Customer master (general)
- `KNVV` - Customer master (sales)
- `KNVP` - Customer partner functions

### Clean Core Alternatives

```abap
" Use I_BusinessPartner interface
SELECT *
  FROM I_BusinessPartner
  FIELDS BusinessPartner, BusinessPartnerType
  INTO TABLE @DATA(lt_partners).
```

### Business Object
- **RAP BO:** `I_BusinessPartnerSrv`
- **OData Service:** `API_BUSINESS_PARTNER_SRV`

## Contact Persons (KNVK) — verified on S25, 2026-12-11

Unlike the examples above, this one was measured: the SELECT below was compiled and run
on S25 (S/4HANA 2023), and every view in it is C1 released there.

SAP names `I_ContactPerson` as KNVK's successor, and on first sight it lacks fields.
It does not lack NAMEV, NAME1 or LIFNR, and ADRND comes from the BP relationship:

| KNVK | Released source |
|---|---|
| PARNR | `I_ContactPerson-ContactPerson` |
| LIFNR / KUNNR | `I_ContactPerson-Supplier` / `-Customer` (fields, not associations) |
| PRSNR | `I_ContactPerson-PersonNumber` |
| NAMEV / NAME1 | `I_ContactPerson-FirstName` / `-LastName` (from ADRP, the master in S/4) |
| ABTNR / PAFKT | `I_ContactPerson-ContactPersonDepartment` / `-ContactPersonFunction` |
| ADRND | the contact's BP relationship address (`I_BpContactToAddress-AddressID`), but only when it is not the company's standard address (`I_BPCurrentDefaultAddress`) |

Why ADRND follows that rule: CVI writes KNVK-ADRND as a copy of the relationship's
standard address when it deviates from the organisation's standard address, and leaves
it empty when the two are the same (`CVI_FM_BP_VENDOR_CONTACT`, "standard relationaddress
is also standardaddress of the bp"). The copy has its own address number; its content
(country, region, city, street, postal code) is the relationship address's.

```abap
TYPES: BEGIN OF ty_contact,
         parnr TYPE parnr,
         lifnr TYPE lifnr,
         prsnr TYPE ad_persnum,
         adrnd TYPE ad_addrnum,
         namev TYPE namev_vp,
         name1 TYPE name1_gp,
       END OF ty_contact.
DATA lt_contact TYPE STANDARD TABLE OF ty_contact WITH EMPTY KEY.

SELECT cp~ContactPerson AS parnr, cp~Supplier AS lifnr, cp~PersonNumber AS prsnr,
       cp~FirstName AS namev, cp~LastName AS name1,
       rel~AddressID AS adrnd, dflt~AddressID AS company_address
  FROM I_ContactPerson AS cp
    LEFT OUTER JOIN I_BPSupplierContactLink AS lnk ON lnk~SupplierContact = cp~ContactPerson
    LEFT OUTER JOIN I_BPCustomerContactLink AS lnc ON lnc~CustomerContact = cp~ContactPerson
    LEFT OUTER JOIN I_BusinessPartner AS comp
      ON comp~BusinessPartnerUUID = coalesce( lnk~BusinessPartnerUUID, lnc~BusinessPartnerUUID )
    LEFT OUTER JOIN I_BusinessPartner AS pers
      ON pers~BusinessPartnerUUID = coalesce( lnk~PersonUUID, lnc~PersonUUID )
    LEFT OUTER JOIN I_BpContactToAddress AS rel
      ON  rel~BusinessPartnerCompany = comp~BusinessPartner
      AND rel~BusinessPartnerPerson  = pers~BusinessPartner
      AND rel~IsDefaultAddress       = 'X'
      AND rel~ValidityEndDate       >= @sy-datum
    LEFT OUTER JOIN I_BPCurrentDefaultAddress AS dflt ON dflt~BusinessPartner = comp~BusinessPartner
  WHERE cp~ContactPerson IN @lt_parnr
  INTO TABLE @DATA(lt_raw).
LOOP AT lt_raw INTO DATA(ls_raw).
  APPEND CORRESPONDING #( ls_raw ) TO lt_contact ASSIGNING FIELD-SYMBOL(<ls_contact>).
  IF ls_raw-adrnd = ls_raw-company_address.   " KNVK-ADRND was empty here
    CLEAR <ls_contact>-adrnd.
  ENDIF.
ENDLOOP.
```

Address data for `adrnd` then comes from `I_Address_2` (`AddressID = adrnd`,
`AddressPersonID` and `AddressRepresentationCode` initial).

**Measured on S25:**
- All 76 contacts gave the same names and the same country, region, city, street and
  postal code as the KNVK read: SQL comparison, and ABAP Unit at runtime.
- In the ATC variant `YNDBS_ATC_CLEAN_CORE_LEVELS` the KNVK read gave P2 "Reading from
  DDIC database tables or DDIC table views is not recommended (successor available)". The
  SELECT above gave no finding. A `TYPE ... OF knvk` was not flagged in that variant.
- One contact differed in the first name. KNVK had been edited directly; ADRP, which the
  view reads, is the master.

**Watch:**
- `adrnd` now holds the BP address number. The content is the same as KNVK-ADRND's, the
  number is not. Fine as a key into `I_Address_2`; not if the number itself is shown or
  stored.
- The views carry access control (DCL); KNVK has none. A user without BP or address
  authorization gets fewer rows. On S25, `I_Address_2` returned no rows for a developer
  user without `WITH PRIVILEGED ACCESS`.

## Document Info Records (DRAW) — verified on S25, 2026-12-12

DRAW is not in SAP's Cloudification Repository, so the checker answers "not verified"
and names no successor. `I_DocumentInfoRecord` (C1 released) carries most of it: it reads
DRAW through `P_DocumentInfoRecord` and `I_DocumentInfoRecordDetail`.

| DRAW | Released source |
|---|---|
| DOKAR / DOKNR / DOKVR / DOKTL | `I_DocumentInfoRecord-DocumentInfoRecordDocType` / `-DocNumber` / `-DocVersion` / `-DocPart` |
| BEGRU | `AuthorizationGroup` |
| DOKST | `InternalDocumentStatus` — not `ExternalDocumentStatus` |
| LOEDK | `DocInfoRecdIsMarkedForDeletion` |
| ADATUM | date part of `CreationDateTime`, converted to the system time zone |
| DTTRG | no CDS field; `BAPI_DOCUMENT_GETDETAIL2` → `DOCUMENTDATA-DATACARRIER1` |

**DOKST:** `ExternalDocumentStatus` comes through a [0..*] association to the status value
help. On a project system it matched DRAW-DOKST in 161 of 250 rows and can duplicate rows;
`InternalDocumentStatus` (`dokst as InternalDocumentStatus` in `I_DocumentInfoRecordDetail`)
matched 250/250.

**ADATUM:** `CreationDateTime` is `DRAW_LAST_CHANGE-created_at`, a UTC timestamp, not
DRAW-ADATUM. Its UTC date matched 248 of 250 rows; the two misses were created late in
the evening in a UTC+3 system. Converted to the system time zone it matched every row.
`tstmp_to_dats` is not allowed in a SELECT with FOR ALL ENTRIES, so convert in ABAP:

```abap
CONVERT TIME STAMP ls_doc-creationdatetime TIME ZONE lv_system_tz
        INTO DATE DATA(lv_adatum).
```

**DTTRG (data carrier name):** no released CDS view on S25 exposes it. The released path
is the classic API `BAPI_DOCUMENT_GETDETAIL2` (level B). It always copies DRAW into
`DOCUMENTDATA` through `MAP2E_DRAW_TO_BAPI_DOC_DRAW2`, which holds
`MOVE DOCUMENT_DRAW-DTTRG TO BAPI_DOCUMENT_DRAW-DATACARRIER1` (DTTRG1 → DATACARRIER2).
It is one call per document, so:
- If the code already calls this BAPI per document (for example to list the originals),
  take `documentdata-datacarrier1` from that call. No extra call, same value, no DRAW read.
- Otherwise check first what DTTRG is used for. With originals in KPro it is normally
  empty (S25: 10/10 rows, a project DEV: 250/250). Dropping it changes behaviour only if
  some system has it filled; that is the developer's decision, not the agent's.

**Watch:**
- `I_DocumentInfoRecordObjectLink` (document ↔ object link, the usual partner in these
  joins) is released in the public cloud list but not on S/4HANA 2023 private cloud: no
  ARS entry on S25, "not verified" in the checker. No general released alternative was
  found; `A_DocInfoRecdObjLink*` views exist per object type (product, BOM, change
  record). Under the s4-legacy profile this is a note, not a blocker.
- The views carry access control (DCL); DRAW has none. Use `WITH PRIVILEGED ACCESS` where
  the old code read without an authority check. In a join it goes before the alias:
  `INNER JOIN I_DocumentInfoRecord WITH PRIVILEGED ACCESS AS w ON ...`.

## Sales Documents (VBAK, VBAP, VBKD)

### Forbidden Objects
- `VBAK` - Sales header
- `VBAP` - Sales items
- `VBKD` - Sales business data

### Clean Core Alternatives

```abap
" Use BAPIs or RAP services
" No direct CDS view replacement - use APIs

" Example: Sales Order BAPI
CALL FUNCTION 'BAPI_SALESORDER_GETLIST'
  EXPORTING
    customer_number = lv_customer
  IMPORTING
    return          = ls_return
  TABLES
    sales_orders    = lt_orders
  EXCEPTIONS
    error_message   = 98
    OTHERS          = 99.
IF sy-subrc <> 0 OR ls_return-type CA 'EA'.
  " report sy-msgid/sy-msgno (or ls_return) -- never carry on with an empty list
ENDIF.
```

### Business Object
- **BAPI:** `BAPI_SALESORDER_*` function modules
- **OData Service:** `API_SALES_ORDER_SRV`

## ALV Controls

### Forbidden Objects
- `CL_GUI_ALV_GRID` - Classic ALV Grid
- `CL_GUI_ALV_TREE` - Classic ALV Tree
- `CL_GUI_CONTAINER` - GUI Container

### Clean Core Alternatives

```abap
" Use CL_SALV_TABLE for ALV display
TRY.
    cl_salv_table=>factory(
      IMPORTING
        r_salv_table = DATA(lo_alv)
      CHANGING
        t_table      = lt_data ).

    " Display
    lo_alv->display( ).
  CATCH cx_salv_msg INTO DATA(lx_msg).
    " Error handling
ENDTRY.
```

### SALV Classes

| Class | Purpose |
|-------|---------|
| `CL_SALV_TABLE` | ALV Table (basic) |
| `CL_SALV_TREE` | ALV Tree (hierarchical) |
| `CL_SALV_HIERSEQ_TABLE` | Hierarchical-sequential table |
| `CL_SALV_FUNCTIONS_LIST` - Add functions |
| `CL_SALV_LAYOUT` - Layout management |
| `CL_SALV_COLUMNS` - Column settings |
| `CL_SALV_SELECTIONS` - Selection modes |

## GUI Services (Not Available in Cloud)

### Forbidden Objects
- `CL_GUI_FRONTEND_SERVICES` - File operations
- `CL_GUI_RESOURCES` - GUI resources
- `CL_GUI_CFW` - Control framework
- `CL_GUI_HTML_VIEWER` - HTML viewer
- `CL_GUI_TEXTEDIT` - Text editor

### Cloud Alternatives

| Function | Cloud Alternative |
|----------|-------------------|
| File download | OData service / Fiori download |
| File upload | Fiori upload / Attachment service |
| Local files | Not supported - use cloud storage |
| GUI dialogs | Fiori UI / SAPUI5 |

## Program/Report Execution

### Forbidden
- `SUBMIT ... AND RETURN` - Report calls
- `CALL TRANSACTION` - Transaction calls
- `LEAVE TO TRANSACTION` - Transaction navigation

### Cloud Alternative
- RAP services
- OData services
- Fiori apps

## Direct Table Access

### Forbidden Pattern
```abap
" DON'T do this in ABAP Cloud
SELECT * FROM mara INTO TABLE @DATA(lt_mara).
```

### Correct Pattern
```abap
" DO this - use CDS view
SELECT * FROM I_Product INTO TABLE @DATA(lt_products).
```

## Quick Reference Table

| Forbidden Object | Type | Clean Core Replacement |
|------------------|------|------------------------|
| MARA | TABL | I_PRODUCT (CDS interface) |
| MARC | TABL | I_PRODUCT (CDS interface) |
| BSEG | TABL | I_OPERATIONALACCTGDOCITEM |
| KNA1 | TABL | I_BUSINESSPARTNER |
| KNVK | TABL | I_CONTACTPERSON (+ BP relationship address, see above) |
| DRAW | TABL | I_DOCUMENTINFORECORD; DTTRG via BAPI_DOCUMENT_GETDETAIL2 |
| VBAK | TABL | Sales BAPIs/APIs |
| T001 | TABL | I_CompanyCode |
| CL_GUI_ALV_GRID | CLAS | CL_SALV_TABLE |
| CL_GUI_ALV_TREE | CLAS | CL_SALV_TREE |
| CL_GUI_FRONTEND_SERVICES | CLAS | Not available |

## Migration Tips

1. **Identify forbidden objects** - Use Clean Core checker
2. **Find replacement** - Check SAP documentation
3. **Refactor code** - Replace with released APIs
4. **Test thoroughly** - Verify functionality
5. **Document changes** - Note migration decisions

## Documentation Links

- [SAP Released Objects](https://api.sap.com/api/ReleasedObjects)
- [ABAP Cloud Migration Guide](https://help.sap.com/doc/abap-cloud)
- [RAP Business Objects](https://help.sap.com/doc/abap-rap)
