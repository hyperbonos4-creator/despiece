"""Análisis rápido de DWG reales convertidos vía ODA."""

from __future__ import annotations

from pathlib import Path

from ezdxf import options
from ezdxf.addons import odafc

EXE = Path.home() / "AppData/Local/ODA/ODAFileConverter/ODAFileConverter.exe"
options.set("odafc-addon", "win_exec_path", str(EXE))


def analyze(path: Path) -> None:
    doc = odafc.readfile(str(path))
    print("====", path.name, "====")
    print("units INSUNITS", doc.header.get("$INSUNITS"))

    msp = doc.modelspace()
    mt: list[str] = []
    for e in msp:
        if e.dxftype() == "TEXT":
            mt.append(e.dxf.text)
        elif e.dxftype() == "MTEXT":
            mt.append(e.plain_text() if hasattr(e, "plain_text") else "")
    print("msp texts", len(mt))
    for t in mt[:20]:
        print("  ", repr(t)[:120])

    ps_texts: list[tuple[str, str]] = []
    for layout in doc.layouts:
        if layout.name.lower() == "model":
            continue
        for e in layout:
            if e.dxftype() == "TEXT":
                ps_texts.append((layout.name, e.dxf.text))
            elif e.dxftype() == "MTEXT":
                txt = e.plain_text() if hasattr(e, "plain_text") else ""
                ps_texts.append((layout.name, txt))
    print("paperspace texts", len(ps_texts))
    for layout, t in ps_texts[:12]:
        print("  ", layout, repr(t)[:100])

    bt = 0
    samples: list[tuple[str, str, str]] = []
    for b in doc.blocks:
        if b.name.startswith("*"):
            continue
        for e in b:
            if e.dxftype() in {"TEXT", "MTEXT", "ATTDEF"}:
                bt += 1
                if len(samples) < 15:
                    if e.dxftype() == "MTEXT":
                        txt = e.plain_text() if hasattr(e, "plain_text") else ""
                    else:
                        txt = e.dxf.text
                    samples.append((b.name, e.dxftype(), repr(txt)[:90]))
    print("block def texts/attdef", bt)
    for s in samples:
        print("  ", s)

    attrs = 0
    asamples: list[tuple[str, str, str]] = []
    for e in msp.query("INSERT"):
        for a in e.attribs:
            attrs += 1
            if len(asamples) < 20:
                asamples.append((e.dxf.name, a.dxf.tag, repr(a.dxf.text)[:70]))
    print("insert attribs", attrs)
    for s in asamples:
        print("  ", s)

    # layers
    layers = sorted({e.dxf.layer for e in msp})
    print("layers", len(layers))
    print(" ", layers[:40])


if __name__ == "__main__":
    root = Path(__file__).parent
    for name in ("rcc_reinforcement.dwg", "uk_sample.dwg"):
        analyze(root / name)
        print()
