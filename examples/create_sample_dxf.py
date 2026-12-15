"""Genera un DXF de ejemplo: vigas, columna, losa y zapata."""

from pathlib import Path

import ezdxf


def main() -> None:
    out = Path(__file__).with_name("sample_beam.dxf")
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6  # meters
    msp = doc.modelspace()

    for name, color in (
        ("ESTRUCTURA", 1),
        ("ACERO", 3),
        ("COTAS", 4),
        ("TEXTOS", 7),
        ("COLUMNAS", 6),
        ("LOSAS", 5),
        ("CIMENTACION", 8),
    ):
        if name not in doc.layers:
            doc.layers.add(name, color=color)

    # --- Viga V-101 ---
    msp.add_lwpolyline(
        [(0, 0), (5.80, 0), (5.80, 0.40), (0, 0.40)],
        close=True,
        dxfattribs={"layer": "ESTRUCTURA"},
    )
    msp.add_text(
        "V-101 30x40 4#5 inf / 2#4 sup Estribos #3 @20",
        dxfattribs={"layer": "TEXTOS", "height": 0.12},
    ).set_placement((0.2, 0.55))
    msp.add_text("L=5.80m", dxfattribs={"layer": "COTAS", "height": 0.10}).set_placement(
        (2.4, -0.25)
    )

    # --- Viga V-102 ---
    y0 = 2.0
    msp.add_lwpolyline(
        [(0, y0), (6.20, y0), (6.20, y0 + 0.45), (0, y0 + 0.45)],
        close=True,
        dxfattribs={"layer": "ESTRUCTURA"},
    )
    msp.add_text(
        "V-102 30x45 4#5 inf / 2#4 sup Est. #3 c/15",
        dxfattribs={"layer": "TEXTOS", "height": 0.12},
    ).set_placement((0.2, y0 + 0.60))
    msp.add_text("L=6.20m", dxfattribs={"layer": "COTAS", "height": 0.10}).set_placement(
        (2.5, y0 - 0.25)
    )

    # --- Columna C-101 ---
    cx, cy = 8.0, 0.5
    msp.add_lwpolyline(
        [(cx, cy), (cx + 0.40, cy), (cx + 0.40, cy + 0.40), (cx, cy + 0.40)],
        close=True,
        dxfattribs={"layer": "COLUMNAS"},
    )
    msp.add_text(
        "C-101 40x40 8#5 Estribos #3 @20 H=2.80",
        dxfattribs={"layer": "TEXTOS", "height": 0.12},
    ).set_placement((cx - 0.1, cy + 0.55))

    # --- Losa L-1 ---
    msp.add_lwpolyline(
        [(0, 4.5), (5.0, 4.5), (5.0, 8.5), (0, 8.5)],
        close=True,
        dxfattribs={"layer": "LOSAS"},
    )
    msp.add_text(
        "LOSA L-1 5.00x4.00 e=15 #4 @20 inf / #3 @25 sup",
        dxfattribs={"layer": "TEXTOS", "height": 0.15},
    ).set_placement((0.2, 8.7))

    # --- Zapata Z-1 ---
    msp.add_lwpolyline(
        [(8.0, 4.5), (10.5, 4.5), (10.5, 7.0), (8.0, 7.0)],
        close=True,
        dxfattribs={"layer": "CIMENTACION"},
    )
    msp.add_text(
        "Z-1 2.50x2.50 #6 @15 ambos sentidos 4#5 arranque",
        dxfattribs={"layer": "TEXTOS", "height": 0.12},
    ).set_placement((8.0, 7.2))

    doc.saveas(out)
    print(f"Escrito {out}")


if __name__ == "__main__":
    main()
