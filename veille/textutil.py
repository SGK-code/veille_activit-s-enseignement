"""Petits utilitaires texte : nettoyage HTML, dates Légifrance, diff mot à mot."""
from __future__ import annotations

import difflib
import html
import re
from datetime import datetime, timezone

_TAG = re.compile(r"<[^>]+>")
_BR = re.compile(r"<\s*(br|/p|/div|/li|/h\d)\s*/?>", re.I)


def strip_html(value: str | None) -> str:
    if not value:
        return ""
    text = _BR.sub("\n", value)
    text = _TAG.sub("", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def lf_date(value) -> str | None:
    """Les dates Légifrance arrivent en millisecondes epoch ou en ISO. Renvoie AAAA-MM-JJ."""
    if value in (None, "", 0):
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.lstrip("-").isdigit()):
        ms = int(value)
        try:
            d = datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date()
        except (OverflowError, OSError, ValueError):
            return None
        return None if d.year >= 2999 else d.isoformat()
    return str(value)[:10]


def _tokens(text: str) -> list[str]:
    return re.findall(r"\s+|[^\s]+", text or "")


def _segments(old: str, new: str) -> list[tuple[str, str, str]]:
    """Segments ('equal'|'change', ancien, nouveau), en fusionnant les changements séparés
    uniquement par des espaces (sinon « quinze jours » -> « un mois » est découpé mot par mot)."""
    a, b = _tokens(old), _tokens(new)
    segs: list[list] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        sa, sb = "".join(a[i1:i2]), "".join(b[j1:j2])
        kind = "equal" if op == "equal" else "change"
        segs.append([kind, sa, sb])
    merged: list[list] = []
    i = 0
    while i < len(segs):
        seg = segs[i]
        if (seg[0] == "equal" and not seg[1].strip() and merged and merged[-1][0] == "change"
                and i + 1 < len(segs) and segs[i + 1][0] == "change"):
            merged[-1][1] += seg[1] + segs[i + 1][1]
            merged[-1][2] += seg[2] + segs[i + 1][2]
            i += 2
            continue
        if merged and merged[-1][0] == seg[0] == "change":
            merged[-1][1] += seg[1]
            merged[-1][2] += seg[2]
        else:
            merged.append(list(seg))
        i += 1
    return [tuple(s) for s in merged]


def word_diff_html(old: str, new: str) -> str:
    out = []
    for kind, sa, sb in _segments(old, new):
        if kind == "equal":
            out.append(html.escape(sa))
            continue
        if sa:
            out.append(f"<del>{html.escape(sa)}</del>")
        if sb:
            out.append(f"<ins>{html.escape(sb)}</ins>")
    return "".join(out).replace("\n", "<br>")


def word_diff_text(old: str, new: str) -> str:
    """Diff lisible par un LLM : [-supprimé-]{+ajouté+}."""
    out = []
    for kind, sa, sb in _segments(old, new):
        if kind == "equal":
            out.append(sa)
            continue
        if sa:
            out.append(f"[-{sa}-]")
        if sb:
            out.append(f"{{+{sb}+}}")
    return "".join(out)


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "\n[… texte tronqué …]"
