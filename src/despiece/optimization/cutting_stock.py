"""Corte 1D por diámetro: exacto (DP) en instancias pequeñas, FFD en el resto."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from despiece.optimization.constraints import PlantProfile
from despiece.optimization.kerf import fits_on_stock, kerf_for_pieces, remnant_after
from despiece.optimization.types import (
    CutDemand,
    CutPattern,
    CutPiece,
    DiameterCutPlan,
)

# DP exacto solo si el espacio de estados cabe en memoria.
EXACT_MAX_PIECES = 28
EXACT_MAX_DISTINCT = 4
EXACT_MAX_STATES = 200_000
PATTERN_BUDGET = 5_000


class CutInfeasibleError(ValueError):
    """Demanda imposible con el perfil de planta."""


@dataclass
class _OpenBar:
    stock_m: float
    pieces: list[tuple[str, float]] = field(default_factory=list)

    def lengths(self) -> list[float]:
        return [length for _, length in self.pieces]


def _expand_pieces(demands: list[CutDemand]) -> list[tuple[str, float]]:
    pieces: list[tuple[str, float]] = []
    for demand in demands:
        for _ in range(demand.quantity):
            pieces.append((demand.mark, float(demand.length_m)))
    pieces.sort(key=lambda item: (-item[1], item[0]))
    return pieces


def _longest_stock(length_m: float, options: list[float], profile: PlantProfile) -> float | None:
    """
    Mayor varilla comercial que admite la pieza.

    Objetivo primario de la spec: minimizar el número de varillas.
    Una varilla más larga cabe más piezas que varias cortas.
    """
    if profile.max_piece_length_m is not None and length_m > profile.max_piece_length_m + 1e-9:
        return None
    if length_m < profile.min_piece_length_m:
        return None
    fitting = [stock for stock in options if fits_on_stock([length_m], stock, profile.kerf_m)]
    if not fitting:
        return None
    return max(fitting)


def _can_add(bar: _OpenBar, mark: str, length_m: float, profile: PlantProfile) -> bool:
    if profile.max_piece_length_m is not None and length_m > profile.max_piece_length_m:
        return False
    if length_m < profile.min_piece_length_m:
        return False
    if length_m > bar.stock_m + 1e-9:
        return False
    if profile.max_pieces_per_bar is not None and len(bar.pieces) >= profile.max_pieces_per_bar:
        return False
    if not profile.allow_mixed_marks_on_stock and bar.pieces:
        if any(existing != mark for existing, _ in bar.pieces):
            return False
    return fits_on_stock(bar.lengths() + [length_m], bar.stock_m, profile.kerf_m)


def _placement_rank(bar: _OpenBar, length_m: float, profile: PlantProfile) -> tuple[int, float]:
    """
    Desempate: preferir remanente reutilizable (>= min) y, entre ellos, el mayor.
    Si todos quedan como scrap, el corte más ajustado.
    """
    remnant = remnant_after(bar.lengths() + [length_m], bar.stock_m, profile.kerf_m)
    if remnant + 1e-9 >= profile.min_remnant_m:
        return (0, -remnant)
    return (1, remnant)


def _patterns_from_bars(
    bars: list[_OpenBar],
    profile: PlantProfile,
) -> tuple[list[CutPattern], float]:
    grouped: dict[tuple, list[_OpenBar]] = defaultdict(list)
    for bar in bars:
        counts: dict[tuple[str, float], int] = defaultdict(int)
        for mark, length_m in bar.pieces:
            counts[(mark, round(length_m, 6))] += 1
        key = (round(bar.stock_m, 6), tuple(sorted((m, L, c) for (m, L), c in counts.items())))
        grouped[key].append(bar)

    patterns: list[CutPattern] = []
    total_kerf = 0.0
    for _key, group in grouped.items():
        sample = group[0]
        lengths = sample.lengths()
        kerf_total = kerf_for_pieces(len(lengths), profile.kerf_m)
        remnant = remnant_after(lengths, sample.stock_m, profile.kerf_m)
        scrap = remnant if remnant < profile.min_remnant_m - 1e-9 else 0.0
        reusable = 0.0 if scrap > 0 else remnant
        counts: dict[tuple[str, float], int] = defaultdict(int)
        for mark, length_m in sample.pieces:
            counts[(mark, round(length_m, 6))] += 1
        cuts = [CutPiece(mark=m, length_m=L, count=c) for (m, L), c in sorted(counts.items())]
        n = len(group)
        patterns.append(
            CutPattern(
                stock_length_m=sample.stock_m,
                cuts=cuts,
                remnant_m=round(reusable, 6),
                scrap_m=round(scrap, 6),
                kerf_total_m=round(kerf_total, 6),
                bar_count=n,
            )
        )
        total_kerf += kerf_total * n
    return patterns, total_kerf


def _plan_from_bars(
    diameter_code: str,
    demands: list[CutDemand],
    bars: list[_OpenBar],
    profile: PlantProfile,
    solver: str,
) -> DiameterCutPlan:
    patterns, total_kerf = _patterns_from_bars(bars, profile)
    demand_len = sum(d.length_m * d.quantity for d in demands)
    stock_len = sum(bar.stock_m for bar in bars)
    util = (demand_len / stock_len * 100.0) if stock_len > 0 else 0.0
    primary = profile.primary_stock_m(diameter_code) if bars else profile.primary_stock_m(diameter_code)  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    return DiameterCutPlan(
        diameter_code=diameter_code,
        stock_length_m=primary,
        patterns=patterns,
        bars_used=len(bars),
        total_demand_length_m=round(demand_len, 6),
        total_stock_length_m=round(stock_len, 6),
        total_kerf_m=round(total_kerf, 6),
        utilization_pct=round(util, 4),
        solver=solver,
    )


def pack_heuristic(
    diameter_code: str,
    demands: list[CutDemand],
    profile: PlantProfile,
) -> DiameterCutPlan:
    """FFD. Nueva varilla = menor longitud comercial que cabe. Desempate de remanente."""
    options = profile.stock_lengths_for(diameter_code)
    pieces = _expand_pieces(demands)
    for mark, length_m in pieces:
        if _longest_stock(length_m, options, profile) is None:
            raise CutInfeasibleError(
                f"{diameter_code}: pieza {mark} {length_m} m no cabe "
                f"(stock {options}, max_piece {profile.max_piece_length_m}, "
                f"kerf {profile.kerf_m} m)"
            )

    bars: list[_OpenBar] = []
    for mark, length_m in pieces:
        candidates = [bar for bar in bars if _can_add(bar, mark, length_m, profile)]
        if candidates:
            best = min(candidates, key=lambda bar: _placement_rank(bar, length_m, profile))
            best.pieces.append((mark, length_m))
            continue
        stock = _longest_stock(length_m, options, profile)
        assert stock is not None
        bars.append(_OpenBar(stock_m=stock, pieces=[(mark, length_m)]))
    return _plan_from_bars(diameter_code, demands, bars, profile, "heuristic_ffd")


class PatternBudgetExceeded(RuntimeError):
    """La enumeración superó PATTERN_BUDGET; hay que usar la heurística."""


def _item_groups(demands: list[CutDemand], profile: PlantProfile) -> list[tuple[str | None, float, int]]:  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    """
    Columnas del DP.

    Si no se pueden mezclar marcas, cada columna es (marca, longitud).
    Si se pueden mezclar, se agrupa solo por longitud.
    """
    grouped: dict[tuple[str | None, float], int] = defaultdict(int)
    for demand in demands:
        mark = None if profile.allow_mixed_marks_on_stock else demand.mark
        key = (mark, round(demand.length_m, 6))
        grouped[key] += demand.quantity
    return [(mark, length, qty) for (mark, length), qty in sorted(grouped.items(), key=lambda item: (item[0][1], item[0][0] or ""))]  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra


def _can_use_exact(demands: list[CutDemand], profile: PlantProfile) -> bool:
    total = sum(d.quantity for d in demands)
    distinct = len(_item_groups(demands, profile))
    if total > EXACT_MAX_PIECES or distinct > EXACT_MAX_DISTINCT or distinct == 0:
        return False
    states = 1
    for _mark, _length, qty in _item_groups(demands, profile):
        states *= qty + 1
        if states > EXACT_MAX_STATES:
            return False
    return True


def _enumerate_patterns(
    lengths: list[float],
    demand_caps: list[int],
    marks: list[str | None],
    stock: float,
    profile: PlantProfile,
) -> list[tuple[int, ...]]:
    found: list[tuple[int, ...]] = []

    def rec(index: int, counts: list[int]) -> None:
        if len(found) > PATTERN_BUDGET:
            raise PatternBudgetExceeded()
        if index == len(lengths):
            pieces = [lengths[i] for i, count in enumerate(counts) for _ in range(count)]
            if not pieces:
                return
            if not profile.allow_mixed_marks_on_stock:
                used = {marks[i] for i, count in enumerate(counts) if count}
                if len(used) > 1:
                    return
            if profile.max_pieces_per_bar is not None and len(pieces) > profile.max_pieces_per_bar:
                return
            if fits_on_stock(pieces, stock, profile.kerf_m):
                found.append(tuple(counts))
            return
        physical = int((stock + 1e-9) // lengths[index]) if lengths[index] > 0 else 0
        cap = min(physical, demand_caps[index])
        for count in range(cap + 1):
            counts.append(count)
            rec(index + 1, counts)
            counts.pop()

    rec(0, [])
    return found


def _pattern_reusable(
    pattern: tuple[int, ...],
    lengths: list[float],
    stock: float,
    profile: PlantProfile,
) -> float:
    pieces = [lengths[i] for i, count in enumerate(pattern) for _ in range(count)]
    remnant = remnant_after(pieces, stock, profile.kerf_m)
    if remnant + 1e-9 >= profile.min_remnant_m:
        return remnant
    return 0.0


def pack_exact(
    diameter_code: str,
    demands: list[CutDemand],
    profile: PlantProfile,
) -> DiameterCutPlan:
    """
    Mínimo de varillas por DP sobre patrones factibles.
    Una sola longitud comercial (la primaria). Instancias pequeñas.
    """
    stock = profile.primary_stock_m(diameter_code)
    columns = _item_groups(demands, profile)
    lengths = [length for _mark, length, _qty in columns]
    need = [qty for _mark, _length, qty in columns]
    for mark, length, _qty in columns:
        if profile.max_piece_length_m is not None and length > profile.max_piece_length_m + 1e-9:
            raise CutInfeasibleError(
                f"{diameter_code}: pieza {mark or ''} {length} m > max_piece "
                f"{profile.max_piece_length_m} m"
            )
        if length > stock + 1e-9 or length < profile.min_piece_length_m:
            raise CutInfeasibleError(f"{diameter_code}: {length} m fuera de stock/mínimo")

    try:
        patterns = _enumerate_patterns(
            lengths,
            need,
            [mark for mark, _length, _qty in columns],
            stock,
            profile,
        )
    except PatternBudgetExceeded:
        return pack_heuristic(diameter_code, demands, profile)
    if not patterns:
        raise CutInfeasibleError(f"{diameter_code}: ningún patrón cabe en {stock} m")

    # (n_varillas, remanente_reusable_acumulado, patrón elegido)
    zero = tuple(0 for _ in need)
    memo: dict[tuple[int, ...], tuple[int, float, tuple[int, ...] | None]] = {
        zero: (0, 0.0, None)
    }

    def solve(state: tuple[int, ...]) -> tuple[int, float]:
        if state in memo:
            return memo[state][0], memo[state][1]
        best = (10**9, -1.0)
        best_pat: tuple[int, ...] | None = None
        for pattern in patterns:
            nxt = []
            ok = True
            for have, take in zip(state, pattern, strict=True):
                if take > have:
                    ok = False
                    break
                nxt.append(have - take)
            if not ok or tuple(nxt) == state:
                continue
            sub_bars, sub_reuse = solve(tuple(nxt))
            reuse = sub_reuse + _pattern_reusable(pattern, lengths, stock, profile)
            cand = (1 + sub_bars, reuse)
            # Menos varillas; a igualdad, más remanente reutilizable.
            if cand[0] < best[0] or (cand[0] == best[0] and cand[1] > best[1]):
                best = cand
                best_pat = pattern
        if best_pat is None:
            raise CutInfeasibleError(f"{diameter_code}: demanda no cubrible en {stock} m")
        memo[state] = (best[0], best[1], best_pat)
        return best[0], best[1]

    solve(tuple(need))

    # Dueños por columna: si no hay mezcla, la columna ya es una marca.
    owners: list[list[tuple[str, int]]] = []
    if profile.allow_mixed_marks_on_stock:
        by_length: dict[float, list[tuple[str, int]]] = defaultdict(list)
        for demand in demands:
            by_length[round(demand.length_m, 6)].append((demand.mark, demand.quantity))
        for _mark, length, _qty in columns:
            owners.append(list(by_length[length]))
    else:
        owners = [[(mark or "", qty)] for mark, _length, qty in columns]

    bars: list[_OpenBar] = []
    state = tuple(need)
    while any(state):
        pattern = memo[state][2]
        if pattern is None:
            break
        pieces: list[tuple[str, float]] = []
        for index, count in enumerate(pattern):
            left = count
            pools = owners[index]
            for mark_i, (mark, qty) in enumerate(pools):
                if left <= 0 or qty <= 0:
                    continue
                take = min(left, qty)
                pieces.extend((mark, lengths[index]) for _ in range(take))
                pools[mark_i] = (mark, qty - take)
                left -= take
        bars.append(_OpenBar(stock_m=stock, pieces=pieces))
        state = tuple(have - take for have, take in zip(state, pattern, strict=True))

    return _plan_from_bars(diameter_code, demands, bars, profile, "exact_dp")


def pack_diameter(
    diameter_code: str,
    demands: list[CutDemand],
    profile: PlantProfile,
) -> DiameterCutPlan:
    if not demands:
        stock = profile.primary_stock_m(diameter_code)
        return DiameterCutPlan(
            diameter_code=diameter_code,
            stock_length_m=stock,
            patterns=[],
            bars_used=0,
            solver="heuristic_ffd",
        )
    if _can_use_exact(demands, profile) and len(profile.stock_lengths_for(diameter_code)) == 1:
        return pack_exact(diameter_code, demands, profile)
    return pack_heuristic(diameter_code, demands, profile)


def pack_all(demands: list[CutDemand], profile: PlantProfile) -> list[DiameterCutPlan]:
    by_diameter: dict[str, list[CutDemand]] = defaultdict(list)
    for demand in demands:
        by_diameter[demand.diameter_code].append(demand)
    return [
        pack_diameter(diameter, items, profile)
        for diameter, items in sorted(by_diameter.items())
    ]
