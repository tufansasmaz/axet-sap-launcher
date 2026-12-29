#!/usr/bin/env python3
"""Reading a table for the Excel skills without losing what the source says.

    from xl_data import read_csv, read_excel, as_numbers, load_json, number_formats
    df, kept = read_excel(path, sheet_name=0, engine="openpyxl")

pandas turns a column whose every value looks like a number into numbers, text cells included, and
the text NA into a blank. On an SAP extract that made customer 0000012345 the number 12345 and the
country NA (Namibia) empty, without a word (2026-12-22). Only two things are put back, per column:

- a column where the source holds a number-like text with a leading zero (0000012345), or with more
  digits than Excel can hold (16 or more), stays text. It is named in `kept` and on stderr;
- the text NA stays NA in a text column. In a column of numbers it is a missing value, as before.

Every other column is exactly what pandas makes of it. Never dtype=str for the whole table: sums,
sorting, filters and number formats need the numbers. A step that needs numbers from a kept column
(a sum, a filter with a bare number) asks as_numbers().

Used by office-excel-read, -transform and -report, whose scripts import it from the plugin's lib.
"""
from __future__ import annotations

import json
import re
import sys

LOSES_AS_NUMBER = re.compile(r"\s*[+-]?(?:0\d[\d.]*|\d{16,})\s*")
RAW = {"keep_default_na": False, "na_values": []}


def _read(reader, source, kwargs: dict):
    """reader(source()) twice: once as pandas reads it, once as the source has it; (table, kept)."""
    df = reader(source(), **kwargs)
    raw = reader(source(), dtype=object, **RAW, **{k: v for k, v in kwargs.items() if k != "parse_dates"})
    return _restore(df, raw)


def _restore(df, raw):
    import pandas as pd
    from pandas.api.types import is_datetime64_any_dtype, is_numeric_dtype
    kept, columns = [], {}
    for col in df.columns:
        now, src = df[col], raw[col]
        texts = src[src.map(lambda v: isinstance(v, str))]
        numbers = is_numeric_dtype(now) and now.notna().any()
        if numbers and texts.map(lambda v: bool(LOSES_AS_NUMBER.fullmatch(v))).any():
            kept.append(col)
        elif numbers or is_datetime64_any_dtype(now) or not (texts == "NA").any():
            continue
        blank = now.isna() & (src != "NA")
        columns[col] = pd.Series([None if b else v for v, b in zip(src, blank)], index=df.index)
    if kept:
        print(f"NOTE: kept as text (leading zeros, or more digits than Excel can hold): "
              f"{', '.join(map(str, kept))}", file=sys.stderr)
    out = df.copy()
    for col, values in columns.items():
        out[col] = values
    return out, kept


def read_csv(source, **kwargs):
    """(table, columns kept as text). source: a path, or a function that opens the text anew."""
    import pandas as pd
    return _read(pd.read_csv, source if callable(source) else lambda: source, kwargs)


def read_excel(source, **kwargs):
    """(table, columns kept as text). source: a path or a pandas.ExcelFile."""
    import pandas as pd
    return _read(pd.read_excel, lambda: source, kwargs)


def read_csv_polars(path, **kwargs):
    """The same for `--engine polars`, which reads 0000012345 as a number too (it keeps NA)."""
    import polars as pl
    df = pl.read_csv(path, **kwargs)
    raw = pl.read_csv(path, infer_schema_length=0, **kwargs)
    kept = [c for c in df.columns if df[c].dtype.is_numeric()
            and raw[c].str.contains(f"^(?:{LOSES_AS_NUMBER.pattern})$").any()]
    return df.with_columns([raw[c] for c in kept])


def as_numbers(df, columns):
    """df with these columns as numbers (what pandas would have read), for a step that calculates."""
    import pandas as pd
    out = df.copy()
    for col in columns:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


def asked_as_numbers(df, kept, names):
    """df with the kept columns among `names` as numbers: the caller asked for a number format, a chart
    or a numeric rule on them, and those do nothing on text."""
    names = set(names)
    return as_numbers(df, [c for c in kept if c in names or str(c).replace("_", " ") in names])


def load_json(data: bytes):
    """JSON from bytes: UTF-8 (with or without BOM), else a Turkish Windows' own cp1254."""
    return json.loads(decode(data))


def decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1254")


def number_formats(spec: str, names) -> dict[str, str]:
    """`Tutar=#,##0.00,Oran=0.00%` -> {column: format}. A format has commas of its own, so an entry
    starts only at a comma that a column name and `=` follow."""
    known = "".join(re.escape(str(n)) + "|" for n in sorted(names, key=lambda n: -len(str(n))))
    name = rf"\s*({known}[^,=<>;\[\]\"]+?)\s*="
    return {m.group(1): m.group(2).strip()
            for m in re.finditer(rf"(?:^|,){name}(.*?)(?=,{name}|$)", spec)}
