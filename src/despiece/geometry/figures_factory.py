"""Fábrica de figuras estándar para cartillas."""

from __future__ import annotations

from despiece.models.figures import FigureCode, RebarFigure


def make_figure(
    code: str | FigureCode,
    *,
    A: float | None = None,
    B: float | None = None,
    C: float | None = None,
    D: float | None = None,
    E: float | None = None,
    F: float | None = None,
    G: float | None = None,
    H: float | None = None,
    J: float | None = None,
    K: float | None = None,
    hook_start_deg: float | None = None,
    hook_end_deg: float | None = None,
    description: str = "",
) -> RebarFigure:
    """Crea una figura a partir de tramos nominados (A–K)."""
    legs: dict[str, float] = {}
    for label, value in (
        ("A", A),
        ("B", B),
        ("C", C),
        ("D", D),
        ("E", E),
        ("F", F),
        ("G", G),
        ("H", H),
        ("J", J),
        ("K", K),
    ):
        if value is not None:
            legs[label] = value

    resolved = _resolve_code(code)
    defaults = _default_hooks(resolved)
    return RebarFigure(
        code=resolved,
        legs=legs,
        hook_start_deg=hook_start_deg if hook_start_deg is not None else defaults[0],
        hook_end_deg=hook_end_deg if hook_end_deg is not None else defaults[1],
        description=description or _default_description(resolved),
    )


def _resolve_code(code: str | FigureCode) -> FigureCode | str:
    """Conserva códigos de proveedor no estándar (98, 9944, 00…)."""
    if isinstance(code, FigureCode):
        return code
    raw = str(code).strip()
    if raw in {"00", "0"}:
        return FigureCode.STRAIGHT
    try:
        return FigureCode(raw)
    except ValueError:
        return raw


def straight(length_m: float, *, hooks: str = "none") -> RebarFigure:
    """Barra recta; hooks: none | start | end | both."""
    hook_start = 90.0 if hooks in {"start", "both"} else None
    hook_end = 90.0 if hooks in {"end", "both"} else None
    code = {
        "none": FigureCode.STRAIGHT,
        "start": FigureCode.HOOK_ONE,
        "end": FigureCode.HOOK_ONE,
        "both": FigureCode.HOOK_BOTH,
    }[hooks]
    return make_figure(code, A=length_m, hook_start_deg=hook_start, hook_end_deg=hook_end)


def l_shape(a_m: float, b_m: float) -> RebarFigure:
    return make_figure(FigureCode.L_SHAPE, A=a_m, B=b_m)


def u_shape(a_m: float, b_m: float, c_m: float | None = None) -> RebarFigure:
    return make_figure(FigureCode.U_SHAPE, A=a_m, B=b_m, C=c_m if c_m is not None else a_m)


def closed_stirrup(width_m: float, height_m: float) -> RebarFigure:
    return make_figure(FigureCode.STIRRUP_CLOSED, A=width_m, B=height_m)


def _default_hooks(code: FigureCode | str) -> tuple[float | None, float | None]:
    if not isinstance(code, FigureCode):
        return (None, None)
    if code == FigureCode.HOOK_ONE:
        return (None, 90.0)
    if code == FigureCode.HOOK_BOTH:
        return (90.0, 90.0)
    if code == FigureCode.STIRRUP_CLOSED:
        return (135.0, 135.0)
    return (None, None)


def _default_description(code: FigureCode | str) -> str:
    if isinstance(code, FigureCode):
        return {
            FigureCode.STRAIGHT: "Barra recta",
            FigureCode.HOOK_ONE: "Barra con gancho en un extremo",
            FigureCode.HOOK_BOTH: "Barra con ganchos en ambos extremos",
            FigureCode.L_SHAPE: "Figura en L",
            FigureCode.U_SHAPE: "Figura en U",
            FigureCode.Z_SHAPE: "Figura en Z",
            FigureCode.STIRRUP_CLOSED: "Estribo cerrado",
            FigureCode.STIRRUP_OPEN: "Estribo abierto",
            FigureCode.CUSTOM: "Figura personalizada",
        }.get(code, "")
    return f"Figura proveedor {code}"
