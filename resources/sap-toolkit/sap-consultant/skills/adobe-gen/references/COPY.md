# Copying a form or interface whole (another system, or a new name)

`WRITE --template` copies a form on one system only, and `SET_PARAMS` carries two parameters,
so neither moves an interface with more parameters, global data or initialization code.
`scripts/fp_copy.py` moves the object as SAP serialises it (FM `ZND_FM_FP_XFER`, its own group
`ZND_FG_FP_XFER`, installed into `$TMP` with the command it prints when missing):

```
python scripts/fp_copy.py copy --source-cwd <source project> --cwd <target project> --kind interface \
    --from-name ZPP_013_IF --name ZPH_PP013_IF --rename ZPP_013_S_HEAD=ZPH_PP013_S_HEAD [--package P --transport R] --yes
python scripts/fp_copy.py copy ... --kind form --from-name ZPP_013_AF --name ZPH_PP013_AF --rename ZPP_013_IF=ZPH_PP013_IF --yes
```

Interface first, then the form (a form names its interface). Without `--yes` it prints the
plan and the customer names still in the XML: each must exist on the target or be renamed.
It never overwrites an existing name, and only `[VERIFIED]` (exported again from the target,
equal to what was sent) means done. `export` / `import --file` split the two halves.

