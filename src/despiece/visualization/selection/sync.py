"""Event bus de selección (puro, sin I/O). Un solo focus activo."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal

from despiece.visualization.linking.index import LinkIndex
from despiece.visualization.linking.resolve import resolve_selection

SelectionEvent = Literal["MarkSelected", "EntitySelected", "Clear"]


@dataclass(frozen=True)
class SelectionState:
    link_id: str | None = None
    mark: str | None = None  # etiqueta comercial
    handle: str | None = None
    marks: tuple[str, ...] = ()  # link_ids
    ambiguous: bool = False
    event: SelectionEvent = "Clear"

    def to_dict(self) -> dict[str, Any]:
        return {
            "link_id": self.link_id,
            "mark": self.mark,
            "handle": self.handle,
            "marks": list(self.marks),
            "ambiguous": self.ambiguous,
            "event": self.event,
        }


def clear(_state: SelectionState | None = None) -> SelectionState:
    return SelectionState(event="Clear")


def select_mark(
    index: LinkIndex,
    mark: str,
    *,
    xy: tuple[float, float] | None = None,
) -> SelectionState:
    resolved = resolve_selection(index, mark=mark, xy=xy)
    ids = tuple(resolved["marks"])
    return SelectionState(
        link_id=resolved["link_id"],
        mark=resolved["mark"],
        handle=resolved["handle"],
        marks=ids,
        ambiguous=bool(resolved["ambiguous"]),
        event="MarkSelected",
    )


def select_handle(
    index: LinkIndex,
    handle: str,
    *,
    xy: tuple[float, float] | None = None,
) -> SelectionState:
    resolved = resolve_selection(index, handle=handle, xy=xy)
    ids = tuple(resolved["marks"])
    return SelectionState(
        link_id=resolved["link_id"],
        mark=resolved["mark"],
        handle=(handle or "").strip() or None,
        marks=ids,
        ambiguous=bool(resolved["ambiguous"]),
        event="EntitySelected",
    )


def select_xy(index: LinkIndex, xy: tuple[float, float]) -> SelectionState:
    resolved = resolve_selection(index, xy=xy)
    ids = tuple(resolved["marks"])
    return SelectionState(
        link_id=resolved["link_id"],
        mark=resolved["mark"],
        handle=resolved["handle"],
        marks=ids,
        ambiguous=bool(resolved["ambiguous"]),
        event="EntitySelected",
    )


def apply_selection(
    index: LinkIndex,
    *,
    mark: str | None = None,
    handle: str | None = None,
    xy: tuple[float, float] | None = None,
) -> SelectionState:
    """Preferencia: mark/link_id (+xy) → handle (+xy) → xy solo."""
    if mark:
        return select_mark(index, mark, xy=xy)
    if handle:
        return select_handle(index, handle, xy=xy)
    if xy is not None:
        return select_xy(index, xy)
    return clear()


def merge_focus(state: SelectionState, **updates: Any) -> SelectionState:
    return replace(state, **updates)
