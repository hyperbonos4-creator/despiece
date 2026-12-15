(() => {
  const state = {
    sessionId: null,
    data: null,
  };

  const els = {
    form: document.getElementById("uploadForm"),
    fileInput: document.getElementById("fileInput"),
    fileLabel: document.getElementById("fileLabel"),
    dropZone: document.getElementById("dropZone"),
    projectName: document.getElementById("projectName"),
    reviewer: document.getElementById("reviewer"),
    statusMsg: document.getElementById("statusMsg"),
    sessionMeta: document.getElementById("sessionMeta"),
    proposalsBody: document.getElementById("proposalsBody"),
    cartillaBody: document.getElementById("cartillaBody"),
    stageHint: document.getElementById("stageHint"),
    identityNotice: document.getElementById("identityNotice"),
    cartillaHint: document.getElementById("cartillaHint"),
    btnAcceptSafe: document.getElementById("btnAcceptSafe"),
    btnAcceptAll: document.getElementById("btnAcceptAll"),
    btnApply: document.getElementById("btnApply"),
    btnInterpret: document.getElementById("btnInterpret"),
    downloads: document.getElementById("downloads"),
    dlPropuesta: document.getElementById("dlPropuesta"),
    dlAprobada: document.getElementById("dlAprobada"),
    dlProveedor: document.getElementById("dlProveedor"),
    openViewer: document.getElementById("openViewer"),
    statsPanel: document.getElementById("statsPanel"),
    statElements: document.getElementById("statElements"),
    statBars: document.getElementById("statBars"),
    statWeight: document.getElementById("statWeight"),
    bbsForm: document.getElementById("bbsForm"),
    bbsInput: document.getElementById("bbsInput"),
    bbsLabel: document.getElementById("bbsLabel"),
    geometryBox: document.getElementById("geometryBox"),
    geomMark: document.getElementById("geomMark"),
    geomReason: document.getElementById("geomReason"),
    btnResolve: document.getElementById("btnResolve"),
    btnApproveBbs: document.getElementById("btnApproveBbs"),
    btnPlan: document.getElementById("btnPlan"),
  };

  els.fileInput.addEventListener("change", () => {
    const file = els.fileInput.files?.[0];
    els.fileLabel.textContent = file ? file.name : "Soltar DXF o elegir archivo";
  });

  ["dragenter", "dragover"].forEach((evt) => {
    els.dropZone.addEventListener(evt, (e) => {
      e.preventDefault();
      els.dropZone.classList.add("drag");
    });
  });
  ["dragleave", "drop"].forEach((evt) => {
    els.dropZone.addEventListener(evt, (e) => {
      e.preventDefault();
      els.dropZone.classList.remove("drag");
    });
  });
  els.dropZone.addEventListener("drop", (e) => {
    const file = e.dataTransfer?.files?.[0];
    if (!file) return;
    els.fileInput.files = e.dataTransfer.files;
    els.fileLabel.textContent = file.name;
  });

  els.form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = els.fileInput.files?.[0];
    if (!file) {
      setStatus("Seleccione un archivo DXF.", true);
      return;
    }

    const body = new FormData();
    body.append("file", file);
    body.append("project_name", els.projectName.value.trim());

    setBusy(true);
    setStatus("Interpretando plano…");
    try {
      const res = await fetch("/api/sessions", { method: "POST", body });
      const raw = await res.text();
      let data = {};
      try {
        data = raw ? JSON.parse(raw) : {};
      } catch {
        throw new Error(raw.slice(0, 240));
      }
      if (!res.ok) throw new Error(formatDetail(data.detail) || "Error al interpretar");
      state.sessionId = data.id;
      state.data = data;
      render(data);
      setStatus("Propuesta lista para revisión.", false);
    } catch (err) {
      setStatus(err.message || String(err), true);
    } finally {
      setBusy(false);
    }
  });

  els.btnAcceptSafe.addEventListener("click", () => acceptAll(false));
  els.btnAcceptAll.addEventListener("click", () => {
    const ok = window.confirm(
      "Va a confirmar también elementos con supuestos (recubrimiento, ganchos, etc.). ¿Continuar?"
    );
    if (ok) acceptAll(true);
  });

  async function acceptAll(acknowledgeAssumptions) {
    if (!state.sessionId) return;
    setBusy(true);
    try {
      const q = acknowledgeAssumptions ? "?acknowledge_assumptions=true" : "";
      const res = await fetch(`/api/sessions/${state.sessionId}/accept-all${q}`, {
        method: "POST",
      });
      const data = await res.json();
      if (!res.ok) throw new Error(formatDetail(data.detail) || "No se pudo aceptar");
      state.data = data;
      render(data);
      const skipped = data.accept_all_skipped || [];
      if (skipped.length) {
        setStatus(
          `Aceptados los seguros. Pendientes de confirmación: ${skipped.join(", ")}`
        );
      } else {
        setStatus(
          acknowledgeAssumptions
            ? "Todos confirmados (incluye supuestos)."
            : "Elementos sin supuestos aceptados."
        );
      }
    } catch (err) {
      setStatus(err.message || String(err), true);
    } finally {
      setBusy(false);
    }
  }

  els.btnApply.addEventListener("click", async () => {
    if (!state.sessionId) return;
    try {
      await persistReview();
    } catch (err) {
      setStatus(err.message || String(err), true);
      return;
    }

    setBusy(true);
    setStatus("Generando cartilla aprobada y pedido…");
    try {
      let data = await postApply(false);
      if (data._conflict && data.requires_acknowledge_warnings) {
        const n = (data.warnings || []).length;
        const ok = window.confirm(
          `La verificación tiene ${n} advertencia(s). ` +
            "Debe reconocerlas explícitamente para aprobar el pedido. ¿Continuar?"
        );
        if (!ok) {
          setStatus("Aprobación cancelada: WARNING no reconocidas.", true);
          return;
        }
        data = await postApply(true);
      }
      if (data._error) throw new Error(data._error);
      state.data = data;
      render(data);
      setStatus("Pedido generado. Descargue los archivos.");
    } catch (err) {
      setStatus(err.message || String(err), true);
    } finally {
      setBusy(false);
    }
  });

  async function postApply(acknowledgeWarnings) {
    const body = new FormData();
    body.append("reviewed_by", els.reviewer.value.trim());
    if (acknowledgeWarnings) body.append("acknowledge_warnings", "true");
    const res = await fetch(`/api/sessions/${state.sessionId}/apply`, {
      method: "POST",
      body,
    });
    const data = await res.json();
    if (res.status === 409 && data.detail && typeof data.detail === "object") {
      const code = data.detail.code || "";
      if (code === "RECONCILIATION_UNRESOLVED" || code === "RECONCILIATION_TAMPERED") {
        const pending = (data.detail.pending_specs || [])
          .map((item) => `${item.element_id || ""} ${item.mark || ""}`.trim())
          .filter(Boolean);
        const listed = pending.length ? ` Pendientes: ${pending.join(", ")}.` : "";
        return {
          _error: `${data.detail.message || "Conciliación pendiente."}${listed}`,
        };
      }
      return {
        _conflict: true,
        requires_acknowledge_warnings: Boolean(data.detail.requires_acknowledge_warnings),
        warnings: data.detail.warnings || [],
        blocked: data.detail.blocked || [],
        message: data.detail.message || "Verificación no elegible",
        _error: data.detail.blocked?.length
          ? data.detail.message || "Hay bloqueos de verificación"
          : null,
      };
    }
    if (!res.ok) {
      const detail = data.detail;
      const msg =
        typeof detail === "string"
          ? detail
          : detail?.message || formatDetail(detail) || "No se pudo generar el pedido";
      throw new Error(msg);
    }
    return data;
  }

  async function persistReview() {
    if (!state.sessionId || !state.data) return;
    const byId = Object.fromEntries(
      (state.data.proposals || []).map((p) => [p.proposal_id, p])
    );
    const decisions = [...els.proposalsBody.querySelectorAll("select.status-select")].map(
      (sel) => {
        const prev = byId[sel.dataset.proposalId] || {};
        const status = sel.value;
        const ack =
          status === "accepted"
            ? Boolean(prev.acknowledge_assumptions)
            : false;
        return {
          proposal_id: sel.dataset.proposalId,
          element_id: sel.dataset.elementId,
          status,
          reviewer_note: "",
          acknowledge_assumptions: ack,
        };
      }
    );
    const res = await fetch(`/api/sessions/${state.sessionId}/review`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        reviewed_by: els.reviewer.value.trim(),
        decisions,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(formatDetail(data.detail) || "No se pudo guardar la revisión");
    state.data = data;
  }

  function render(data) {
    els.sessionMeta.textContent = `${data.project_name} · ${data.id}`;
    els.stageHint.textContent = `${data.source_filename} · ${data.proposals.length} elementos`;
    if (els.identityNotice) {
      const pendingIdentity = data.identity_status && data.identity_status !== "resolved";
      els.identityNotice.hidden = !pendingIdentity;
      els.identityNotice.textContent = pendingIdentity
        ? (data.identity_notes || []).join(" ")
        : "";
    }
    els.cartillaHint.textContent = data.has_approved
      ? "Cartilla aprobada lista para proveedor"
      : "Cartilla propuesta (borrador)";

    els.statsPanel.hidden = false;
    els.statElements.textContent = String(data.proposals.length);
    els.statBars.textContent = String(data.totals.bars);
    els.statWeight.textContent = `${data.totals.weight_kg} kg`;

    els.btnAcceptSafe.disabled = false;
    els.btnAcceptAll.disabled = false;
    els.btnApply.disabled = false;

    renderProposals(data.proposals || []);
    renderCartilla(data.cartilla_rows || []);
    renderDownloads(data);
    const reviews = data.geometry_reviews || [];
    if (els.geometryBox) {
      els.geometryBox.hidden = reviews.length === 0;
      if (reviews.length && els.geomMark && !els.geomMark.value) {
        els.geomMark.value = reviews[0].mark;
      }
    }
    const imported = data.origin_type === "IMPORTED_BBS";
    if (els.btnApproveBbs) els.btnApproveBbs.hidden = !imported || data.has_approved;
    if (els.btnPlan) els.btnPlan.hidden = !data.has_approved;
  }

  function renderProposals(proposals) {
    if (!proposals.length) {
      els.proposalsBody.innerHTML = `<tr class="empty"><td colspan="7">Sin propuestas</td></tr>`;
      return;
    }
    els.proposalsBody.innerHTML = proposals
      .map((p) => {
        const conf = p.confidence || "medium";
        const review = p.needs_review ? "OBLIGATORIA" : "ok";
        const warns = (p.warnings || []).map((w) => w.message).join(" | ");
        return `
        <tr>
          <td class="col-sticky"><strong>${escapeHtml(p.element_id)}</strong><br><span class="hint">${escapeHtml(
            p.proposal_id || ""
          )}</span></td>
          <td class="col-priority">
            <select class="status-select ${escapeHtml(p.status)}" data-proposal-id="${escapeHtml(
              p.proposal_id || ""
            )}" data-element-id="${escapeHtml(p.element_id)}">
              ${option("pending", p.status)}
              ${option("accepted", p.status)}
              ${option("rejected", p.status)}
              ${option("corrected", p.status)}
            </select>
          </td>
          <td class="col-priority source" title="${escapeHtml(warns || p.source_text)}">${escapeHtml(
            truncate(warns || p.source_text, 72)
          )}</td>
          <td class="col-secondary">${escapeHtml(p.element_type)}</td>
          <td class="col-secondary"><span class="badge ${escapeHtml(conf)}">${escapeHtml(conf)}</span></td>
          <td class="col-secondary">${p.bar_count}</td>
          <td class="col-secondary"><span class="badge ${p.needs_review ? "low" : "high"}">${review}</span></td>
        </tr>`;
      })
      .join("");

    els.proposalsBody.querySelectorAll("select.status-select").forEach((sel) => {
      sel.addEventListener("change", () => {
        sel.className = `status-select ${sel.value}`;
      });
    });
  }

  function renderCartilla(rows) {
    if (!rows.length) {
      els.cartillaBody.innerHTML = `<tr class="empty"><td colspan="7">Sin cartilla</td></tr>`;
      return;
    }
    els.cartillaBody.innerHTML = rows
      .map(
        (r) => `
      <tr>
        <td class="col-sticky">${escapeHtml(r.mark)}</td>
        <td class="col-priority">${escapeHtml(r.diameter)}</td>
        <td class="col-priority">${r.quantity}</td>
        <td class="col-priority">${Number(r.total_weight_kg).toFixed(2)}</td>
        <td class="col-secondary">${escapeHtml(String(r.figure))}</td>
        <td class="col-secondary">${Number(r.cut_length_m).toFixed(3)}</td>
        <td class="col-secondary">${escapeHtml(r.elements || "")}</td>
      </tr>`
      )
      .join("");
  }

  function renderDownloads(data) {
    const id = data.id;
    const hasProp = Boolean(data.files?.propuesta_xlsx);
    const hasApr = Boolean(data.files?.aprobada_xlsx);
    const hasProv = Boolean(data.files?.proveedor_xlsx);

    els.downloads.hidden = !(hasProp || hasApr || hasProv);
    els.dlPropuesta.href = hasProp ? `/api/sessions/${id}/download/propuesta` : "#";
    els.dlPropuesta.style.display = hasProp ? "" : "none";
    els.dlAprobada.href = hasApr ? `/api/sessions/${id}/download/aprobada` : "#";
    els.dlAprobada.style.display = hasApr ? "" : "none";
    els.dlProveedor.href = hasProv ? `/api/sessions/${id}/download/proveedor` : "#";
    els.dlProveedor.style.display = hasProv ? "" : "none";
    if (els.openViewer && id) {
      els.openViewer.hidden = false;
      els.openViewer.href = `/view?session=${encodeURIComponent(id)}`;
    }
  }

  function option(value, current) {
    return `<option value="${value}" ${value === current ? "selected" : ""}>${value}</option>`;
  }

  function setStatus(msg, isError = false) {
    els.statusMsg.textContent = msg;
    els.statusMsg.className = `status ${isError ? "error" : "ok"}`;
  }

  function setBusy(busy) {
    els.btnInterpret.disabled = busy;
    els.btnAcceptSafe.disabled = busy || !state.sessionId;
    els.btnAcceptAll.disabled = busy || !state.sessionId;
    els.btnApply.disabled = busy || !state.sessionId;
  }

  if (els.bbsInput) {
    els.bbsInput.addEventListener("change", () => {
      const file = els.bbsInput.files?.[0];
      els.bbsLabel.textContent = file ? file.name : "Soltar cartilla o elegir archivo";
    });
  }

  if (els.bbsForm) {
    els.bbsForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const file = els.bbsInput.files?.[0];
      if (!file) {
        setStatus("Seleccione una cartilla.", true);
        return;
      }
      const body = new FormData();
      body.append("file", file);
      body.append("project_name", els.projectName.value.trim());
      setBusy(true);
      setStatus("Cargando cartilla…");
      try {
        const res = await fetch("/api/sessions/import-bbs", { method: "POST", body });
        const data = await res.json();
        if (!res.ok) throw new Error(formatDetail(data.detail) || "No se pudo cargar la cartilla");
        state.sessionId = data.id;
        state.data = data;
        render(data);
        const pending = (data.geometry_reviews || []).map((item) => item.mark);
        setStatus(
          pending.length
            ? `Cartilla cargada. REVIEW_REQUIRED en ${pending.join(", ")}. Acepte la longitud de corte; no se inventan tramos.`
            : "Cartilla cargada. Puede aprobarla.",
          false
        );
      } catch (err) {
        setStatus(err.message || String(err), true);
      } finally {
        setBusy(false);
      }
    });
  }

  if (els.btnResolve) {
    els.btnResolve.addEventListener("click", async () => {
      if (!state.sessionId) return;
      const res = await fetch(`/api/sessions/${state.sessionId}/resolve-geometry`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mark: els.geomMark.value.trim(),
          reviewer: els.reviewer.value.trim(),
          reason: els.geomReason.value.trim(),
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setStatus(formatDetail(data.detail) || "No se registró la resolución", true);
        return;
      }
      state.data = data;
      if (els.geomMark) els.geomMark.value = "";
      render(data);
      setStatus("Resolución registrada. La figura sigue sin los tramos que la cartilla no trae.");
    });
  }

  if (els.btnApproveBbs) {
    els.btnApproveBbs.addEventListener("click", async () => {
      if (!state.sessionId) return;
      const body = new FormData();
      body.append("reviewed_by", els.reviewer.value.trim());
      body.append("acknowledge_warnings", "true");
      const res = await fetch(`/api/sessions/${state.sessionId}/approve-bbs`, { method: "POST", body });
      const data = await res.json();
      if (!res.ok) {
        setStatus(formatDetail(data.detail) || "Aprobación bloqueada", true);
        return;
      }
      state.data = data;
      render(data);
      setStatus("Cartilla BBS sellada. Puede generar el plan de corte.");
    });
  }

  if (els.btnPlan) {
    els.btnPlan.addEventListener("click", async () => {
      if (!state.sessionId) return;
      const res = await fetch(`/api/sessions/${state.sessionId}/plan-corte`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        setStatus(formatDetail(data.detail) || "Plan de corte rechazado", true);
        return;
      }
      state.data = data;
      render(data);
      setStatus("Plan de corte guardado en la sesión.");
      window.location.href = `/corte?session=${encodeURIComponent(state.sessionId)}`;
    });
  }

  function formatDetail(detail) {
    if (!detail) return "";
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
    if (typeof detail === "object") {
      const head = detail.message || detail.code || "";
      const where = [detail.element_id, detail.source_text].filter(Boolean).join(" — ");
      return where ? `${head} (${where})` : head || JSON.stringify(detail);
    }
    return String(detail);
  }

  function truncate(text, n) {
    if (!text) return "";
    return text.length > n ? `${text.slice(0, n)}…` : text;
  }

  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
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

  document.querySelectorAll(".table-wrap[data-scroll-hint]").forEach(bindScrollHint);
})();
