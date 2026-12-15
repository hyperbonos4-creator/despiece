/* Esquema de los tramos nominados. No es el plano de doblado de la norma. */
(function (global) {
  const ORDER = ["A", "B", "C", "D", "E", "F", "G", "H", "J", "K"];

  function legsOf(dims) {
    if (!dims) return [];
    return ORDER.filter((key) => Number(dims[key]) > 0).map((key) => ({
      key,
      value: Number(dims[key]),
    }));
  }

  function fold(legs) {
    let x = 0;
    let y = 0;
    const points = [{ x: 0, y: 0 }];
    legs.forEach((leg, index) => {
      const sign = Math.floor(index / 2) % 2 === 0 ? 1 : -1;
      if (index % 2 === 0) x += sign * leg.value;
      else y += sign * leg.value;
      points.push({ x, y, label: leg.key, x0: points[points.length - 1].x, y0: points[points.length - 1].y });
    });
    return points;
  }

  function shapeSvg(dims, options) {
    const labeled = Boolean(options && options.labeled);
    const width = labeled ? 320 : 68;
    const height = labeled ? 128 : 22;
    const legs = legsOf(dims);
    if (!legs.length) return "";
    const points = fold(legs);
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    points.forEach((point) => {
      minX = Math.min(minX, point.x);
      minY = Math.min(minY, point.y);
      maxX = Math.max(maxX, point.x);
      maxY = Math.max(maxY, point.y);
    });
    const spanX = Math.max(maxX - minX, 1e-6);
    const spanY = Math.max(maxY - minY, 1e-6);
    const pad = labeled ? 16 : 2;
    const scale = Math.min((width - pad * 2) / spanX, (height - pad * 2) / spanY);
    const offsetX = pad + ((width - pad * 2) - spanX * scale) / 2;
    const offsetY = pad + ((height - pad * 2) - spanY * scale) / 2;
    const tx = (value) => offsetX + (value - minX) * scale;
    const ty = (value) => offsetY + (maxY - value) * scale;
    const commands = points
      .map((point, index) => `${index === 0 ? "M" : "L"} ${tx(point.x).toFixed(1)} ${ty(point.y).toFixed(1)}`)
      .join(" ");
    const labels = labeled
      ? points
          .filter((point) => point.label)
          .map((point) => {
            const mx = ((point.x0 + point.x) / 2);
            const my = ((point.y0 + point.y) / 2);
            return `<text x="${tx(mx).toFixed(1)}" y="${(ty(my) - 4).toFixed(1)}">${point.label}</text>`;
          })
          .join("")
      : "";
    const cssClass = labeled ? "bar-drawing" : "bar-glyph";
    return `<svg class="${cssClass}" viewBox="0 0 ${width} ${height}" role="img" aria-label="Esquema de tramos nominados">
      <path d="${commands}" />${labels}</svg>`;
  }

  function caption(figure, origin) {
    const code = String(figure || "").trim();
    const source = String(origin || "").trim();
    if ((source === "00" || source === "0") && (code === "01" || code === "1")) {
      return "Origen 00, barra cortada. El 01 es la recta del catálogo, no una longitud de stock.";
    }
    if (source && source !== code) return `Origen ${source}. Catálogo ${code}.`;
    return code ? `Figura ${code}. Esquema de tramos, no el plano de doblado.` : "";
  }

  global.DespieceBar = { shapeSvg, caption, legsOf };
})(window);
