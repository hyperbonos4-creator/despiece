"""Pérdida por corte (kerf) en patrones 1D."""

from __future__ import annotations


def kerf_for_pieces(n_pieces: int, kerf_m: float) -> float:
    """n piezas en una varilla ⇒ (n - 1) cortes entre ellas."""
    if n_pieces <= 1 or kerf_m <= 0:
        return 0.0
    return (n_pieces - 1) * kerf_m


def fits_on_stock(
    piece_lengths_m: list[float],
    stock_m: float,
    kerf_m: float,
) -> bool:
    if not piece_lengths_m:
        return True
    total = sum(piece_lengths_m) + kerf_for_pieces(len(piece_lengths_m), kerf_m)
    return total <= stock_m + 1e-9


def remnant_after(
    piece_lengths_m: list[float],
    stock_m: float,
    kerf_m: float,
) -> float:
    used = sum(piece_lengths_m) + kerf_for_pieces(len(piece_lengths_m), kerf_m)
    return max(0.0, round(stock_m - used, 6))
