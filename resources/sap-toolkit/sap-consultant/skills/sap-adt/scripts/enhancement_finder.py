"""Which BAdI or exit is called where, and which one fits the question.

"Where do I put a check when MIGO saves?" used to be answered from memory: the engine could
describe a classic BAdI whose name you already had, and nothing else. SAP's own cross-reference
answers it: WBCROSSGT says which BAdI types a program's includes use, CROSS which customer-exit
function modules they call. So a candidate CALLED in the transaction's program ranks above one
that only sits in the same package, and that one above a text match elsewhere.

Table reads only, handed in as `rows(sql, n)` (rows as dicts, raises when SAP refuses), so the
ranking runs without SAP in the tests. Tables and joins were read on NS4 on 2026-12-22.
"""
from __future__ import annotations

import re
from collections.abc import Callable

CALLED, PACKAGE, WORD, NAMED = 60, 25, 12, 5
_CAP = 400


def _q(value: object) -> str:
    return str(value or "").strip().upper().replace("'", "''")


def _any(field: str, values: list[str]) -> str:
    return "( " + "\nOR ".join(f"{field} = '{v}'" for v in values) + " )"


def _chunks(items: list, size: int = 30):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def terms(words: str) -> list[str]:
    """Comma-separated search terms; a term may be a phrase."""
    return [t for t in (re.sub(r"\s+", " ", w).strip() for w in (words or "").split(",")) if len(t) > 1]


def _text_like(field: str, term: str) -> str:
    """The data preview compares case-sensitively, so ask for the spellings SAP uses."""
    low = term.lower()
    forms = dict.fromkeys((low, low.capitalize(), low.title(), term))
    return "( " + "\nOR ".join(f"{field} LIKE '%{f.replace(chr(39), chr(39) * 2)}%'" for f in forms) + " )"


def resolve(rows: Callable, target: str) -> dict:
    """A transaction, program, function group, class or package -> its main program and package."""
    t = _q(target)
    out = {"target": t, "kind": "", "program": "", "package": ""}
    tx = rows(f"SELECT tcode, pgmna\nFROM tstc\nWHERE tcode = '{t}'", 1)
    if tx:
        out.update(kind="transaction", program=tx[0]["PGMNA"])
        if not out["program"]:
            par = rows(f"SELECT param\nFROM tstcp\nWHERE tcode = '{t}'", 1)
            m = re.match(r"/[N*]\s*([^\s;]+)", par[0]["PARAM"]) if par else None
            if m:         # a variant or parameter transaction: it runs another one
                inner = resolve(rows, m[1])
                return {**inner, "target": t, "runs": inner["target"]}
    name = out["program"] or t
    group = re.sub(r"^((?:/\w+/)?)SAPL", r"\1", name) if re.match(r"(?:/\w+/)?SAPL", name) else name
    repo = rows("SELECT object, obj_name, devclass\nFROM tadir\nWHERE pgmid = 'R3TR'\n"
                f"AND {_any('obj_name', list(dict.fromkeys([name, group])))}\n"
                "AND object IN ( 'PROG', 'FUGR', 'CLAS', 'DEVC' )", 10)
    by = {r["OBJECT"]: r for r in repo}
    if not out["kind"]:
        out["kind"] = {"PROG": "program", "FUGR": "function group", "CLAS": "class", "DEVC": "package"}.get(
            next((k for k in ("PROG", "FUGR", "CLAS", "DEVC") if k in by), ""), "")
    hit = next((by[k] for k in ("PROG", "FUGR", "CLAS", "DEVC") if k in by), None)
    if hit:
        out["package"] = hit["OBJ_NAME"] if hit["OBJECT"] == "DEVC" else hit["DEVCLASS"]
        if hit["OBJECT"] == "FUGR":
            g = hit["OBJ_NAME"]
            ns = re.match(r"(/\w+/)(.*)", g)
            out["program"] = f"{ns[1]}SAPL{ns[2]}" if ns else f"SAPL{g}"
        elif hit["OBJECT"] in ("PROG", "CLAS"):
            out["program"] = name
    return out


def _source(where: dict) -> tuple[str, str]:
    """(FROM, WHERE) that select the cross-reference rows of the target's own code."""
    if where["kind"] == "class":
        return "wbcrossgt AS w", f"w~include LIKE '{where['program'].ljust(30, '=')}%'"
    return ("d010inc AS i INNER JOIN wbcrossgt AS w ON w~include = i~include",
            f"i~master = '{_q(where['program'])}'")


def _add(found: dict, kind: str, name: str, points: int, why: str, **facts: object) -> None:
    c = found.setdefault((kind, name), {"name": name, "kind": kind, "score": 0, "why": []})
    if why not in c["why"]:
        c["score"] += points
        c["why"].append(why)
    c.update({k: v for k, v in facts.items() if v not in ("", None)})


# One statement per ring carries the text and the internal flag too: a package like ME holds
# 800 extension points, and asking for those facts afterwards took 50 seconds.
_NEW = ("SELECT DISTINCT b~badi_name, b~enhspotname, b~mig_exit_name,\nh~internal, t~text\nFROM {frm}\n"
        "INNER JOIN enhspotheader AS h ON h~enhspot = b~enhspotname\n"
        "LEFT OUTER JOIN sotr_text AS t ON t~concept = b~shorttext_obj\nAND t~langu = 'E'\nWHERE {cond}")
_OLD = ("SELECT DISTINCT a~exit_name, a~internal, a~mltp_use, a~mig_enhspotname, t~text\nFROM {frm}\n"
        "LEFT OUTER JOIN sxs_attrt AS t ON t~exit_name = a~exit_name\nAND t~sprsl = 'E'\nWHERE {cond}")


def _ring(rows: Callable, found: dict, points: int, why: str, new: tuple[str, str], old: tuple[str, str]) -> bool:
    """One place to look: new-style and classic BAdIs. True when SAP had more than was read."""
    n = rows(_NEW.format(frm=new[0], cond=new[1]), _CAP)
    for r in n:
        _add(found, "badi", r["BADI_NAME"], points, why, spot=r["ENHSPOTNAME"], classic=r["MIG_EXIT_NAME"],
             text=r["TEXT"], internal=r["INTERNAL"] == "X" or None)
    o = rows(_OLD.format(frm=old[0], cond=old[1]), _CAP)
    for r in o:
        _add(found, "classic badi", r["EXIT_NAME"], points, why, text=r["TEXT"],
             single_use=r["MLTP_USE"] != "X", internal=r["INTERNAL"] == "X" or None)
    return len(n) >= _CAP or len(o) >= _CAP


def _collect(rows: Callable, where: dict, words: list[str]) -> tuple[dict, bool]:
    found: dict = {}
    more = False
    prog = where.get("program")
    if prog:
        frm, cond = _source(where)
        cond += "\nAND w~otype = 'TY'"
        more |= _ring(rows, found, CALLED, f"called in {prog}",
                      (f"{frm}\nINNER JOIN badi_spot AS b ON b~badi_name = w~name", cond),
                      (f"{frm}\nINNER JOIN sxs_inter AS x ON x~inter_name = w~name\n"
                       "INNER JOIN sxs_attr AS a ON a~exit_name = x~exit_name", cond))
        if where["kind"] != "class":
            exits = rows("SELECT DISTINCT c~name, m~name AS enh, t~modtext\nFROM d010inc AS i\n"
                         "INNER JOIN cross AS c ON c~include = i~include\n"
                         "INNER JOIN modsap AS m ON m~member = c~name\n"
                         "LEFT OUTER JOIN modsapt AS t ON t~name = m~name\nAND t~sprsl = 'E'\n"
                         f"WHERE i~master = '{_q(prog)}'\nAND c~type = 'F'", _CAP)
            more |= len(exits) >= _CAP
            for r in exits:
                _add(found, "customer exit", r["ENH"], CALLED, f"called in {prog}", function=r["NAME"],
                     text=r["MODTEXT"])
    if where.get("package"):
        pack = _q(where["package"])
        more |= _ring(rows, found, PACKAGE, f"in the same package {where['package']}",
                      ("tadir AS s\nINNER JOIN badi_spot AS b ON b~enhspotname = s~obj_name",
                       f"s~pgmid = 'R3TR'\nAND s~object = 'ENHS'\nAND s~devclass = '{pack}'"),
                      ("sxs_attr AS a", f"a~devclass = '{pack}'"))
    if words:
        cond = "\nAND ".join(_text_like("t~text", w) for w in words)
        more |= _ring(rows, found, NAMED, "its text matches", ("badi_spot AS b", cond), ("sxs_attr AS a", cond))
    return found, more


def _merge_migrated(found: dict) -> None:
    """A migrated classic BAdI is one extension point with two entries: keep the new one."""
    for (kind, _), c in list(found.items()):
        old = found.get(("classic badi", c.get("classic", ""))) if kind == "badi" and c.get("classic") else None
        if old:
            c["score"] += sum(_points(w) for w in old["why"] if w not in c["why"])
            c["why"] += [w for w in old["why"] if w not in c["why"]]
            c["text"] = c.get("text") or old.get("text", "")
            c["internal"] = c.get("internal") or old.get("internal")
            del found[("classic badi", old["name"])]


def _points(why: str) -> int:
    return CALLED if why.startswith("called") else PACKAGE if why.startswith("in the same") else NAMED


def _drop_internal(found: dict) -> list[str]:
    """SAP refuses an implementation of an internal BAdI, in SE19 too: not a candidate. Its own
    text is the only mark some carry ("... (SAP-Internal)")."""
    out = [k for k, c in found.items() if c.get("internal")
           or re.search(r"sap[- ]internal|\(internal\)|:\s*intern\.?$", c.get("text") or "", re.I)]
    for k in out:
        del found[k]
    return sorted(n for _, n in out)


def _word_score(c: dict, words: list[str]) -> tuple[int, list[str]]:
    blob = f"{c['name']} {c.get('text', '')}".lower().replace("_", " ")
    hits = [w for w in words if w.lower() in blob]
    return WORD * len(hits), hits


def _interfaces(rows: Callable, top: list[dict]) -> None:
    """A new-style BAdI's interface: the one its generated handle class is typed with."""
    need = {c["name"].ljust(30, "=") + "CI": c for c in top if c["kind"] == "badi" and not c.get("interface")}
    for part in _chunks(sorted(need)):
        for r in rows("SELECT DISTINCT include, name\nFROM wbcrossgt\nWHERE otype = 'TY'\n"
                      f"AND {_any('include', [_q(p) for p in part])}", _CAP):
            if re.match(r"(/\w+/)?IF_", r["NAME"]) and r["NAME"] != "IF_BADI_CONTEXT":
                need[r["INCLUDE"]]["interface"] = r["NAME"]
    for c in top:
        if c["kind"] == "classic badi" and not c.get("interface"):
            r = rows(f"SELECT inter_name\nFROM sxs_inter\nWHERE exit_name = '{_q(c['name'])}'", 1)
            c["interface"] = r[0]["INTER_NAME"] if r else ""


def _methods(rows: Callable, top: list[dict]) -> None:
    by: dict[str, list[dict]] = {}
    for c in top:
        if c.get("interface"):
            by.setdefault(c["interface"], []).append(c)
            c["methods"] = []
    for part in _chunks(sorted(by), 10):
        for r in rows("SELECT s~clsname, s~cmpname, t~descript\nFROM seocompo AS s\n"
                      "LEFT OUTER JOIN seocompotx AS t ON t~clsname = s~clsname\nAND t~cmpname = s~cmpname\n"
                      f"AND t~langu = 'E'\nWHERE s~cmptype = '1'\nAND {_any('s~clsname', [_q(p) for p in part])}",
                      600):
            for c in by[r["CLSNAME"]]:
                c["methods"].append({"name": r["CMPNAME"], "text": r["DESCRIPT"]})


def _implementations(rows: Callable, top: list[dict]) -> None:
    """Who already sits on the point: the customer's own implementations by name."""
    for c in top:
        c["active_implementations"], c["customer_implementations"] = 0, []
    new = {c["name"]: c for c in top if c["kind"] == "badi"}
    for part in _chunks(sorted(new)):
        for r in rows("SELECT badi_name, badi_impl, enhname, active\nFROM badiimpl_enh\n"
                      f"WHERE {_any('badi_name', [_q(p) for p in part])}", 1000):
            _count(new[r["BADI_NAME"]], r["BADI_IMPL"], r["ACTIVE"] == "X", r["ENHNAME"])
    old = {c.get("classic") or c["name"]: c for c in top
           if c["kind"] == "classic badi" or c.get("classic")}
    for part in _chunks(sorted(old)):
        for r in rows("SELECT e~exit_name, e~imp_name, a~active\nFROM sxc_exit AS e\n"
                      "INNER JOIN sxc_attr AS a ON a~imp_name = e~imp_name\n"
                      f"WHERE {_any('e~exit_name', [_q(p) for p in part])}", 1000):
            _count(old[r["EXIT_NAME"]], r["IMP_NAME"], r["ACTIVE"] == "X", "")


def _count(c: dict, name: str, active: bool, enhancement: str) -> None:
    c["active_implementations"] += active
    if re.match(r"[ZY]", name) or re.match(r"[ZY]", enhancement):
        c["customer_implementations"].append({"name": name, "active": active,
                                              **({"enhancement": enhancement} if enhancement else {})})


def _score_words(cands: list[dict], words: list[str]) -> None:
    for c in cands:
        points, hits = _word_score(c, words)
        spoken = [(m["name"], f"{m['name']} {m['text']}".lower().replace("_", " ")) for m in c.get("methods", [])]
        c["matching_methods"] = [n for n, s in spoken if any(w.lower() in s for w in words)]
        in_methods = [w for w in words if w not in hits and any(w.lower() in s for _, s in spoken)]
        c["score"] += points + WORD * len(in_methods)
        if hits or in_methods:
            c["why"].append("matches: " + ", ".join(hits + in_methods))


def find(rows: Callable, target: str = "", words: str = "", max_results: int = 12) -> dict:
    wanted = terms(words)
    if not (target or "").strip() and not wanted:
        return {"ok": False, "error": "bad_argument",
                "message": "Give a target (transaction, program, class, package), words, or both."}
    where = resolve(rows, target) if (target or "").strip() else {}
    if where and where["kind"] == "transaction" and not (where["program"] or where["package"]):
        return {"ok": False, "error": "no_program",
                "message": f"Transaction {where['target']} exists, but it starts no program this tool can follow "
                           "(a menu, or a parameter transaction of another kind). Give the program itself."}
    if where and not (where["program"] or where["package"]):
        return {"ok": False, "error": "not_found",
                "message": f"No transaction, program, function group, class or package named {where['target']}."}
    limit = max(1, min(int(max_results), 40))
    found, more = _collect(rows, where, wanted)
    _merge_migrated(found)
    internal = _drop_internal(found)
    # Two passes: methods are read for the best forty only, then the words are scored on them.
    first = sorted(found.values(), key=lambda c: (-c["score"] - _word_score(c, wanted)[0], c["name"]))
    top = first[:40]
    _interfaces(rows, top)
    _methods(rows, top)
    _score_words(top, wanted)
    top.sort(key=lambda c: (-c["score"], c["name"]))
    top = top[:limit]
    _implementations(rows, top)
    for c in top:
        c["methods"] = c.get("methods", [])[:40]
        c["occupied"] = bool(c.get("single_use") and any(i["active"] for i in c["customer_implementations"]))
    out = {"ok": True, "where": where, "words": wanted, "count": len(top), "candidates": top,
           "found_in_all": len(found), "more_in_sap": more, "sap_internal_left_out": internal[:40],
           "not_searched": "FORM user exits, enhancement points and implicit enhancements; RAP behaviour "
                           "extensions; BAdIs called by classes the program uses, unless they share its package"}
    if where.get("kind") in ("transaction", "program") and where["program"]:
        zz = rows("SELECT include\nFROM d010inc\n"
                  f"WHERE master = '{_q(where['program'])}'\nAND include LIKE '%ZZ'", 40)
        if zz:
            out["user_exit_includes"] = sorted(r["INCLUDE"] for r in zz)
    return out


def describe(rows: Callable, badi: str, max_implementations: int = 15) -> dict | None:
    """One new-style BAdI: spot, interface with methods, implementations. None: no such BAdI."""
    name = _q(badi)
    head = rows("SELECT b~badi_name, b~enhspotname, b~mig_exit_name, h~internal\nFROM badi_spot AS b\n"
                "INNER JOIN enhspotheader AS h ON h~enhspot = b~enhspotname\n"
                f"WHERE b~badi_name = '{name}'\nAND h~version = 'A'", 1)
    if not head:
        return None
    classic = head[0]["MIG_EXIT_NAME"]
    closed = classic and rows("SELECT exit_name\nFROM sxs_attr\nWHERE internal = 'X'\n"
                              f"AND exit_name = '{_q(classic)}'", 1)
    c = {"name": name, "kind": "badi"}
    _interfaces(rows, [c])
    _methods(rows, [c])
    impl = rows("SELECT badi_impl, enhname, active, is_example_imp, is_default_imp\nFROM badiimpl_enh\n"
                f"WHERE badi_name = '{name}'", 1000)
    impl.sort(key=lambda r: (not re.match(r"[ZY]", r["BADI_IMPL"]), r["ACTIVE"] != "X", r["BADI_IMPL"]))
    return {"badi_definition": name, "style": "new", "enhancement_spot": head[0]["ENHSPOTNAME"],
            "internal": head[0]["INTERNAL"] == "X" or bool(closed), "migrated_from_classic": classic,
            "interface": c.get("interface", ""), "methods": c.get("methods", []),
            "implementation_count": len(impl),
            "implementations": [{"impl_name": r["BADI_IMPL"], "enhancement": r["ENHNAME"],
                                 "active": r["ACTIVE"] == "X", "example": r["IS_EXAMPLE_IMP"] == "X",
                                 "default": r["IS_DEFAULT_IMP"] == "X"} for r in impl[:max_implementations]],
            "truncated": len(impl) > max_implementations}
