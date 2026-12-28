# The replication tables (measured on NS4, 27.11.2026)

S/4HANA HCM receives Employee Central data through its built-in replication (package
`PAOC_PAD_SE_SFEC`, classes `CL_HRSFEC_*`). The ECC add-on SFIHCM is a different product and was
not on NS4. `_S` tables are SAP's, `_C` the customer's; where both exist the customer's row wins.

| group | table | owner | NS4 rows | what it holds |
|---|---|---|---|---|
| setup | T77SFEC_COUNTRY | customer | 0 | countries replicated; empty means every country (`CL_HRSFEC_EE_MDR_BNDL_PROC=>_IS_COUNTRY_EXCLUDED_BY_FILTER`) |
| setup | T77SFEC_PUSH_REP, _PTP_CONF | customer | 0, 0 | push job and user; query configuration |
| setup | HRSFEC_CNTRY | SAP | 74 | country -> main class per content type (TR: `CL_HRSFEC_EE_MDR_MAIN_TR`) |
| setup | HRSFEC_D_REPCLAS | SAP | 34 | country -> compensation, cost distribution, date classes (TR uses XX) |
| setup | T77SFEC_HIR/ADR/BANKMAP _S / _C | SAP / customer | 2 / 54 / 50, all _C 0 | hire, address, bank class per country |
| infotypes | T77SFEC_S_SUP_IT, _C_SUP_IT | SAP / customer | 32 / 2 | supported infotypes, and the customer's additions (0016, 0065) |
| infotypes | T77SFEC_IT_FILT | customer | 1 | infotypes / subtypes the replication leaves alone (`CL_HRSFEC_INFTY_FILTER`) |
| infotypes | T77SFEC_S_INFTY | SAP | 8 | EC node -> infotype a customer field may be mapped to (check table of _EXTMAP) |
| codes | T77SFEC_CVPROPS, _CVPROPC | SAP / customer | 172 / 0 | per EC code list: mode (S, SI, C, CI, I), country dependency, alternative list |
| codes | T77SFEC_CVMAPS, _CVMAPC | SAP / customer | 2,516 / 0 | EC code -> HCM value |
| codes | T77SFEC_CVMAP2C, _REVCVMPC | customer | 0, 0 | two EC codes -> one value; HCM -> EC |
| keys | T77SFEC_KMAPCOMC | customer | 0 | EC company -> BUKRS (else the row `*`, else the EC ID itself up to 4 characters) |
| keys | T77SFEC_KMAPPEST | customer | 0 | EC location -> WERKS / BTRTL (no row: error HRSFEC_SERVICES 094) |
| keys | T77SFEC_KMAPCOSC | customer | 0 | EC cost centre -> BUKRS / KOSTL |
| fields | T77SFEC_EXTMAP | customer | 0 | EC field -> infotype field |
| pay | T77SFEC_WT_PROC, _WTP_ADPY, _PC_OCRSN, _CURR | customer | 0 each | wage type -> infotype; additional payments; off-cycle reason; storage currency |
| dates | T77SFEC_MAP_DATE, _MAP_DAT2 | customer | 0, 0 | EC date -> date type (IT0041) |
| runtime | HRSFEC_D_EEKEYMP, _REPSTAT, _REPSMSG, _EE_QUAR | runtime | 0 each | EC employee -> PERNR; status per person; messages; quarantine |

`check` verifies every customer row against what it names: wage types in T512W for the MOLGA,
infotypes in T582A, off-cycle reasons in T52OCR, currencies in TCURC, date types in T548Y, company
codes in T001, personnel areas in T500P and subareas in T001P, cost centres in CSKS, extension fields
in DD03L of `P<infotype>`, and the HCM value of a customer code mapping in its check table where
`EC_MAPPING.json` names one (MASSN T529A, MASSG T530, PERSG T501, PERSK T503K, ABKRS T549A, pay scale
T510A / T510G / T510, wage type T512W).

## Turkey (MOLGA 47)

`CL_HRSFEC_EE_MDR_MAIN_TR` adds IT0002-ANZKD and IT0770 (FATER, MUTER, MERNI, IDCNO, the subtype from
PERSON_IDENTIFICATION_DOC_TYPE, BEGDA the first hire); the address goes through
`CL_HRSFEC_ADDR_MAPPING_TR` with seven fields in HRSFEC_D_ADR_MAP, the bank through
`CL_HRSFEC_BANK_DET_MAP_TR`. SAP delivers one TR code row (TUR-05 -> 01); everything else for Turkey is
the project's.
