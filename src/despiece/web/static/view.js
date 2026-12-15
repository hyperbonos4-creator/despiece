(() => {
  const params = new URLSearchParams(location.search);
  const sessionId = params.get("session") || params.get("id") || "";

  const els = {
    meta: document.getElementById("viewMeta"),
    canvas: document.getElementById("cadCanvas"),
    body: document.getElementById("schedBody"),
    filter: document.getElementById("filterMark"),
    orphansBox: document.getElementById("orphansBox"),
    discrepancyPanel: document.getElementById("discrepancyPanel"),
    factProject: document.getElementById("factProject"),
    factFile: document.getElementById("factFile"),
    factUnit: document.getElementById("factUnit"),
    factStatus: document.getElementById("factStatus"),
    factUnlinked: document.getElementById("factUnlinked"),
    factCad: document.getElementById("factCad"),
    unlinkedCount: document.getElementById("unlinkedCount"),
    cadUnassociated: document.getElementById("cadUnassociated"),
    workBanner: document.getElementById("workBanner"),
    detailDrawer: document.getElementById("detailDrawer"),
    detailTitle: document.getElementById("detailTitle"),
    detailBody: document.getElementById("detailBody"),
    btnDetailToggle: document.getElementById("btnDetailToggle"),
    tableScroll: document.querySelector(".table-scroll"),
    roBadge: document.getElementById("roBadge"),
    btnDraft: document.getElementById("btnDraft"),
    btnFit: document.getElementById("btnFit"),
    btnFitSel: document.getElementById("btnFitSel"),
    fitMode: document.getElementById("fitMode"),
    fitNote: document.getElementById("fitNote"),
    layerSelect: document.getElementById("layerSelect"),
    layerFilter: document.getElementById("layerFilter"),
    layerCount: document.getElementById("layerCount"),
    layerPresets: document.getElementById("layerPresets"),
    btnApplyLayers: document.getElementById("btnApplyLayers"),
    assocNote: document.getElementById("assocNote"),
    btnPlan: document.getElementById("btnPlan"),
    ambigBanner: document.getElementById("ambigBanner"),
    btnWindowZoom: document.getElementById("btnWindowZoom"),
    zoomRect: document.getElementById("zoomRect"),
    cursorCoords: document.getElementById("cursorCoords"),
    xrefNote: document.getElementById("xrefNote"),
    layerConfigs: document.getElementById("layerConfigs"),
    layerConfigName: document.getElementById("layerConfigName"),
    btnConfigSave: document.getElementById("btnConfigSave"),
    btnConfigApply: document.getElementById("btnConfigApply"),
    btnConfigDelete: document.getElementById("btnConfigDelete"),
    btnColorsReset: document.getElementById("btnColorsReset"),
    btnEmptyLayers: document.getElementById("btnEmptyLayers"),
    btnMeasure: document.getElementById("btnMeasure"),
    schedFilter: document.getElementById("schedFilter"),
    schedSort: document.getElementById("schedSort"),
    splitLayers: document.getElementById("splitLayers"),
    splitSchedule: document.getElementById("splitSchedule"),
    splitDetail: document.getElementById("splitDetail"),
    viewLayout: document.querySelector(".view-layout"),
    cadBody: document.querySelector(".cad-body"),
  };

  let model = null;
  let selectedLinkId = null;
  let pendingAmbiguity = null; // { marks, handle, x, y } mientras el ingeniero elige
  let fitViewBox = null;
  let camera = null; // { x, y, w, h } viewBox actual (pan/zoom)
  const lockedLayers = new Set(); // capas visibles pero no seleccionables
  const layerColors = {}; // capa → #rrggbb elegido por el ingeniero (solo en pantalla)
  let windowZoomOn = false;
  let zoomStart = null; // { x, y } en px de cliente mientras se arrastra el rectángulo
  let measureOn = false;
  let measureStart = null;

  async function api(path, opts) {
    const res = await fetch(path, opts);
    if (!res.ok) {
      const text = await res.text();
      let detail = text;
      try {
        detail = JSON.parse(text).detail || text;
      } catch (_) {}
      throw new Error(detail || res.statusText);
    }
    return res.json();
  }

  const LAYER_PRESETS = {
    all: () => true,
    arquitectura: (name) => /ARQ|MURO|PUERT|VENT|AMOB|PISO|ACH/i.test(name),
    estructura: (name) => /ESTR|COLUMN|VIGA|BEAM|WALL|COLUM|LOSA/i.test(name),
    cotas: (name) => /COTA|DIM|ACOT/i.test(name),
    textos: (name) => /TEXT|TXT|NOTA|ANOT/i.test(name),
    topografia: (name) => /TOPO|NIVEL|CURVA|TERREN|COORD/i.test(name),
  };

  function layerInputs() {
    if (!els.layerSelect) return [];
    return [...els.layerSelect.querySelectorAll("input[data-layer]")];
  }

  /** Siempre envía layers=… al aplicar; vacío = ocultar todas. */
  function layersQuery(force) {
    const inputs = layerInputs();
    if (!force && !inputs.length) return "";
    const selected = inputs.filter((input) => input.checked).map((input) => input.value);
    return `&layers=${encodeURIComponent(selected.join(","))}`;
  }

  function updateLayerCount() {
    if (!els.layerCount) return;
    const inputs = layerInputs();
    const on = inputs.filter((input) => input.checked).length;
    els.layerCount.textContent = inputs.length ? `${on} / ${inputs.length} capas` : "—";
  }

  function applyLayerSearch() {
    const query = (els.layerFilter?.value || "").trim().toLowerCase();
    els.layerSelect?.querySelectorAll(".layer-row").forEach((row) => {
      const name = (row.dataset.name || "").toLowerCase();
      row.hidden = Boolean(query) && !name.includes(query);
    });
  }

  function parseViewBox(vb) {
    if (!vb) return null;
    const p = String(vb).trim().split(/[\s,]+/).map(Number);
    if (p.length !== 4 || p.some((n) => Number.isNaN(n))) return null;
    return { x: p[0], y: p[1], w: p[2], h: p[3] };
  }

  function cameraToViewBox(cam) {
    return `${cam.x} ${cam.y} ${cam.w} ${cam.h}`;
  }

  function applyCamera() {
    const svg = els.canvas.querySelector("svg");
    if (!svg || !camera) return;
    svg.setAttribute("viewBox", cameraToViewBox(camera));
  }

  function barGlyph(row) {
    if (!window.DespieceBar) return "";
    return DespieceBar.shapeSvg(row.dims || {}, { labeled: false });
  }

  function conflictIds() {
    const items = model?.discrepancies?.items || [];
    return new Set(
      items.filter((item) => item.severity === "conflict").map((item) => item.link_id)
    );
  }

  function renderTable(rows) {
    const q = (els.filter.value || "").trim().toLowerCase();
    const mode = els.schedFilter?.value || "all";
    const conflicts = conflictIds();
    let filtered = !q
      ? rows.slice()
      : rows.filter((r) =>
          [r.mark, r.diameter, r.element, r.figure, r.link_id, r.origin_shape]
            .join(" ")
            .toLowerCase()
            .includes(q)
        );
    if (mode === "conflict") {
      filtered = filtered.filter((r) => conflicts.has(r.link_id || r.mark));
    } else if (mode === "orphan") {
      filtered = filtered.filter((r) => r.link_status !== "ok");
    }
    const sortKey = els.schedSort?.value || "mark";
    filtered.sort((a, b) =>
      String(a[sortKey] || "").localeCompare(String(b[sortKey] || ""), "es", {
        numeric: true,
      })
    );
    const ambigSet = new Set(pendingAmbiguity?.marks || []);
    els.body.innerHTML = filtered
      .map((r) => {
        const lid = r.link_id || r.mark;
        const sel = lid === selectedLinkId ? " selected" : "";
        const amb = ambigSet.has(lid) ? " ambiguous-candidate" : "";
        const linkOk = r.link_status === "ok";
        const linkCls = linkOk ? "link-ok" : "link-orphan";
        const linkLabel = linkOk ? "OK" : "SIN LINK";
        return `<tr data-link-id="${escapeAttr(lid)}" data-mark="${escapeAttr(r.mark)}" class="${sel}${amb}">
          <td class="col-sticky">${escapeHtml(r.mark)}</td>
          <td class="col-priority">${escapeHtml(r.diameter)}</td>
          <td class="col-priority ${linkCls}" title="${escapeAttr(String(r.link_status || ""))}">${linkLabel}</td>
          <td class="col-secondary fig-cell">${escapeHtml(String(r.figure))}${barGlyph(r)}</td>
          <td class="col-secondary">${r.cut_length_m}</td>
          <td class="col-secondary">${r.quantity}</td>
          <td class="col-secondary">${r.total_weight_kg}</td>
          <td class="col-secondary">${r.declared_weight_kg ?? "—"}</td>
          <td class="col-secondary">${escapeHtml(r.element || "")}</td>
        </tr>`;
      })
      .join("");
    els.body.querySelector("tr.selected")?.scrollIntoView({ block: "nearest" });
  }

  function isNarrow() {
    return window.matchMedia("(max-width: 900px)").matches;
  }

  function setDetailOpen(open) {
    if (!els.detailDrawer || !els.detailBody) return;
    if (!isNarrow()) {
      els.detailDrawer.classList.remove("is-collapsed");
      els.detailBody.hidden = false;
      els.btnDetailToggle?.setAttribute("aria-expanded", "true");
      return;
    }
    els.detailDrawer.classList.toggle("is-collapsed", !open);
    els.detailBody.hidden = !open;
    els.btnDetailToggle?.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function bindScrollHint(el) {
    if (!el) return;
    const sync = () => {
      const max = el.scrollWidth - el.clientWidth;
      const atEnd = max <= 4 || el.scrollLeft >= max - 4;
      el.classList.toggle("is-scrolled-end", atEnd);
    };
    el.addEventListener("scroll", sync, { passive: true });
    window.addEventListener("resize", sync);
    sync();
  }

  const STATUS_LABEL = {
    draft: "Borrador",
    reviewed: "Revisión",
    approved: "Aprobado",
    sent: "Enviado",
  };

  function fileBase(path) {
    if (!path) return "—";
    const parts = String(path).split(/[/\\]/);
    return parts[parts.length - 1] || "—";
  }

  function unlinkedMarkCount(source) {
    if (Number.isInteger(source?.association?.unlinked_marks)) {
      return source.association.unlinked_marks;
    }
    const fromTable = (source?.table || []).filter((row) => row.link_status !== "ok").length;
    if (source?.table) return fromTable;
    return (source?.orphans?.schedule || []).length;
  }

  function cadUnassociatedCount(source) {
    if (Number.isInteger(source?.association?.cad_unassociated)) {
      return source.association.cad_unassociated;
    }
    return (source?.orphans?.cad || []).length;
  }

  function syntheticNotice(source) {
    if (source?.notice?.title) return source.notice;
    const sch = source?.schedule || {};
    const blob = [sch.project_name, sch.project_code, sch.notes].filter(Boolean).join(" ");
    if (!/\bDEMO\b|NO\s+TORRE|NO\s+V[AÁ]LIDO|NO\s+FABRIC/i.test(blob)) return null;
    const aboutTower = /TORRE/i.test(blob);
    return {
      title: "NO VÁLIDO PARA FABRICACIÓN",
      detail: aboutTower
        ? "Cartilla de prueba. No es el acero de TORRE PARQUE ni autoriza corte."
        : "Cartilla de prueba. No autoriza corte ni sustituye un despiece de obra.",
    };
  }

  function setFact(node, value) {
    if (!node) return;
    node.textContent = value;
    node.title = value;
  }

  function renderWorkstation(source) {
    const sch = source?.schedule || {};
    const drawing = source?.drawing || {};
    setFact(els.factProject, sch.project_name || "—");
    setFact(els.factFile, fileBase(drawing.source_path));
    setFact(els.factUnit, drawing.units_hint || "—");
    setFact(els.factStatus, STATUS_LABEL[sch.status] || sch.status || "—");
    const unlinked = unlinkedMarkCount(source);
    const cadFree = cadUnassociatedCount(source);
    if (els.unlinkedCount) els.unlinkedCount.textContent = String(unlinked);
    if (els.cadUnassociated) els.cadUnassociated.textContent = String(cadFree);
    els.factUnlinked?.classList.toggle("is-alert", unlinked > 0);
    els.factUnlinked?.classList.toggle("is-clear", unlinked === 0);
    els.factCad?.classList.toggle("is-alert", cadFree > 0);
    els.factCad?.classList.toggle("is-clear", cadFree === 0);
    const notice = syntheticNotice(source);
    if (!els.workBanner) return;
    if (notice) {
      els.workBanner.hidden = false;
      els.workBanner.textContent = `${notice.title} — ${notice.detail}`;
    } else {
      els.workBanner.hidden = true;
      els.workBanner.textContent = "";
    }
  }

  const DISCREPANCY_LABELS = [
    ["unlinked_mark", "Marcas sin vincular"],
    ["cad_unassociated", "CAD sin asociar"],
    ["quantity", "Cantidades distintas"],
    ["diameter", "Diámetros incompatibles"],
    ["duplicate_link", "Asociaciones duplicadas"],
    ["pending_review", "Pendientes de revisión"],
    ["element_mismatch", "Elementos que no coinciden"],
    ["handle_missing", "Handles que ya no existen"],
  ];

  const DISCREPANCY_CONFLICT = new Set([
    "quantity",
    "diameter",
    "duplicate_link",
    "element_mismatch",
    "handle_missing",
  ]);

  function renderDiscrepancies(source) {
    const report = source?.discrepancies;
    const orphans = source?.orphans || {};
    const items = report?.items || [];
    const counts = report?.counts || {
      unlinked_mark: (orphans.schedule || []).length,
      cad_unassociated: (orphans.cad || []).length,
    };
    const panel = els.discrepancyPanel;
    if (!panel) return;
    const conflicts = Number.isInteger(report?.conflicts) ? report.conflicts : 0;
    const toReview = Number.isInteger(report?.to_review)
      ? report.to_review
      : (counts.unlinked_mark || 0) + (counts.cad_unassociated || 0);
    const summary =
      `<p class="disc-summary" id="discSummary" data-state="${conflicts ? "conflict" : toReview ? "review" : "clear"}">` +
      `<strong>${conflicts}</strong> conflictos CAD ↔ cartilla · ` +
      `<strong>${toReview}</strong> por revisar</p>` +
      `<p class="trace-legend">Un conflicto es un valor distinto. «Por revisar» es información o una decisión que falta.</p>`;
    panel.innerHTML = summary + DISCREPANCY_LABELS.map(([code, label]) => {
      const group = items.filter((item) => item.code === code);
      const count = Number.isInteger(counts[code]) ? counts[code] : group.length;
      let body;
      if (group.length) {
        body = group
          .map((item) => {
            const chip = item.link_id
              ? `<button type="button" class="link-chip" data-link-id="${escapeAttr(item.link_id)}">${escapeHtml(item.subject)}</button>`
              : `<strong>${escapeHtml(item.subject)}</strong>`;
            return `<li>${chip} <span>${escapeHtml(item.detail)}</span></li>`;
          })
          .join("");
      } else if (code === "pending_review" && report?.review_note) {
        body = `<li>${escapeHtml(report.review_note)}</li>`;
      } else if (!report && code !== "unlinked_mark" && code !== "cad_unassociated") {
        body = "<li>Sin informe de comparación.</li>";
      } else {
        body = "<li>Ninguna.</li>";
      }
      const kind = DISCREPANCY_CONFLICT.has(code) ? "conflict" : "review";
      const state = count > 0 ? kind : "clear";
      return `<section class="disc-group" data-code="${code}" data-state="${state}"><h2>${label} <span>${count}</span></h2><ul>${body}</ul></section>`;
    }).join("");
    const unlinked = counts.unlinked_mark || 0;
    const cadFree = counts.cad_unassociated || 0;
    if (els.assocNote) els.assocNote.hidden = !(unlinked > 0 && cadFree === 0);
  }

  function renderAmbiguity(selection) {
    if (!els.ambigBanner) return;
    const marks = selection?.marks || [];
    if (selection?.ambiguous && marks.length > 1) {
      pendingAmbiguity = {
        marks: [...marks],
        handle: selection.handle || null,
        x: null,
        y: null,
      };
      els.ambigBanner.hidden = false;
      els.ambigBanner.textContent =
        `Asociación ambigua: ${marks.length} filas candidatas ` +
        `(${marks.join(", ")}). Elija en la cartilla; no se fusionan.`;
    } else if (!pendingAmbiguity) {
      els.ambigBanner.hidden = true;
      els.ambigBanner.textContent = "";
    }
  }

  function clearAmbiguity() {
    pendingAmbiguity = null;
    if (els.ambigBanner) {
      els.ambigBanner.hidden = true;
      els.ambigBanner.textContent = "";
    }
  }

  function renderDetail(detail) {
    if (!detail) {
      els.detailTitle.textContent = "Detalle";
      if (pendingAmbiguity) {
        els.detailBody.textContent =
          "Selección ambigua: elija una fila candidata en la cartilla.";
        setDetailOpen(true);
      } else {
        els.detailBody.textContent = "Seleccione una marca o entidad.";
        if (isNarrow()) setDetailOpen(false);
        else setDetailOpen(true);
      }
      return;
    }
    const element = (detail.elements || []).join(", ") || "—";
    els.detailTitle.textContent = `Marca ${detail.mark} · ${element}`;
    const dims = detail.dims || {};
    const dimHtml = ["A", "B", "C", "D", "E", "F", "G", "H", "J", "K"]
      .map((key) => {
        const value = dims[key];
        return `<div class="kv"><span>${key}</span><strong>${value == null ? "—" : value}</strong></div>`;
      })
      .join("");
    const w = detail.weights || {};
    const linked = detail.link_status === "ok";
    const handles = (detail.cad_handles || []).join(", ") || "—";
    const places = (detail.locations_xy || [])
      .map((pt) => `${pt[0]}, ${pt[1]}`)
      .join(" · ") || "—";
    const drawing = window.DespieceBar
      ? DespieceBar.shapeSvg(dims, { labeled: true })
      : "";
    const caption = window.DespieceBar
      ? DespieceBar.caption(detail.figure, detail.origin_shape)
      : "";
    let weightRows = `<tr><td>Calculado</td><td>${w.calculated_kg ?? "—"} kg</td></tr>`;
    weightRows += `<tr><td>Declarado</td><td>${w.declared_kg ?? "—"} kg</td></tr>`;
    let weightNote = "Sin peso declarado no hay diferencia que mostrar.";
    if (w.calculated_kg != null && w.declared_kg != null) {
      const delta = Math.round((Number(w.declared_kg) - Number(w.calculated_kg)) * 100) / 100;
      weightRows += `<tr><td>Diferencia</td><td>${delta} kg</td></tr>`;
      weightNote =
        "La diferencia es declarado menos calculado. No se toma como conflicto del plano: el conflicto, si existe, está en los valores que el CAD declara.";
    }
    if (w.source_file_kg != null) {
      weightRows += `<tr><td>Archivo</td><td>${w.source_file_kg} kg</td></tr>`;
    }
    els.detailBody.innerHTML = `
      <section class="inspector-block">
        <div class="inspector-head">
          <h2>Marca ${escapeHtml(detail.mark)} · ${escapeHtml(element)}</h2>
          <strong class="link-state ${linked ? "is-on" : "is-off"}">${linked ? "Vinculada" : "Sin vínculo"}</strong>
        </div>
        ${drawing}
        ${caption ? `<p class="bar-caption">${escapeHtml(caption)}</p>` : ""}
        <div class="kv"><span>Diámetro</span><strong>${escapeHtml(detail.diameter)}</strong></div>
        <div class="kv"><span>Figura</span><strong>${escapeHtml(String(detail.figure))}</strong></div>
        <div class="kv"><span>Longitud de corte</span><strong>${detail.cut_length_m} m</strong></div>
        <div class="kv"><span>Cantidad</span><strong>${detail.quantity}</strong></div>
      </section>
      <section class="inspector-block">
        <h3>Dimensiones</h3>
        <div class="dim-row">${dimHtml}</div>
      </section>
      <section class="inspector-block">
        <h3>Pesos</h3>
        <table class="weight-table"><tbody>${weightRows}</tbody></table>
        <p class="weight-note">${escapeHtml(weightNote)}</p>
      </section>
      <section class="inspector-block">
        <h3>Procedencia</h3>
        <p class="bar-caption">${escapeHtml((detail.source_refs || []).join("; ") || detail.notes || "—")}</p>
        <details>
          <summary>Metadatos de origen</summary>
          <div class="kv"><span>link_id</span><strong>${escapeHtml(detail.link_id || "")}</strong></div>
          <div class="kv"><span>Handles</span><strong>${escapeHtml(handles)}</strong></div>
          <div class="kv"><span>Coordenadas</span><strong>${escapeHtml(places)}</strong></div>
        </details>
      </section>`;
    setDetailOpen(true);
  }

  const TRACE_LABEL = {
    ok: "Verificado",
    warn: "Revisar",
    conflict: "Conflicto",
    pending: "Pendiente",
    missing: "Sin dato",
    blocked: "Bloqueado",
  };

  /** Cadena plano → cartilla → control → aprobación → corte de la marca elegida. */
  function renderTrace(trace) {
    els.detailBody.querySelector("#traceBox")?.remove();
    if (!trace || !(trace.stages || []).length) return;
    const factLabel = {
      quantity: "Cantidad",
      diameter: "Diámetro",
      duplicate_link: "Vínculo duplicado",
      element_mismatch: "Elemento",
      handle_missing: "Handle ausente",
      unlinked_mark: "Marca sin vincular",
      cad_unassociated: "CAD sin asociar",
      pending_review: "Revisión pendiente",
    };
    const steps = trace.stages
      .map((stage) => {
        const facts = (stage.facts || [])
          .map(([k, v]) => `<div class="kv"><span>${escapeHtml(factLabel[k] || k)}</span><strong>${escapeHtml(v)}</strong></div>`)
          .join("");
        const more = facts ? `<details><summary>Detalle</summary>${facts}</details>` : "";
        return `<li class="trace-step" data-stage="${escapeAttr(stage.id)}" data-state="${escapeAttr(stage.state)}">
          <span class="trace-dot" aria-hidden="true"></span>
          <div class="trace-body">
            <strong>${escapeHtml(stage.title)}</strong>
            <span class="trace-state">${escapeHtml(TRACE_LABEL[stage.state] || stage.state)}</span>
            <p>${escapeHtml(stage.summary)}</p>${more}
          </div>
        </li>`;
      })
      .join("");
    const head = trace.complete
      ? "Cadena completa"
      : `Falta resolver: ${escapeHtml(trace.next)}`;
    els.detailBody.insertAdjacentHTML(
      "beforeend",
      `<section class="inspector-block trace" id="traceBox">
        <h3>Trazabilidad <span class="trace-head" data-complete="${trace.complete ? "1" : "0"}">${head}</span></h3>
        <p class="trace-legend">Conflicto: el plano y la cartilla declaran valores distintos. Por revisar: falta un dato o una decisión; no es una contradicción. El vínculo y la igualdad de valores son comprobaciones distintas.</p>
        <ol class="trace-steps">${steps}</ol>
        ${renderHistory(trace.history)}
      </section>`,
    );
  }

  const HISTORY_WHAT = {
    added: "aparece",
    changed: "cambia",
    unchanged: "sin cambios",
    removed: "desaparece",
  };

  /** Versiones de la marca: qué hizo cada versión de la cartilla con esta fila. */
  function renderHistory(history) {
    if (!history) return "";
    if (!(history.entries || []).length) {
      return `<div class="trace-history" id="traceHistory" data-state="none">
        <h4>Versiones de la marca</h4>
        <p class="hint">${escapeHtml(history.note || "Sin versiones registradas.")}</p>
      </div>`;
    }
    const items = history.entries
      .map((e) => {
        const diffs = (e.diffs || []).length
          ? `<ul class="hist-diffs">${e.diffs
              .map(
                ([field, before, after]) =>
                  `<li><code>${escapeHtml(field)}</code>: ${escapeHtml(before)} → ${escapeHtml(after)}</li>`,
              )
              .join("")}</ul>`
          : "";
        const when = String(e.at || "").slice(0, 16).replace("T", " ");
        return `<li class="hist-item" data-change="${escapeAttr(e.change)}">
          <strong>v${escapeHtml(e.version)}</strong> ${escapeHtml(e.label)}
          <span class="hist-what">${escapeHtml(HISTORY_WHAT[e.change] || e.change)}</span>
          <span class="hist-when">${escapeHtml(when)} · ${escapeHtml(e.status)}</span>${diffs}
        </li>`;
      })
      .join("");
    const head = history.changed ? "Hubo cambios" : "Sin cambios entre versiones";
    return `<div class="trace-history" id="traceHistory" data-state="${history.changed ? "changed" : "stable"}">
      <h4>Versiones de la marca <span class="hist-head">${head}</span></h4>
      <ol class="hist-list">${items}</ol>
    </div>`;
  }

  /**
   * `keepCamera`: al repintar por una selección se conserva el zoom y el
   * desplazamiento del ingeniero en vez de volver al encuadre inicial.
   */
  function paintSvg(svg, viewBox, { keepCamera = false } = {}) {
    const keep = keepCamera && camera ? { ...camera } : null;
    els.canvas.innerHTML = svg || "<p class='hint'>Sin geometría CAD en la sesión.</p>";
    const svgEl = els.canvas.querySelector("svg");
    if (svgEl && keep) {
      fitViewBox = viewBox || fitViewBox || svgEl.getAttribute("viewBox");
      camera = keep;
      svgEl.setAttribute("viewBox", cameraToViewBox(camera));
    } else if (svgEl && viewBox) {
      svgEl.setAttribute("viewBox", viewBox);
      fitViewBox = viewBox;
      camera = parseViewBox(viewBox);
    } else if (svgEl) {
      fitViewBox = svgEl.getAttribute("viewBox");
      camera = parseViewBox(fitViewBox);
    }
    els.canvas.querySelectorAll("[data-handle]").forEach((node) => {
      node.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const handle = node.getAttribute("data-handle");
        const cx = parseFloat(node.getAttribute("cx"));
        const cy = parseFloat(node.getAttribute("cy"));
        const payload = { handle };
        if (!Number.isNaN(cx) && !Number.isNaN(cy)) {
          payload.x = cx;
          payload.y = -cy;
        }
        if (handle) select(payload);
      });
    });
  }

  function applyHighlight(highlight) {
    if (!highlight) return;
    const handles = new Set(highlight.handles || []);
    els.canvas.querySelectorAll("[data-handle]").forEach((node) => {
      const h = node.getAttribute("data-handle");
      node.classList.toggle("highlight", handles.has(h));
    });
    els.canvas.querySelectorAll(".xy-marker").forEach((n) => n.remove());
    const svg =
      els.canvas.querySelector("svg g.modelspace") || els.canvas.querySelector("svg");
    if (svg && (highlight.points || []).length) {
      for (const pt of highlight.points) {
        const c = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        c.setAttribute("class", "xy-marker");
        c.setAttribute("cx", String(pt[0]));
        c.setAttribute("cy", String(-pt[1]));
        c.setAttribute("r", "10");
        c.setAttribute("fill", "#c45c26");
        svg.appendChild(c);
      }
    }
    updateFitSelButton();
  }

  /**
   * Política de selección: si hay ambigüedad, NO reconsultar con el primer link_id
   * (eso ocultaba el banner). El ingeniero debe elegir en la cartilla.
   */
  async function select({ mark = null, handle = null, x = null, y = null } = {}) {
    if (!sessionId) return;
    const body = { mark, handle };
    if (x != null && y != null) {
      body.x = x;
      body.y = y;
    }
    const data = await api(`/api/sessions/${sessionId}/selection`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

    const sel = data.selection || {};
    if (sel.ambiguous && (sel.marks || []).length > 1) {
      selectedLinkId = null;
      renderAmbiguity(sel);
      if (pendingAmbiguity && x != null && y != null) {
        pendingAmbiguity.x = x;
        pendingAmbiguity.y = y;
      }
      if (model?.table) renderTable(model.table);
      renderDetail(null);
      applyHighlight(data.highlight);
      // Refresco SVG con handle/xy (sin mark) para no forzar un candidato
      let q =
        `/api/sessions/${sessionId}/view-model?include_svg=true` + layersQuery(false);
      if (handle) q += `&handle=${encodeURIComponent(handle)}`;
      if (x != null && y != null) {
        q += `&x=${encodeURIComponent(x)}&y=${encodeURIComponent(y)}`;
      }
      const vm = await api(q);
      if (vm.svg) paintSvg(vm.svg, vm.view_box || vm.drawing?.view_box, { keepCamera: true });
      applyHighlight(vm.highlight || data.highlight);
      // Mantener banner aunque view-model también venga ambiguo
      renderAmbiguity({
        ambiguous: true,
        marks: sel.marks,
        handle: sel.handle || handle,
      });
      if (model?.table) renderTable(model.table);
      return;
    }

    // Elección inequívoca (o fila elegida en cartilla)
    clearAmbiguity();
    selectedLinkId = sel.link_id || mark || null;
    if (model?.table) renderTable(model.table);
    renderDetail(data.detail);
    applyHighlight(data.highlight);

    const key = selectedLinkId || handle;
    if (key || (x != null && y != null)) {
      let q =
        `/api/sessions/${sessionId}/view-model?include_svg=true` + layersQuery(false);
      if (selectedLinkId) q += `&mark=${encodeURIComponent(selectedLinkId)}`;
      else if (handle) q += `&handle=${encodeURIComponent(handle)}`;
      if (x != null && y != null) {
        q += `&x=${encodeURIComponent(x)}&y=${encodeURIComponent(y)}`;
      }
      const vm = await api(q);
      if (vm.svg) paintSvg(vm.svg, vm.view_box || vm.drawing?.view_box, { keepCamera: true });
      applyHighlight(vm.highlight);
      ensureSelectionVisible();
      renderDetail(vm.detail);
      renderTrace(vm.trace);
      if (vm.selection?.ambiguous) {
        renderAmbiguity(vm.selection);
      } else {
        clearAmbiguity();
      }
      if (vm.table) {
        model.table = vm.table;
        renderTable(vm.table);
      }
    }
  }

  async function reloadWithLayers() {
    // force: enviar layers= aunque la selección esté vacía (ocultar todas)
    let q =
      `/api/sessions/${sessionId}/view-model?include_svg=true` + layersQuery(true);
    if (selectedLinkId) q += `&mark=${encodeURIComponent(selectedLinkId)}`;
    model = await api(q);
    paintSvg(model.svg, model.view_box || model.drawing?.view_box);
    setFit(model.drawing?.fit);
    renderTable(model.table || []);
    renderDiscrepancies(model);
    renderWorkstation(model);
    applyHighlight(model.highlight);
    fillLayers(model.layers || [], false);
  }

  async function load() {
    if (!sessionId) {
      els.meta.hidden = false;
      els.meta.textContent = "Falta ?session=… — use despiece view <dxf>";
      return;
    }
    model = await api(`/api/sessions/${sessionId}/view-model`);
    els.meta.hidden = true;
    if (els.btnPlan) {
      els.btnPlan.href = `/corte?session=${encodeURIComponent(sessionId)}`;
    }
    renderWorkstation(model);
    renderXrefs(model);
    const ro = !!model.read_only;
    els.roBadge.hidden = !ro;
    els.btnDraft.hidden = !ro;
    selectedLinkId = model.selection?.link_id || null;
    paintSvg(model.svg, model.view_box || model.drawing?.view_box);
    setFit(model.drawing?.fit);
    renderTable(model.table || []);
    renderDiscrepancies(model);
    renderDetail(model.detail);
    renderTrace(model.trace);
    renderAmbiguity(model.selection);
    fillLayers(model.layers || [], true);
  }

  function fillLayers(layers, selectAllOn) {
    const prev = new Set(layerInputs().filter((input) => input.checked).map((input) => input.value));
    const had = layerInputs().length > 0;
    els.layerSelect.innerHTML = layers
      .map((layer) => {
        let on;
        if (selectAllOn) on = !!layer.on;
        else if (had) on = prev.has(layer.name);
        else on = !!layer.on;
        const color = layerColors[layer.name] || "#1a1a1a";
        const locked = lockedLayers.has(layer.name);
        return `<label class="layer-row" data-name="${escapeAttr(layer.name)}">
          <input type="checkbox" data-layer value="${escapeAttr(layer.name)}" ${on ? "checked" : ""} />
          <span class="layer-name">${escapeHtml(layer.name)}</span>
          <span class="layer-n">${layer.entity_count}</span>
          <input type="color" class="layer-color" data-color="${escapeAttr(layer.name)}" value="${color}" title="Color de la capa" aria-label="Color de ${escapeAttr(layer.name)}" />
          <input type="checkbox" class="layer-lock" data-lock="${escapeAttr(layer.name)}" ${locked ? "checked" : ""} title="Bloquear: se ve pero no se selecciona" aria-label="Bloquear ${escapeAttr(layer.name)}" />
          <button type="button" class="layer-iso" data-isolate="${escapeAttr(layer.name)}">Aislar</button>
        </label>`;
      })
      .join("");
    updateLayerCount();
    applyLayerSearch();
  }

  function escapeHtml(s) {
    return String(s)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }
  function escapeAttr(s) {
    return escapeHtml(s).replaceAll("'", "&#39;");
  }

  // ---------- Herramientas CAD: bloqueo y color de capas, configuraciones ----------
  function cssString(value) {
    return String(value).replaceAll("\\", "\\\\").replaceAll('"', '\\"');
  }

  /** Bloqueo y color son solo de pantalla: no tocan el plano ni la cartilla. */
  function applyLayerStyles() {
    let style = document.getElementById("layerOverrides");
    if (!style) {
      style = document.createElement("style");
      style.id = "layerOverrides";
      document.head.appendChild(style);
    }
    const rules = [];
    for (const name of lockedLayers) {
      rules.push(`svg .ent[data-layer="${cssString(name)}"]{pointer-events:none}`);
    }
    for (const [name, color] of Object.entries(layerColors)) {
      const sel = `svg .ent[data-layer="${cssString(name)}"]:not(.highlight)`;
      rules.push(`${sel}{stroke:${color}}`);
      rules.push(`${sel} .geom{stroke:${color}}`);
      rules.push(`${sel} .dim-text{fill:${color}}`);
      rules.push(`svg text.ent[data-layer="${cssString(name)}"]:not(.highlight){fill:${color};stroke:none}`);
      rules.push(
        `svg .ent.solid[data-layer="${cssString(name)}"]:not(.highlight),` +
          `svg .ent.hatch[data-layer="${cssString(name)}"]:not(.highlight){fill:${color};stroke:none}`,
      );
    }
    style.textContent = rules.join("\n");
  }

  const CONFIG_KEY = `despiece.layerConfigs.${sessionId || "sin-sesion"}`;
  let memoryConfigs = {};

  function readConfigs() {
    try {
      return JSON.parse(localStorage.getItem(CONFIG_KEY) || "{}") || {};
    } catch (_) {
      return memoryConfigs;
    }
  }

  function writeConfigs(all) {
    memoryConfigs = all;
    try {
      localStorage.setItem(CONFIG_KEY, JSON.stringify(all));
    } catch (_) {}
  }

  function refreshConfigSelect(selected) {
    if (!els.layerConfigs) return;
    const names = Object.keys(readConfigs()).sort();
    els.layerConfigs.innerHTML = names.length
      ? names.map((n) => `<option value="${escapeAttr(n)}">${escapeHtml(n)}</option>`).join("")
      : '<option value="">Sin configuraciones guardadas</option>';
    if (selected && names.includes(selected)) els.layerConfigs.value = selected;
  }

  function saveLayerConfig(rawName) {
    const name = String(rawName || "").trim().slice(0, 40);
    if (!name) return null;
    const inputs = layerInputs();
    const all = readConfigs();
    all[name] = {
      visible: inputs.filter((i) => i.checked).map((i) => i.value),
      locked: [...lockedLayers],
      colors: { ...layerColors },
    };
    writeConfigs(all);
    refreshConfigSelect(name);
    return name;
  }

  async function applyLayerConfig(name) {
    const cfg = readConfigs()[name];
    if (!cfg) return false;
    const visible = new Set(cfg.visible || []);
    layerInputs().forEach((input) => {
      input.checked = visible.has(input.value);
    });
    lockedLayers.clear();
    (cfg.locked || []).forEach((n) => lockedLayers.add(n));
    Object.keys(layerColors).forEach((k) => delete layerColors[k]);
    Object.assign(layerColors, cfg.colors || {});
    // El DOM de las filas cambia ya; el plano se recarga después con la visibilidad nueva.
    els.layerSelect?.querySelectorAll("input[data-lock]").forEach((box) => {
      box.checked = lockedLayers.has(box.getAttribute("data-lock"));
    });
    els.layerSelect?.querySelectorAll("input[data-color]").forEach((picker) => {
      picker.value = layerColors[picker.getAttribute("data-color")] || "#1a1a1a";
    });
    applyLayerStyles();
    updateLayerCount();
    await reloadWithLayers();
    return true;
  }

  function deleteLayerConfig(name) {
    const all = readConfigs();
    if (!(name in all)) return false;
    delete all[name];
    writeConfigs(all);
    refreshConfigSelect();
    return true;
  }

  els.btnConfigSave?.addEventListener("click", () => {
    const typed = els.layerConfigName?.value || "";
    const saved = saveLayerConfig(typed || els.layerConfigs?.value || "");
    if (saved && els.layerConfigName) els.layerConfigName.value = "";
  });
  els.btnConfigApply?.addEventListener("click", () => {
    const name = els.layerConfigs?.value;
    if (!name) return;
    applyLayerConfig(name).catch((err) => {
      els.meta.hidden = false;
      els.meta.textContent = `Error capas: ${err.message}`;
    });
  });
  els.btnConfigDelete?.addEventListener("click", () => {
    const name = els.layerConfigs?.value;
    if (name) deleteLayerConfig(name);
  });
  els.btnColorsReset?.addEventListener("click", () => {
    Object.keys(layerColors).forEach((k) => delete layerColors[k]);
    els.layerSelect?.querySelectorAll("input[data-color]").forEach((input) => {
      input.value = "#1a1a1a";
    });
    applyLayerStyles();
  });
  els.layerSelect?.addEventListener("change", (ev) => {
    const lock = ev.target.closest?.("input[data-lock]");
    if (!lock) return;
    const name = lock.getAttribute("data-lock");
    if (lock.checked) lockedLayers.add(name);
    else lockedLayers.delete(name);
    applyLayerStyles();
  });
  els.layerSelect?.addEventListener("input", (ev) => {
    const picker = ev.target.closest?.("input[data-color]");
    if (!picker) return;
    layerColors[picker.getAttribute("data-color")] = picker.value;
    applyLayerStyles();
  });
  refreshConfigSelect();

  function renderXrefs(source) {
    const xrefs = source?.drawing?.xrefs || [];
    if (!els.xrefNote) return;
    if (!xrefs.length) {
      els.xrefNote.hidden = true;
      els.xrefNote.textContent = "";
      return;
    }
    const names = xrefs.map((x) => x.name).join(", ");
    els.xrefNote.hidden = false;
    els.xrefNote.textContent =
      `Xrefs sin resolver: ${xrefs.length} (${names}). Su archivo externo no viaja con el plano; ` +
      "no se dibujan y se marcan con un círculo punteado.";
  }

  els.orphansBox?.addEventListener("click", (ev) => {
    const chip = ev.target.closest("[data-link-id]");
    if (!chip) return;
    select({ mark: chip.getAttribute("data-link-id") });
  });
  els.layerFilter?.addEventListener("input", applyLayerSearch);
  els.layerPresets?.addEventListener("click", (ev) => {
    const button = ev.target.closest("[data-preset]");
    if (!button) return;
    const match = LAYER_PRESETS[button.getAttribute("data-preset")] || LAYER_PRESETS.all;
    layerInputs().forEach((input) => {
      input.checked = match(input.value);
    });
    updateLayerCount();
  });
  els.layerSelect?.addEventListener("click", (ev) => {
    const button = ev.target.closest("[data-isolate]");
    if (!button) return;
    ev.preventDefault();
    const name = button.getAttribute("data-isolate");
    layerInputs().forEach((input) => {
      input.checked = input.value === name;
    });
    updateLayerCount();
    reloadWithLayers().catch((err) => {
      els.meta.hidden = false;
      els.meta.textContent = `Error capas: ${err.message}`;
    });
  });
  els.layerSelect?.addEventListener("change", updateLayerCount);

  els.body.addEventListener("click", (ev) => {
    const tr = ev.target.closest("tr[data-link-id]");
    if (!tr) return;
    const lid = tr.getAttribute("data-link-id");
    if (pendingAmbiguity && pendingAmbiguity.marks.includes(lid)) {
      clearAmbiguity();
    }
    select({ mark: lid });
  });
  els.filter.addEventListener("input", () => {
    if (model?.table) renderTable(model.table);
  });
  els.schedFilter?.addEventListener("change", () => {
    if (model?.table) renderTable(model.table);
  });
  els.schedSort?.addEventListener("change", () => {
    if (model?.table) renderTable(model.table);
  });
  els.btnEmptyLayers?.addEventListener("click", () => {
    els.layerSelect?.querySelectorAll(".layer-row").forEach((row) => {
      const count = Number(row.querySelector(".layer-n")?.textContent || 0);
      const input = row.querySelector("input[data-layer]");
      if (input && count === 0) input.checked = false;
    });
    updateLayerCount();
    reloadWithLayers().catch((err) => {
      els.meta.hidden = false;
      els.meta.textContent = `Error capas: ${err.message}`;
    });
  });
  if (els.btnDetailToggle) {
    els.btnDetailToggle.addEventListener("click", () => {
      const open = els.detailDrawer?.classList.contains("is-collapsed");
      setDetailOpen(!!open);
    });
  }
  bindScrollHint(els.tableScroll);
  window.addEventListener("resize", () => {
    if (!isNarrow()) setDetailOpen(true);
  });
  setDetailOpen(!isNarrow());

  // ---------- Encuadre: vista inicial, todo, capas visibles, zonas y selección ----------
  let fitInfo = null;

  function setFit(fit) {
    fitInfo = fit || null;
    const sel = els.fitMode;
    if (!sel) return;
    if (!fitInfo) {
      sel.innerHTML = "";
      sel.hidden = true;
      if (els.fitNote) els.fitNote.hidden = true;
      return;
    }
    sel.hidden = false;
    const options = [
      ["initial", fitInfo.initial === "visible" ? "Vista inicial" : "Vista inicial (zona principal)"],
      ["all", "Todo el plano"],
    ];
    if (fitInfo.layers_hidden && fitInfo.visible !== fitInfo.all) {
      options.push(["visible", "Capas visibles"]);
    }
    for (const zone of fitInfo.zones || []) {
      options.push([`zone:${zone.id}`, `${zone.label} · ${zone.entities} ent.`]);
    }
    sel.innerHTML = options
      .map(([value, label]) => `<option value="${escapeAttr(value)}">${escapeHtml(label)}</option>`)
      .join("");
    sel.value = "initial";
    if (els.fitNote) {
      els.fitNote.hidden = !fitInfo.note;
      els.fitNote.textContent = fitInfo.note || "";
    }
  }

  function boxForFitMode(mode) {
    if (fitInfo) {
      if (mode === "all") return fitInfo.all;
      if (mode === "visible") return fitInfo.visible;
      if (mode.startsWith("zone:")) {
        const zone = (fitInfo.zones || []).find((z) => `zone:${z.id}` === mode);
        if (zone) return zone.view_box;
      }
    }
    return fitViewBox || model?.view_box || model?.drawing?.view_box;
  }

  function applyFitMode() {
    if (!els.canvas.querySelector("svg")) return;
    const cam = parseViewBox(boxForFitMode(els.fitMode?.value || "initial"));
    if (!cam) return;
    camera = cam;
    applyCamera();
  }

  /** Caja de la selección en coordenadas del SVG, a partir de lo que está resaltado. */
  function selectionBox() {
    const nodes = [...els.canvas.querySelectorAll("svg .highlight, svg .xy-marker")];
    let box = null;
    for (const node of nodes) {
      const r = node.getBoundingClientRect();
      const a = svgPoint(r.left, r.top);
      const b = svgPoint(r.right, r.bottom);
      if (!a || !b) continue;
      const next = {
        minX: Math.min(a.x, b.x),
        minY: Math.min(a.y, b.y),
        maxX: Math.max(a.x, b.x),
        maxY: Math.max(a.y, b.y),
      };
      box = box
        ? {
            minX: Math.min(box.minX, next.minX),
            minY: Math.min(box.minY, next.minY),
            maxX: Math.max(box.maxX, next.maxX),
            maxY: Math.max(box.maxY, next.maxY),
          }
        : next;
    }
    return box;
  }

  function updateFitSelButton() {
    if (els.btnFitSel) els.btnFitSel.disabled = !selectionBox();
  }

  function fitSelection() {
    const box = selectionBox();
    const ref = parseViewBox(fitViewBox) || camera;
    if (!box || !camera || !ref) return;
    const aspect = camera.w / Math.max(camera.h, 1e-9);
    let w = Math.max((box.maxX - box.minX) * 3, ref.w * 0.04);
    let h = Math.max((box.maxY - box.minY) * 3, ref.w * 0.04 / aspect);
    if (w / h > aspect) h = w / aspect;
    else w = h * aspect;
    camera = {
      x: (box.minX + box.maxX) / 2 - w / 2,
      y: (box.minY + box.maxY) / 2 - h / 2,
      w,
      h,
    };
    applyCamera();
  }

  /** Tras seleccionar, si la marca quedó fuera de pantalla se acerca a ella. */
  function ensureSelectionVisible() {
    updateFitSelButton();
    const box = selectionBox();
    if (!box || !camera) return;
    const inside =
      box.minX >= camera.x &&
      box.maxX <= camera.x + camera.w &&
      box.minY >= camera.y &&
      box.maxY <= camera.y + camera.h;
    const span = Math.max(box.maxX - box.minX, box.maxY - box.minY, 1);
    const frame = Math.min(camera.w, camera.h);
    if (!inside || span < frame * 0.12) fitSelection();
  }

  els.btnFit.addEventListener("click", applyFitMode);
  els.fitMode?.addEventListener("change", applyFitMode);
  els.btnFitSel?.addEventListener("click", fitSelection);

  // Pan (arrastre) + zoom (rueda) sobre el SVG
  let dragging = false;
  let lastPtr = null;
  els.canvas.addEventListener("wheel", (ev) => {
    if (!camera) return;
    ev.preventDefault();
    const factor = ev.deltaY > 0 ? 1.12 : 1 / 1.12;
    const rect = els.canvas.getBoundingClientRect();
    const mx = (ev.clientX - rect.left) / Math.max(rect.width, 1);
    const my = (ev.clientY - rect.top) / Math.max(rect.height, 1);
    const cx = camera.x + camera.w * mx;
    const cy = camera.y + camera.h * my;
    camera.w *= factor;
    camera.h *= factor;
    camera.x = cx - camera.w * mx;
    camera.y = cy - camera.h * my;
    applyCamera();
  }, { passive: false });
  // ---------- Coordenadas del cursor y zoom por ventana ----------
  /** Punto del cursor en coordenadas del SVG (Y ya invertida respecto al dibujo). */
  function svgPoint(clientX, clientY) {
    const svg = els.canvas.querySelector("svg");
    const ctm = svg?.getScreenCTM?.();
    if (!svg || !ctm) return null;
    const pt = svg.createSVGPoint();
    pt.x = clientX;
    pt.y = clientY;
    const p = pt.matrixTransform(ctm.inverse());
    return { x: p.x, y: p.y };
  }

  function formatCoord(value) {
    const w = camera?.w || 1;
    const digits = w > 1000 ? 1 : w > 10 ? 2 : 3;
    return value.toFixed(digits);
  }

  function updateCursor(ev) {
    if (!els.cursorCoords) return;
    const p = svgPoint(ev.clientX, ev.clientY);
    if (!p) {
      els.cursorCoords.textContent = "X —  Y —";
      return;
    }
    const unit = model?.drawing?.units_hint;
    const suffix = unit && unit !== "unknown" && unit !== "unitless" ? ` ${unit}` : "";
    els.cursorCoords.textContent = `X ${formatCoord(p.x)}  Y ${formatCoord(-p.y)}${suffix}`;
  }

  function setWindowZoom(on) {
    windowZoomOn = !!on;
    els.btnWindowZoom?.classList.toggle("is-on", windowZoomOn);
    els.btnWindowZoom?.setAttribute("aria-pressed", String(windowZoomOn));
    els.canvas.classList.toggle("zoom-mode", windowZoomOn);
  }

  function cancelZoomRect() {
    zoomStart = null;
    if (els.zoomRect) els.zoomRect.hidden = true;
  }

  function drawZoomRect(ev) {
    if (!zoomStart || !els.zoomRect) return;
    const stage = els.zoomRect.parentElement.getBoundingClientRect();
    const x0 = Math.min(zoomStart.x, ev.clientX);
    const y0 = Math.min(zoomStart.y, ev.clientY);
    els.zoomRect.hidden = false;
    els.zoomRect.style.left = `${x0 - stage.left}px`;
    els.zoomRect.style.top = `${y0 - stage.top}px`;
    els.zoomRect.style.width = `${Math.abs(ev.clientX - zoomStart.x)}px`;
    els.zoomRect.style.height = `${Math.abs(ev.clientY - zoomStart.y)}px`;
  }

  /** Acerca la cámara a un rectángulo en px de cliente, con la proporción del lienzo. */
  function zoomToClientRect(a, b) {
    const p1 = svgPoint(a.x, a.y);
    const p2 = svgPoint(b.x, b.y);
    if (!p1 || !p2) return false;
    let x = Math.min(p1.x, p2.x);
    let y = Math.min(p1.y, p2.y);
    let w = Math.abs(p1.x - p2.x);
    let h = Math.abs(p1.y - p2.y);
    if (w <= 0 || h <= 0) return false;
    const box = els.canvas.getBoundingClientRect();
    const aspect = Math.max(box.width, 1) / Math.max(box.height, 1);
    if (w / h < aspect) {
      const nw = h * aspect;
      x -= (nw - w) / 2;
      w = nw;
    } else {
      const nh = w / aspect;
      y -= (nh - h) / 2;
      h = nh;
    }
    camera = { x, y, w, h };
    applyCamera();
    return true;
  }

  function setMeasure(on) {
    measureOn = !!on;
    measureStart = null;
    els.btnMeasure?.classList.toggle("is-on", measureOn);
    els.btnMeasure?.setAttribute("aria-pressed", String(measureOn));
    els.canvas.querySelectorAll(".measure-line").forEach((node) => node.remove());
  }

  function showMeasure(a, b) {
    const svg = els.canvas.querySelector("svg g.modelspace") || els.canvas.querySelector("svg");
    if (!svg) return;
    els.canvas.querySelectorAll(".measure-line").forEach((node) => node.remove());
    const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
    line.setAttribute("class", "measure-line");
    line.setAttribute("x1", String(a.x));
    line.setAttribute("y1", String(a.y));
    line.setAttribute("x2", String(b.x));
    line.setAttribute("y2", String(b.y));
    line.setAttribute("stroke", "#2f4f6f");
    line.setAttribute("stroke-width", "1.5");
    svg.appendChild(line);
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const length = Math.hypot(dx, dy);
    const unit = model?.drawing?.units_hint;
    const suffix = unit && unit !== "unknown" && unit !== "unitless" ? ` ${unit}` : " u";
    if (els.cursorCoords) {
      els.cursorCoords.textContent = `Distancia ${length.toFixed(3)}${suffix}`;
    }
  }

  function bindSplitter(handle, apply) {
    if (!handle) return;
    handle.addEventListener("pointerdown", (ev) => {
      ev.preventDefault();
      handle.setPointerCapture(ev.pointerId);
      const move = (e) => apply(e);
      const stop = () => handle.removeEventListener("pointermove", move);
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", stop, { once: true });
      handle.addEventListener("pointercancel", stop, { once: true });
    });
  }

  bindSplitter(els.splitSchedule, (ev) => {
    const rect = els.viewLayout?.getBoundingClientRect();
    if (!rect) return;
    const width = Math.max(280, Math.min(rect.width * 0.7, rect.right - ev.clientX));
    els.viewLayout.style.setProperty("--sched-width", `${Math.round(width)}px`);
  });
  bindSplitter(els.splitLayers, (ev) => {
    const rect = els.cadBody?.getBoundingClientRect();
    if (!rect) return;
    const width = Math.max(160, Math.min(rect.width * 0.55, ev.clientX - rect.left));
    els.cadBody.style.setProperty("--layer-width", `${Math.round(width)}px`);
  });
  bindSplitter(els.splitDetail, (ev) => {
    const top = els.detailDrawer?.getBoundingClientRect().top || ev.clientY;
    const height = Math.max(120, Math.min(window.innerHeight * 0.7, window.innerHeight - ev.clientY));
    if (els.detailDrawer) {
      els.detailDrawer.style.height = `${Math.round(height)}px`;
      setDetailOpen(true);
    }
    void top;
  });

  els.btnWindowZoom?.addEventListener("click", () => {
    setMeasure(false);
    setWindowZoom(!windowZoomOn);
  });
  els.btnMeasure?.addEventListener("click", () => {
    setWindowZoom(false);
    setMeasure(!measureOn);
  });
  window.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape") return;
    cancelZoomRect();
    setWindowZoom(false);
    setMeasure(false);
  });
  els.canvas.addEventListener("pointerleave", () => {
    if (els.cursorCoords) els.cursorCoords.textContent = "X —  Y —";
  });

  els.canvas.addEventListener("pointerdown", (ev) => {
    if (measureOn) {
      ev.preventDefault();
      const point = svgPoint(ev.clientX, ev.clientY);
      if (!point) return;
      if (!measureStart) {
        measureStart = point;
        if (els.cursorCoords) els.cursorCoords.textContent = "Segundo clic para la distancia";
      } else {
        showMeasure(measureStart, point);
        measureStart = null;
        setMeasure(false);
      }
      return;
    }
    if (windowZoomOn || ev.shiftKey) {
      ev.preventDefault();
      zoomStart = { x: ev.clientX, y: ev.clientY };
      els.canvas.setPointerCapture?.(ev.pointerId);
      return;
    }
    if (ev.target.closest("[data-handle]")) return;
    dragging = true;
    lastPtr = { x: ev.clientX, y: ev.clientY };
    els.canvas.setPointerCapture?.(ev.pointerId);
  });
  els.canvas.addEventListener("pointermove", (ev) => {
    updateCursor(ev);
    if (zoomStart) {
      drawZoomRect(ev);
      return;
    }
    if (!dragging || !camera || !lastPtr) return;
    const svg = els.canvas.querySelector("svg");
    if (!svg) return;
    const rect = els.canvas.getBoundingClientRect();
    const dx = ((ev.clientX - lastPtr.x) / Math.max(rect.width, 1)) * camera.w;
    const dy = ((ev.clientY - lastPtr.y) / Math.max(rect.height, 1)) * camera.h;
    camera.x -= dx;
    camera.y -= dy;
    lastPtr = { x: ev.clientX, y: ev.clientY };
    applyCamera();
  });
  els.canvas.addEventListener("pointerup", (ev) => {
    if (zoomStart) {
      const start = zoomStart;
      cancelZoomRect();
      const moved = Math.abs(ev.clientX - start.x) > 5 && Math.abs(ev.clientY - start.y) > 5;
      if (moved) zoomToClientRect(start, { x: ev.clientX, y: ev.clientY });
      setWindowZoom(false);
    }
    dragging = false;
    lastPtr = null;
  });
  els.canvas.addEventListener("pointercancel", () => {
    cancelZoomRect();
    dragging = false;
    lastPtr = null;
  });

  if (els.btnApplyLayers) {
    els.btnApplyLayers.addEventListener("click", () => {
      reloadWithLayers().catch((err) => {
        els.meta.textContent = `Error capas: ${err.message}`;
      });
    });
  }
  els.btnDraft.addEventListener("click", async () => {
    if (!sessionId) return;
    await api(`/api/sessions/${sessionId}/draft-revision`, { method: "POST" });
    location.reload();
  });

  load().catch((err) => {
    els.meta.textContent = `Error: ${err.message}`;
  });
})();
