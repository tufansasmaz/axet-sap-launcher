"""Verifier — compute before/after finding-count delta for a batch.

Inputs:
  - ``before`` and ``after`` lists of ATCFindings (one from the original ATC
    export, one from the post-import recheck XML).
  - ``batch_id``, ``report_path``.
  - ``objects``: the names of the batch's objects; findings of any other object
    are left out of both sides. The original export covers the whole project,
    so without this every finding a batch-only recheck did not look at read as
    "resolved" (2026-12-23).

Findings are counted per ``(object_type, object_name.upper(), check_id)``, not
matched by line: a fix that adds or removes a line moves every finding below
it, and a moved finding is neither resolved nor new. The price: a fix that
clears one finding and causes another of the same check in the same object
shows as one remaining.

The result dict (also stdout-friendly) gets appended to the remediation
report under a fresh ``## Verification — batch <id>`` section.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from scripts.schemas import ATCFinding


def _key(f: ATCFinding) -> tuple[str, str, str]:
    return (f.object_type.upper(), f.object_name.upper(), f.check_id)


def verify(
    *,
    before: list[ATCFinding],
    after: list[ATCFinding],
    batch_id: str,
    report_path: Path,
    objects: set[str] | None = None,
) -> dict[str, Any]:
    """Compute the delta and append a Verification section to ``report_path``.

    Returns a dict with: resolved_count, remaining_count, new_count,
    delta_per_category, batch_objects (None when the batch's objects are not
    known and every finding was compared). Per object and check:

      resolved  = before - after, when fewer are left
      remaining = the smaller of the two
      new       = after - before, when there are more
    """
    if objects is not None:
        names = {o.upper() for o in objects}
        before = [f for f in before if f.object_name.upper() in names]
        after = [f for f in after if f.object_name.upper() in names]

    before_keys = Counter(_key(f) for f in before)
    after_keys = Counter(_key(f) for f in after)

    # delta_per_category[check_id] = after.count(check_id) - before.count(check_id)
    before_counter = Counter(f.check_id for f in before)
    after_counter = Counter(f.check_id for f in after)
    all_check_ids = set(before_counter) | set(after_counter)
    delta_per_category = {
        cid: after_counter.get(cid, 0) - before_counter.get(cid, 0)
        for cid in sorted(all_check_ids)
    }

    summary: dict[str, Any] = {
        "batch_id": batch_id,
        "before_total": len(before),
        "after_total": len(after),
        "resolved_count": sum((before_keys - after_keys).values()),
        "remaining_count": sum((before_keys & after_keys).values()),
        "new_count": sum((after_keys - before_keys).values()),
        "batch_objects": None if objects is None else len(objects),
        "delta_per_category": delta_per_category,
    }

    _append_section(report_path, batch_id, summary)
    return summary


def _append_section(report_path: Path, batch_id: str, summary: dict[str, Any]) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    existing = report_path.read_text(encoding="utf-8") if report_path.is_file() else ""

    lines: list[str] = []
    lines.append("")
    lines.append(f"## Verification — batch {batch_id}")
    lines.append("")
    if summary["batch_objects"] is None:
        lines.append("- Compared: **every finding in both files**; the batch's ZIP was not "
                     "found, so findings outside the batch may read as resolved")
    else:
        lines.append(f"- Compared: the batch's {summary['batch_objects']} object(s)")
    lines.append(f"- Before total: **{summary['before_total']}**")
    lines.append(f"- After total: **{summary['after_total']}**")
    lines.append(f"- Resolved: **{summary['resolved_count']}**")
    lines.append(f"- Remaining: **{summary['remaining_count']}**")
    lines.append(f"- New (regressions): **{summary['new_count']}**")
    lines.append("")
    if summary["delta_per_category"]:
        lines.append("| check_id | delta (after - before) |")
        lines.append("|---|---:|")
        for cid, delta in summary["delta_per_category"].items():
            lines.append(f"| `{cid}` | {delta:+d} |")
    lines.append("")

    new_body = existing.rstrip("\n") + "\n" + "\n".join(lines) + "\n"
    report_path.write_text(new_body, encoding="utf-8")
