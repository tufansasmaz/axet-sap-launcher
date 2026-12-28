#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render an Adobe form through ADS with test values and judge the PDF -- one call, no classrun.

    py render_form.py --form ZPM001_AF_ORDER --param IS_HDR:ZPM001_S_HDR \
        --values "AUFNR=4711|KTEXT=Pompa bakimi" \
        [--param2 IT_OPS:ZPM001_TT_OP --values2 "VORNR=0010|LTXA1=Sok#VORNR=0020|LTXA1=Tak"] \
        --out order.pdf --xdp order.xdp --cwd <project>

Calls ZND_FM_FORM_PDF over SOAP-RFC (/sap/bc/soap/rfc). It fills the form's import
parameter(s) from the values given, runs the form with GETPDF (no printer, no spool) and
returns the PDF; the verdict is render_pdf_check's (empty / another document / plausible).
Until 2026-11 a render meant writing references/render_test.abap as a classrun and saving
its console output; this replaces that for the common case of one header structure and one
table. The classrun stays for anything this cannot fill (deep structures, a third parameter).

--values    "FIELD=value|FIELD=value" for the first parameter (a structure).
--values2   for the second: a TABLE type takes rows separated by '#'.
A field name the type does not have is reported, never filled silently.

Writes nothing to SAP. The FM is installed on first use into its own function group
(ZND_FG_FORM_TOOLS, $TMP), not into the generators' group: one broken module there stops
every generator (SAPL<group> syntax error), which happened on a customer system.
Only Z/Y forms are run. Exit: 0 plausible PDF | 1 empty or another document | 2 no PDF.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import os
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from generate_adobe import _build_envelope, _fault_message, _tag  # noqa: E402
from render_pdf_check import EMPTY_LIMIT, judge  # noqa: E402

FM_NAME = os.getenv('ABAP_FORM_PDF_FM', 'ZND_FM_FORM_PDF')
FG_NAME = 'ZND_FG_FORM_TOOLS'
SOURCE = HERE.parent / 'bootstrap' / 'ZND_FM_FORM_PDF.func.abap'


def split_param(raw: str | None, label: str) -> tuple[str, str]:
    """NAME:DDIC_TYPE -> (NAME, TYPE); empty -> ('', '')."""
    if not raw:
        return '', ''
    if ':' not in raw:
        raise ValueError(f"--{label} must be NAME:DDIC_TYPE, got '{raw}'")
    name, typ = raw.split(':', 1)
    return name.strip().upper(), typ.strip().upper()


def build_params(form: str, param: tuple[str, str], values: str,
                 param2: tuple[str, str], values2: str, country: str) -> list:
    return [('IV_FORM', form.upper()), ('IV_PARAM', param[0]), ('IV_TYPE', param[1]),
            ('IV_VALUES', values), ('IV_PARAM2', param2[0]), ('IV_TYPE2', param2[1]),
            ('IV_VALUES2', values2), ('IV_COUNTRY', country)]


def call(adt, params: list, language: str | None = None):
    lang = language or getattr(adt, 'language', None) or 'EN'
    url = f"{adt.url.rstrip('/')}/sap/bc/soap/rfc?sap-client={adt.client}&sap-language={lang}"

    def post(data: str):
        return adt.session.post(url, data=data.encode('utf-8'),
                                headers={'Content-Type': 'text/xml; charset=utf-8',
                                         'Accept': 'text/xml', 'SOAPAction': '""'},
                                timeout=getattr(adt, 'timeout_long', None) or 180)

    # asked first: calling a missing FM leaves a dump in ST22 before the install below
    probe = _fm_probe()
    if probe is not None and probe.missing(
            lambda env: (lambda r: (r.status_code, r.text or ''))(post(env)),
            f"{adt.url}|{adt.client}", FM_NAME):
        return probe.MissingResponse(FM_NAME)
    return post(_build_envelope(FM_NAME, params))


def _fm_probe():
    """sap-adt's fm_probe (is the function module there, asked without a short dump), or None."""
    try:
        import fm_probe
        return fm_probe
    except ImportError:
        pass
    here = HERE.parents[1] / "sap-adt" / "scripts"
    if here.is_dir() and str(here) not in sys.path:
        sys.path.append(str(here))
    try:
        import fm_probe
        return fm_probe
    except ImportError:
        return None


def install(adt) -> tuple[bool, str]:
    sys.path.insert(0, str(HERE.parents[1] / 'screen-gen' / 'scripts'))
    try:
        from bootstrap_fm import ensure_generator_fm
    except ImportError as exc:
        return False, f"bootstrap helper unavailable (screen-gen skill missing?): {exc}"
    return ensure_generator_fm(adt, FM_NAME, FG_NAME, SOURCE, 'Adobe form test render to PDF (RFC)')


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Render an Adobe form to PDF over RFC and judge it.")
    ap.add_argument('--form', required=True)
    ap.add_argument('--param', required=True, help='first import parameter, NAME:DDIC_TYPE')
    ap.add_argument('--values', default='', help='"FIELD=value|FIELD=value"')
    ap.add_argument('--param2', help='second import parameter, NAME:DDIC_TYPE (structure or table)')
    ap.add_argument('--values2', default='', help="table rows separated by '#'")
    ap.add_argument('--country', default='TR', help='DOCPARAMS country (default TR)')
    ap.add_argument('--out', default='render.pdf')
    ap.add_argument('--xdp', help='the uploaded layout: also check the PDF is that layout')
    ap.add_argument('--min-bytes', type=int, default=EMPTY_LIMIT)
    ap.add_argument('--language', default=None)
    ap.add_argument('--cwd', help='Working directory containing .conn_adt')
    args = ap.parse_args(argv)

    if not args.form.upper().startswith(('Z', 'Y')):
        print(f"[FAIL] Only Z/Y forms are rendered here: {args.form}")
        return 2
    try:
        p1 = split_param(args.param, 'param')
        p2 = split_param(args.param2, 'param2')
    except ValueError as exc:
        print(f"[FAIL] {exc}")
        return 2

    sys.path.insert(0, str(HERE.parents[1] / 'sap-adt' / 'scripts'))
    from sap_adt_lib import set_explicit_working_dir
    from sap_client import SAPClient
    if args.cwd:
        set_explicit_working_dir(args.cwd)
    try:
        adt = SAPClient().adt_client
    except Exception as exc:
        print(f"[FAIL] Could not establish SAP connection: {type(exc).__name__}: {exc}")
        return 2

    params = build_params(args.form, p1, args.values, p2, args.values2, args.country)
    resp = call(adt, params, args.language)
    fault = _fault_message(resp.text or '')
    if fault and any(k in fault.lower() for k in ('not found', 'not exist', 'unknown function')):
        ok, msg = install(adt)
        print(f"[{'INSTALLED' if ok else 'FAIL'}] {msg}")
        if not ok:
            return 2
        print("[INFO] A function module was written to this SAP system ($TMP, local). "
              "Remove it with SE37 if unwanted.")
        resp = call(adt, params, args.language)
        fault = _fault_message(resp.text or '')
    if resp.status_code >= 400 or fault:
        print(f"[FAIL] SOAP-RFC (HTTP {resp.status_code}): {fault or (resp.text or '')[:400]}")
        return 2

    text = resp.text or ''
    print(f"[INFO] EV_RC={_tag(text, 'EV_RC')} EV_MESSAGE={_tag(text, 'EV_MESSAGE')}")
    b64 = (_tag(text, 'EV_PDF_B64') or '').replace('\n', '').replace('\r', '')
    if not b64:
        print("NOT CHECKED: no PDF came back. Read EV_MESSAGE: an inactive form, a parameter "
              "name the interface does not have, or a type that does not exist.")
        return 2
    try:
        pdf = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        print(f"NOT CHECKED: the base64 does not decode ({exc}).")
        return 2
    return judge(pdf, args.out, args.min_bytes, args.xdp)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
