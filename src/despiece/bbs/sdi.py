"""Importador de archivos SteelPac / SCORPIO .SDI."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from despiece.bbs.rows import BbsRow

_TAG_RE = re.compile(r"^\[([A-Z0-9]+):(.*)\]\s*$")
_WEIGHT_RE = re.compile(r"Weight\s*:\s*([\d.,]+)\s*kg", re.IGNORECASE)
_DIM_LABELS = ("A", "B", "C", "D", "E", "F", "G", "H", "J", "K")


def load_sdi(path: str | Path) -> list[BbsRow]:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return parse_sdi_text(text, source_name=str(path))


def parse_sdi_text(text: str, *, source_name: str = "") -> list[BbsRow]:
    """
    Parsea un .SDI estilo SCORPIO.

    MHMEM fija el elemento estructural para las filas LDDAT siguientes.
    LDDAT: id, release, mark, size, members, qty, total, cut_mm, shape, A…K, …
    """
    current_element = ""
    header: dict[str, str] = {}
    file_weight: float | None = None
    rows: list[BbsRow] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(";"):
            match = _WEIGHT_RE.search(line)
            if match:
                file_weight = float(match.group(1).replace(",", ""))
            continue

        tag_match = _TAG_RE.match(line)
        if not tag_match:
            continue
        tag, payload = tag_match.group(1), tag_match.group(2)

        if tag == "MHMEM":
            current_element = _unquote(payload)
            continue

        if tag == "LDDAT":
            row = _parse_lddat(payload, element=current_element, source_name=source_name)
            if row is not None:
                rows.append(row)
            continue

        if tag.startswith("FH") or tag.startswith("CH") or tag.startswith("SR") or tag == "DHDNO":
            header[tag] = _unquote(payload)

    if file_weight is not None and rows:
        # Peso acumulado del archivo (referencia); no se reparte por fila aquí.
        for row in rows:
            row.raw.setdefault("file_weight_kg", file_weight)

    return rows


def sdi_header(path: str | Path) -> dict[str, str]:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    header: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        tag_match = _TAG_RE.match(line)
        if not tag_match:
            continue
        tag, payload = tag_match.group(1), tag_match.group(2)
        if tag == "LDDAT" or tag == "MHMEM":
            continue
        header[tag] = _unquote(payload)
    return header


def _parse_lddat(payload: str, *, element: str, source_name: str) -> BbsRow | None:
    values = _split_csv_like(payload)
    if len(values) < 9:
        return None

    mark = str(values[2]).strip().strip('"')
    size = str(values[3]).strip().strip('"')
    shape = str(values[8]).strip().strip('"')

    dims: dict[str, float | None] = {}
    for i, label in enumerate(_DIM_LABELS):
        idx = 9 + i
        dims[label] = _num(values[idx]) if idx < len(values) else None

    total = int(_num(values[6]) or 0)
    if not mark:
        return None

    return BbsRow(
        mark=mark,
        element=element,
        size=size,
        members=int(_num(values[4]) or 0) or None,
        qty_each=int(_num(values[5]) or 0) or None,
        total=total,
        cut_mm=float(_num(values[7]) or 0),
        shape=shape,
        A=dims["A"],
        B=dims["B"],
        C=dims["C"],
        D=dims["D"],
        E=dims["E"],
        F=dims["F"],
        G=dims["G"],
        H=dims["H"],
        J=dims["J"],
        K=dims["K"],
        source="sdi",
        raw={"source_file": source_name, "lddat": values},
    )


def _split_csv_like(payload: str) -> list:
    """Parsea lista estilo CSV tolerando comillas."""
    try:
        return list(ast.literal_eval(f"[{payload}]"))
    except (SyntaxError, ValueError):
        parts: list[str] = []
        current: list[str] = []
        in_quote = False
        for ch in payload:
            if ch == '"':
                in_quote = not in_quote
                current.append(ch)
            elif ch == "," and not in_quote:
                parts.append("".join(current).strip())
                current = []
            else:
                current.append(ch)
        if current:
            parts.append("".join(current).strip())
        return parts


def _unquote(value: str) -> str:
    v = value.strip()
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        return v[1:-1]
    return v


def _num(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text or text == '""':
        return None
    try:
        return float(text.strip('"'))
    except ValueError:
        return None
