"""Índices mark ↔ handle ↔ xy."""

from despiece.visualization.linking.index import LinkIndex, build_link_index
from despiece.visualization.linking.resolve import (
    primary_handle,
    resolve_from_handle,
    resolve_from_xy,
)

__all__ = [
    "LinkIndex",
    "build_link_index",
    "primary_handle",
    "resolve_from_handle",
    "resolve_from_xy",
]
