#!/usr/bin/env python3
"""SOAP-RFC answered over the bridge's RFC route.

/sap/bc/soap/rfc is an ICF service. A system reached only through SAProuter has no HTTP port to
post it to, so every skill that calls a function module that way (the screen and form generators,
proxies, number ranges, translations, the HR function modules ...) got a 404 from the bridge. A
SOAP-RFC request IS one function-module call and the bridge already has an RFC route: this module
reads the envelope, makes the call over RFC and writes the answer the way SAP's own SOAP handler
writes it. The shapes were captured from a system that has both routes and are held by
scripts/test_router_bridge.py.

Kept the same as SAP's handler:
  - the request must carry the user's Basic credentials, as the ICF service asks for them. Here
    it is what keeps a web page open in a browser on this PC from posting a call to the port;
  - a logon SAP refuses is not a fault of the call: LogonRefused goes up to the bridge, which stops.
    It is told by the RFC library's own error group, never by words in a function module's message;
  - one request = one logon = one ABAP session, closed after the call: a function group's globals,
    its locks and an update task nobody committed do not outlive it;
  - the logon language is the request's sap-language;
  - a TABLES parameter comes back only when the request carried it (an empty element is enough);
  - a parameter the function module does not have is ignored;
  - a classic exception is HTTP 500 with <faultstring>NAME</faultstring> and <FM>.Exception;
    anything else that stops the call (no such module, a dump, a message) is HTTP 500 with
    <rfc:Error><type/><message/>.

Not the same: the text of a dump, of "not remote-enabled" and of a classic exception's <Text> is
the RFC library's wording, not the ICF handler's (the exception's name and message id are SAP's). Callers read <message> / <faultstring> as text, and "not found" is spelled as SAP does.

Two RFC libraries, one shape. A session object has describe(fm) -> [Param], invoke(fm, values) ->
{name: value} and close(); JcoSession and PyrfcSession are the two, and anything else with those
three methods (a test's stand-in) works the same.
"""
from __future__ import annotations

import base64
import binascii
import datetime
import hmac
import re
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, NamedTuple
from urllib.parse import parse_qs, urlsplit

SOAP_PATH = "/sap/bc/soap/rfc"
RFC_NS = "urn:sap-com:document:sap:rfc:functions"
ERR_NS = "urn:sap-com:document:sap:soap:functions"
_ENV = ('xmlns:SOAP-ENC="http://schemas.xmlsoap.org/soap/encoding/" '
        'xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/"')
_HEAD = '<?xml version="1.0" encoding="UTF-8"?><SOAP-ENV:Envelope %s><SOAP-ENV:Body>' % _ENV
_TAIL = "</SOAP-ENV:Body></SOAP-ENV:Envelope>"
_FM_RE = re.compile(r"^[A-Z0-9_/]{1,30}$")
_LANG_RE = re.compile(r"^[A-Z0-9]{1,2}$")
# The function modules the kit's scripts call over /sap/bc/soap/rfc, and nothing else: the
# kit's own generators (ZND_FM_*), the installer of those generators, the SE37 test-data
# directory and SAP's proxy API. Any other name is answered 403 before a logon is opened --
# the ICF service would run any remote-enabled FM the user may call, the bridge does not.
_KIT_PREFIX = "ZND_FM_"
_KIT_STANDARD = frozenset({"RPY_FUNCTIONMODULE_INSERT", "RS_TESTDATA_DIRECTORY_GET",
                           "SPRX_BCKG_CREATE_OR_CHANGE_RFC"})


def kit_fm(fm: str) -> bool:
    """True for a function module the bridge carries (see _KIT_PREFIX / _KIT_STANDARD)."""
    return fm.startswith(_KIT_PREFIX) or fm in _KIT_STANDARD
_BYTE_KINDS = ("BYTE", "XSTRING")
_RECORD_KINDS = ("STRUCT", "TABLE")
_ESCAPES = {"&": "&#38;", "<": "&#60;", ">": "&#62;", "'": "&#39;", '"': "&#34;"}
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_ENCODING = re.compile(rb"^<\?xml[^>]*?encoding=[\"\']([A-Za-z0-9._-]+)")
MAX_BODY = 32 * 1024 * 1024


class Field(NamedTuple):
    """One parameter or component. kind: CHAR NUM DATE TIME INT FLOAT BCD STRING BYTE XSTRING
    STRUCT TABLE. A TABLE whose rows are not structured has one field with an empty name."""
    name: str
    kind: str
    fields: tuple = ()


class Param(NamedTuple):
    direction: str      # import | export | changing | tables
    field: Field


class Fault(Exception):
    """What SAP answers with HTTP 500. With `name` it is a classic exception of the module."""

    def __init__(self, message: str, *, name: str = "", msg_id: str = "", msg_no: str = "",
                 kind: str = "RABAX_STATE") -> None:
        super().__init__(message)
        self.message, self.name, self.msg_id, self.msg_no, self.kind = message, name, msg_id, msg_no, kind


class LogonRefused(RuntimeError):
    """SAP refused the logon of this call. Never answered as a fault: the bridge stops on it."""


def not_found(fm: str) -> Fault:
    return Fault('Function module "%s" not found.' % fm)


# --- values -------------------------------------------------------------------------------

def decode(kind: str, text: str | None) -> Any:
    """Request text -> what both RFC libraries take: bytes for raw fields, digits for a date or time."""
    text = text or ""
    if kind in _BYTE_KINDS:
        try:
            return base64.b64decode("".join(text.split()), validate=True)   # wrapped lines are legal
        except ValueError:
            raise Fault("A raw field of the request is not base64.", kind="CX_SOAP_PARSE") from None
    if kind in ("DATE", "TIME"):
        return re.sub(r"\D", "", text)
    return text


def encode(kind: str, raw: Any) -> str:
    """An answer's value as SAP's SOAP handler writes it."""
    if raw is None:
        raw = b"" if kind in _BYTE_KINDS else ""
    if kind in _BYTE_KINDS:
        return base64.b64encode(bytes.fromhex(raw) if isinstance(raw, str) else bytes(raw)).decode("ascii")
    if kind == "FLOAT":
        return "%.16E" % float(raw or 0)
    if kind == "DATE":
        if isinstance(raw, datetime.date):
            return raw.isoformat()
        digits = re.sub(r"\D", "", str(raw)).ljust(8, "0")[:8]
        return "%s-%s-%s" % (digits[:4], digits[4:6], digits[6:])
    if kind == "TIME":
        if isinstance(raw, datetime.time):
            return raw.strftime("%H:%M:%S")
        digits = re.sub(r"\D", "", str(raw)).ljust(6, "0")[:6]
        return "%s:%s:%s" % (digits[:2], digits[2:4], digits[4:])
    return str(raw).rstrip(" ") if kind in ("CHAR", "NUM") else str(raw)


def _escape(text: str) -> str:
    return "".join(_ESCAPES.get(ch, ch) for ch in _NOT_XML.sub("", text))


def _tag(name: str) -> str:
    """/NS/FIELD is not an XML name; SAP writes it _-NS_-FIELD."""
    return name.replace("/", "_-")


def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].replace("_-", "/")


def _plain_rows(field: Field) -> bool:
    return not field.fields or (len(field.fields) == 1 and not field.fields[0].name)


# --- the request --------------------------------------------------------------------------

def parse_request(body: bytes) -> tuple[str, ET.Element]:
    """(function module, its element). A DTD is refused: nothing here needs one, and an entity
    that expands is the one way a small request becomes a large one."""
    declared = _ENCODING.match(body.lstrip(b"\xef\xbb\xbf\t\r\n "))
    if b"\x00" in body or (declared and declared.group(1).lower() not in (b"utf-8", b"utf8", b"us-ascii", b"ascii")):
        # the DTD check below reads bytes: it holds only for an encoding in which '<' is one byte 0x3C
        raise Fault("The request must be UTF-8.", kind="CX_SOAP_PARSE")
    if len(body) > MAX_BODY or b"<!DOCTYPE" in body or b"<!ENTITY" in body:
        raise Fault("The request is too large or carries a DTD.", kind="CX_SOAP_PARSE")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise Fault("The request is not XML: %s" % exc, kind="CX_SOAP_PARSE") from None
    call = next((el for el in root.iter() if el.tag.startswith("{%s}" % RFC_NS)), None)
    if call is None:
        raise Fault("The request names no function module (%s)." % RFC_NS, kind="CX_SOAP_PARSE")
    fm = _name(call.tag).upper()
    if not _FM_RE.match(fm):
        raise Fault("Not a function module name: %s" % fm[:60], kind="CX_SOAP_PARSE")
    return fm, call


def values_from(params: list[Param], request: ET.Element) -> tuple[dict, set]:
    """What the request sets, and which TABLES parameters it carried."""
    known = {p.field.name: p for p in params if p.direction != "export"}
    values: dict = {}
    carried: set = set()
    for child in request:
        param = known.get(_name(child.tag))
        if param is None:
            continue
        value = _value(param.field, child)
        if param.direction == "tables":
            carried.add(param.field.name)
        if value not in ("", b"", {}):
            values[param.field.name] = value
    return values, carried


def _value(field: Field, el: ET.Element) -> Any:
    if field.kind == "TABLE":
        rows = [item for item in el if _name(item.tag) == "item"]
        if _plain_rows(field):
            kind = field.fields[0].kind if field.fields else "STRING"
            return [decode(kind, item.text) for item in rows]
        return [_record(field.fields, item) for item in rows]
    if field.kind == "STRUCT":
        return _record(field.fields, el)
    return decode(field.kind, el.text)


def _record(fields: tuple, el: ET.Element) -> dict:
    known = {f.name: f for f in fields}
    out = {}
    for child in el:
        field = known.get(_name(child.tag))
        if field is not None:
            value = _value(field, child)
            if value not in ("", b"", {}):
                out[field.name] = value
    return out


# --- the answer ---------------------------------------------------------------------------

def render_response(fm: str, params: list[Param], result: dict, carried: set) -> bytes:
    parts = [_xml(p.field, result.get(p.field.name))
             for p in sorted(params, key=lambda p: p.field.name)
             if p.direction != "import" and (p.direction != "tables" or p.field.name in carried)]
    tag = _tag(fm)
    return ('%s<urn:%s.Response xmlns:urn="%s">%s</urn:%s.Response>%s'
            % (_HEAD, tag, RFC_NS, "".join(parts), tag, _TAIL)).encode("utf-8")


def _xml(field: Field, raw: Any) -> str:
    tag = _tag(field.name)
    if field.kind == "TABLE":
        plain = _plain_rows(field)
        kind = field.fields[0].kind if field.fields else "STRING"
        inner = "".join("<item>%s</item>" % (_escape(encode(kind, row)) if plain else _fields_xml(field.fields, row))
                        for row in raw or [])
    elif field.kind == "STRUCT":
        inner = _fields_xml(field.fields, raw)
    else:
        inner = _escape(encode(field.kind, raw))
    return "<%s>%s</%s>" % (tag, inner, tag)


def _fields_xml(fields: tuple, raw: Any) -> str:
    return "".join(_xml(f, (raw or {}).get(f.name)) for f in fields)


def render_fault(fm: str, fault: Fault) -> bytes:
    if fault.name:
        tag = _tag(fm)
        detail = ('<rfc:%s.Exception xmlns:rfc="%s"><Name>%s</Name><Text>%s</Text><Message><ID>%s</ID>'
                  '<Number>%s</Number></Message></rfc:%s.Exception>'
                  % (tag, RFC_NS, _escape(fault.name), _escape(fault.message), _escape(fault.msg_id),
                     _escape(fault.msg_no), tag))
        string = _escape(fault.name)
    else:
        detail = ('<rfc:Error xmlns:rfc="%s"><type>%s</type><message>%s</message></rfc:Error>'
                  % (ERR_NS, _escape(fault.kind), _escape(fault.message)))
        string = "Internal Server Error"
    return ("%s<SOAP-ENV:Fault><faultcode>SOAP-ENV:Client</faultcode><faultstring>%s</faultstring>"
            "<detail>%s</detail></SOAP-ENV:Fault>%s" % (_HEAD, string, detail, _TAIL)).encode("utf-8")


def basic_ok(header: str | None, user: str, password: str) -> bool:
    """Is `header` Basic auth for the user the bridge is logged on as? SAP user names have no case."""
    scheme, _, value = (header or "").partition(" ")
    if scheme.lower() != "basic" or not password:
        return False
    try:
        got_user, sep, got_password = base64.b64decode(value.strip(), validate=True).partition(b":")
    except binascii.Error:
        return False
    same_user = hmac.compare_digest(got_user.upper(), user.upper().encode("utf-8"))
    # `requests` sends Basic credentials as Latin-1, a browser or curl as UTF-8
    same_password = any(hmac.compare_digest(got_password, password.encode(codec, "replace"))
                        for codec in ("utf-8", "latin-1"))
    return bool(sep) and same_user and same_password


UNAUTHORIZED = (401, "Unauthorized", [("WWW-Authenticate", 'Basic realm="SAP router bridge"'),
                                      ("Content-Type", "text/plain; charset=utf-8")],
                b"SOAP-RFC through the router bridge needs the Basic credentials of the user the bridge "
                b"is logged on as (.conn_adt).")


def handle(method: str, target: str, body: bytes, open_session: Callable[[str], Any], *, client: str,
           language: str, note: Callable[[str], None] = lambda text: None) -> tuple[int, str, list, bytes]:
    """One SOAP-RFC request -> (status, reason, headers, body). `open_session(language)` gives the
    session of one call. Anything that is not a Fault (no route, LogonRefused) is the caller's."""
    headers = [("Content-Type", "text/xml; charset=utf-8")]
    if method != "POST":
        return 405, "Method Not Allowed", [("Allow", "POST")], b""
    fm = ""
    try:
        query = parse_qs(urlsplit(target).query)
        asked = (query.get("sap-client") or [client])[0]
        lang = (query.get("sap-language") or [language])[0].upper()
        fm, request = parse_request(body)
        note(fm)
        if asked != client:
            raise Fault("The router bridge is logged on to client %s, not %s." % (client, asked[:3]))
        if not _LANG_RE.match(lang):
            raise Fault("Not a logon language: %s" % lang[:10])
        if not kit_fm(fm):
            return 403, "Forbidden", headers, render_fault(fm, Fault(
                "The router bridge carries only the kit's function modules, not %s." % fm))
        session = open_session(lang)
        try:
            params = session.describe(fm)
            values, carried = values_from(params, request)
            result = session.invoke(fm, values)
        finally:
            session.close()
        return 200, "OK", headers, render_response(fm, params, result, carried)
    except Fault as fault:
        return 500, "Internal Server Error", headers, render_fault(fm, fault)


def _forget(drop: Callable[[], Any]) -> None:
    """Drop the RFC library's remembered signature of a function module before reading it.

    JCo and pyrfc keep a signature for the life of the process. Generators are installed and
    updated THROUGH this bridge (RPY_FUNCTIONMODULE_INSERT creates one bare, the ADT push gives
    it its interface; bootstrap_fm.py --force changes it), so a remembered signature can be
    older than the module, and SAP then answers "Type conflict in a function module call".
    One metadata read per request; nothing cached yet, or a library without the call, is fine."""
    try:
        drop()
    except Exception:  # noqa: BLE001
        pass


# --- SAP JCo (through JPype) --------------------------------------------------------------

_JCO_KINDS = {"TYPE_CHAR": "CHAR", "TYPE_NUM": "NUM", "TYPE_DATE": "DATE", "TYPE_TIME": "TIME",
              "TYPE_BCD": "BCD", "TYPE_DECF16": "BCD", "TYPE_DECF34": "BCD", "TYPE_FLOAT": "FLOAT",
              "TYPE_INT": "INT", "TYPE_INT1": "INT", "TYPE_INT2": "INT", "TYPE_INT8": "INT",
              "TYPE_BYTE": "BYTE", "TYPE_XSTRING": "XSTRING", "TYPE_STRING": "STRING",
              "TYPE_STRUCTURE": "STRUCT", "TYPE_TABLE": "TABLE"}
_JCO_LOGON_FAILURE = 103     # JCoException.JCO_ERROR_LOGON_FAILURE: wrong password, locked user
_LISTS = (("import", "getImportParameterList"), ("export", "getExportParameterList"),
          ("changing", "getChangingParameterList"), ("tables", "getTableParameterList"))


def _java_text(exc: BaseException, getter: str) -> str:
    try:
        return str(getattr(exc, getter)() or "")
    except Exception:  # noqa: BLE001 -- not every exception class has every getter
        return ""


class JcoSession:
    """One call on a JCo destination that keeps no connection (pool capacity 0)."""

    def __init__(self, destination: Any, meta_class: Any, to_java_bytes: Callable[[bytes], Any]) -> None:
        self.dest = destination
        self.kinds = {int(getattr(meta_class, name)): kind for name, kind in _JCO_KINDS.items()
                      if hasattr(meta_class, name)}
        self.to_java_bytes = to_java_bytes
        self.function = None
        self.params: list[Param] = []

    def describe(self, fm: str) -> list[Param]:
        try:
            repository = self.dest.getRepository()
            _forget(lambda: repository.removeFunctionTemplateFromCache(fm))
            self.function = repository.getFunction(fm)
        except Exception as exc:  # noqa: BLE001
            raise self._fault(fm, exc, calling=False) from None
        if self.function is None:
            raise not_found(fm)
        self.params = [Param(direction, field) for direction, getter in _LISTS
                       for field in self._fields(self._list(getter))]
        return self.params

    def invoke(self, fm: str, values: dict) -> dict:
        lists = {direction: self._list(getter) for direction, getter in _LISTS}
        for p in self.params:
            if p.field.name in values:
                try:
                    self._set(lists[p.direction], p.field, values[p.field.name])
                except Exception:  # noqa: BLE001 -- the library's text quotes the value: not repeated
                    raise Fault("Parameter %s does not take the value sent for it." % p.field.name,
                                kind="CX_SOAP_PARSE") from None
        try:
            self.function.execute(self.dest)
        except Exception as exc:  # noqa: BLE001
            raise self._fault(fm, exc) from None
        try:
            return {p.field.name: self._get(lists[p.direction], p.field)
                    for p in self.params if p.direction != "import"}
        except Exception as exc:  # noqa: BLE001
            raise Fault("The answer of %s could not be read: %s" % (fm, type(exc).__name__)) from None

    def close(self) -> None:
        self.function = None

    def _list(self, getter: str) -> Any:
        return getattr(self.function, getter)()

    def _fields(self, record: Any) -> tuple:
        meta = record.getMetaData() if hasattr(record, "getMetaData") else record
        if meta is None:
            return ()
        out = []
        for i in range(meta.getFieldCount()):
            kind = self.kinds.get(int(meta.getType(i)), "CHAR")
            sub = self._fields(meta.getRecordMetaData(i)) if kind in _RECORD_KINDS else ()
            out.append(Field(str(meta.getName(i) or ""), kind, sub))
        return tuple(out)

    def _scalar(self, value: Any) -> Any:
        return self.to_java_bytes(value) if isinstance(value, (bytes, bytearray)) else str(value)

    def _set(self, record: Any, field: Field, value: Any) -> None:
        if field.kind == "TABLE":
            table = record.getTable(field.name)
            for row in value:
                table.appendRow()
                if isinstance(row, dict):
                    self._set_fields(table, field.fields, row)
                else:
                    table.setValue(0, self._scalar(row))
        elif field.kind == "STRUCT":
            self._set_fields(record.getStructure(field.name), field.fields, value)
        else:
            record.setValue(field.name, self._scalar(value))

    def _set_fields(self, record: Any, fields: tuple, row: dict) -> None:
        for f in fields:
            if f.name in row:
                self._set(record, f, row[f.name])

    def _get(self, record: Any, field: Field) -> Any:
        if field.kind == "TABLE":
            table = record.getTable(field.name)
            plain = _plain_rows(field)
            rows = []
            for i in range(table.getNumRows()):
                table.setRow(i)
                rows.append(self._leaf(table, 0, field.fields[0].kind if field.fields else "STRING")
                            if plain else {f.name: self._get(table, f) for f in field.fields})
            return rows
        if field.kind == "STRUCT":
            struct = record.getStructure(field.name)
            return {f.name: self._get(struct, f) for f in field.fields}
        return self._leaf(record, field.name, field.kind)

    @staticmethod
    def _leaf(record: Any, key: Any, kind: str) -> Any:
        if kind in _BYTE_KINDS:
            raw = record.getByteArray(key)
            return b"" if raw is None else bytes(int(b) & 0xFF for b in raw)
        if kind == "FLOAT":
            return float(record.getDouble(key))
        value = record.getString(key)
        return "" if value is None else str(value)

    @staticmethod
    def _fault(fm: str, exc: BaseException, calling: bool = True) -> Fault:
        """A classic exception only when the module itself raised it: the same Java class comes
        back from reading the interface (a module that is not remote-enabled, a type RFC cannot carry)."""
        text = _java_text(exc, "getMessageText") or _java_text(exc, "getMessage") or str(exc)
        key = _java_text(exc, "getKey")
        if _java_text(exc, "getGroup") == str(_JCO_LOGON_FAILURE):
            raise LogonRefused(text) from None
        if calling and "AbapException" in type(exc).__name__:
            return Fault(text, name=key, msg_id=_java_text(exc, "getMessageClass"),
                         msg_no=_java_text(exc, "getMessageNumber"))
        if "FU_NOT_FOUND" in key + text:
            return not_found(fm)
        if not calling:
            return Fault("Function module %s cannot be called over RFC: %s" % (fm, (text.strip() or key)),
                         kind=key or "RABAX_STATE")
        return Fault(text, kind=key or "RABAX_STATE")


# --- pyrfc --------------------------------------------------------------------------------

_PYRFC_KINDS = {"RFCTYPE_CHAR": "CHAR", "RFCTYPE_NUM": "NUM", "RFCTYPE_DATE": "DATE",
                "RFCTYPE_TIME": "TIME", "RFCTYPE_BCD": "BCD", "RFCTYPE_DECF16": "BCD",
                "RFCTYPE_DECF34": "BCD", "RFCTYPE_FLOAT": "FLOAT", "RFCTYPE_INT": "INT",
                "RFCTYPE_INT1": "INT", "RFCTYPE_INT2": "INT", "RFCTYPE_INT8": "INT",
                "RFCTYPE_BYTE": "BYTE", "RFCTYPE_XSTRING": "XSTRING", "RFCTYPE_STRING": "STRING",
                "RFCTYPE_STRUCTURE": "STRUCT", "RFCTYPE_TABLE": "TABLE"}
_PYRFC_DIRECTIONS = {"RFC_IMPORT": "import", "RFC_EXPORT": "export", "RFC_CHANGING": "changing",
                     "RFC_TABLES": "tables"}


class PyrfcSession:
    """One call on a pyrfc Connection opened for it and closed after it."""

    def __init__(self, connection: Any) -> None:
        self.conn = connection
        self.params: list[Param] = []

    def describe(self, fm: str) -> list[Param]:
        _forget(lambda: self.conn.func_desc_remove(
            self.conn.get_connection_attributes().get("sysId", ""), fm))
        try:
            description = self.conn.get_function_description(fm)
        except Exception as exc:  # noqa: BLE001
            raise self._fault(fm, exc) from None
        self.params = [Param(_PYRFC_DIRECTIONS.get(p["direction"], "import"),
                             self._field(p["name"], p["parameter_type"], p.get("type_description")))
                       for p in description.parameters]
        return self.params

    def invoke(self, fm: str, values: dict) -> dict:
        by_name = {p.field.name: p.field for p in self.params}
        try:
            return self.conn.call(fm, **{name: self._typed(by_name[name], value)
                                         for name, value in values.items()})
        except Exception as exc:  # noqa: BLE001
            raise self._fault(fm, exc) from None

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:  # noqa: BLE001 -- the call has its answer; a close that fails changes nothing
            pass

    @classmethod
    def _field(cls, name: str, rfctype: str, description: Any) -> Field:
        kind = _PYRFC_KINDS.get(rfctype, "CHAR")
        sub = ()
        if kind in _RECORD_KINDS and description is not None:
            sub = tuple(cls._field(f["name"], f["field_type"], f.get("type_description"))
                        for f in description.fields)
        return Field(name, kind, sub)

    @classmethod
    def _typed(cls, field: Field, value: Any) -> Any:
        """pyrfc takes numbers as numbers; everything else as decode() left it."""
        if field.kind == "TABLE":
            if _plain_rows(field):
                return list(value)
            return [{f.name: cls._typed(f, row[f.name]) for f in field.fields if f.name in row} for row in value]
        if field.kind == "STRUCT":
            return {f.name: cls._typed(f, value[f.name]) for f in field.fields if f.name in value}
        try:
            if field.kind == "INT":
                return int(value)
            if field.kind == "FLOAT":
                return float(value)
            if field.kind == "BCD":
                return Decimal(value)
        except (ValueError, InvalidOperation):
            raise Fault("%s is not a number: %s" % (field.name, str(value)[:40]), kind="CX_SOAP_PARSE") from None
        return value

    @staticmethod
    def _fault(fm: str, exc: BaseException) -> Fault:
        text = str(getattr(exc, "message", "") or exc)
        key = str(getattr(exc, "key", "") or "")
        if type(exc).__name__ == "LogonError":
            raise LogonRefused(text) from None
        if type(exc).__name__ == "ABAPApplicationError":
            return Fault(text, name=key, msg_id=str(getattr(exc, "msg_class", "") or ""),
                         msg_no=str(getattr(exc, "msg_number", "") or ""))
        if "FU_NOT_FOUND" in key + text or ("not found" in text.lower() and fm in text):
            return not_found(fm)
        return Fault(text, kind=key or "RABAX_STATE")
