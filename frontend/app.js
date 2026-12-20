/* Main frontend controller for OptiCore Compiler Optimization Toolkit */
(function () {
  const esc = window.DiffViewer.escapeHtml;

  const state = {
    language: "c_like",
    optLevel: "O3",
    passes: [],
    presets: {},
    selectedPasses: new Set(),
    samples: [],
    lastResult: null,
    diffMode: "split",
    cfgMode: "after",
    cfgZoom: 1.0,
    inspectMode: "tokens",
    allExpanded: false,
    useClientEngine: false,
    editingSnapshotId: null,
  };

  // DOM helpers
  const $ = (id) => document.getElementById(id);
  const codeEditor = $("codeEditor");
  const editorGutter = $("editorGutter");
  const sampleSelect = $("sampleSelect");
  const passesList = $("passesList");

  let toastTimer = null;
  function showToast(msg) {
    const t = $("toast");
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("show"), 2400);
  }

  function setStatus(online, text) {
    const pill = $("serverStatus");
    pill.textContent = text || (online ? "Connected" : "Offline");
    pill.classList.toggle("offline", !online);
  }

  function updateEditorGutter(diagnostics = []) {
    const lines = codeEditor.value.split("\n").length;
    const byLine = new Map();
    const rank = { error: 3, warning: 2, info: 1 };
    for (const d of diagnostics) {
      const prev = byLine.get(d.line);
      if (!prev || (rank[d.severity] || 0) > (rank[prev] || 0)) {
        byLine.set(d.line, d.severity);
      }
    }

    const html = [];
    for (let i = 1; i <= lines; i++) {
      const sev = byLine.get(i);
      const cls = sev === "error" ? "has-error" : sev === "warning" ? "has-warning" : "";
      const dot = sev ? `<span class="gutter-dot ${sev}"></span>` : "";
      html.push(`<div class="gutter-line ${cls}">${dot}<span>${i}</span></div>`);
    }
    editorGutter.innerHTML = html.join("");
    editorGutter.scrollTop = codeEditor.scrollTop;
  }

  function updateCaretInfo() {
    const before = codeEditor.value.slice(0, codeEditor.selectionStart);
    const lines = before.split("\n");
    const ln = lines.length;
    const col = lines[lines.length - 1].length + 1;
    $("caretInfo").textContent = `Ln ${ln}, Col ${col}`;
  }

  function jumpToLine(lineNo) {
    const lines = codeEditor.value.split("\n");
    const clamped = Math.max(1, Math.min(lineNo, lines.length));
    let offset = 0;
    for (let i = 0; i < clamped - 1; i++) offset += lines[i].length + 1;
    codeEditor.focus();
    codeEditor.setSelectionRange(offset, offset + lines[clamped - 1].length);
    const approxTop = Math.max(0, (clamped - 4) * 20);
    codeEditor.scrollTop = approxTop;
    editorGutter.scrollTop = approxTop;
    updateCaretInfo();
  }

  function renderPassesBar() {
    passesList.innerHTML = state.passes
      .map((p) => {
        const checked = state.selectedPasses.has(p.id);
        return `
          <label class="pass-chip ${checked ? "checked" : ""}" title="${esc(p.description)}">
            <input type="checkbox" data-pass="${p.id}" ${checked ? "checked" : ""} />
            <span class="chip-dot"></span>
            <span>${esc(p.name)}</span>
          </label>
        `;
      })
      .join("");

    passesList.querySelectorAll('input[type="checkbox"]').forEach((cb) => {
      cb.addEventListener("change", () => {
        const pid = cb.dataset.pass;
        if (cb.checked) state.selectedPasses.add(pid);
        else state.selectedPasses.delete(pid);
        cb.closest(".pass-chip").classList.toggle("checked", cb.checked);
      });
    });
  }

  function populateSamples() {
    const filtered = state.samples.filter((s) => s.language === state.language);
    sampleSelect.innerHTML =
      `<option value="">Load ${state.language === "tac" ? "TAC" : "C-like"} sample...</option>` +
      filtered
        .map((s) => `<option value="${s.id}">[${esc(s.category)}] ${esc(s.title)}</option>`)
        .join("");
  }

  function setLanguage(lang, loadDefaultSample = false) {
    state.language = lang;
    document.querySelectorAll("[data-lang]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.lang === lang);
    });
    $("editorFileLabel").textContent = lang === "tac" ? "program.tac" : "main.c";
    populateSamples();
    if (loadDefaultSample) {
      const first = state.samples.find((s) => s.language === lang);
      if (first) {
        codeEditor.value = first.code;
        sampleSelect.value = first.id;
        updateEditorGutter([]);
        updateCaretInfo();
        runAnalysis();
      }
    }
  }

  function setOptLevel(level) {
    state.optLevel = level;
    document.querySelectorAll("[data-level]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.level === level);
    });
    const preset = state.presets[level] || [];
    state.selectedPasses = new Set(preset);
    renderPassesBar();
  }

  function renderMetrics(res) {
    const m = res.metrics || {};
    const instRed = Math.max(0, m.reduction_percent || 0);
    const cycRed = Math.max(0, m.cycle_reduction_percent || 0);

    $("metricInstRed").textContent = `${m.reduction_percent ?? 0}%`;
    $("metricInstDetail").textContent = `${m.original_instructions ?? 0} → ${m.optimized_instructions ?? 0} insts`;
    $("barInstRed").style.width = `${Math.min(100, instRed)}%`;

    $("metricCycleRed").textContent = `${m.cycle_reduction_percent ?? 0}%`;
    $("metricCycleDetail").textContent = `${m.estimated_cycles_before ?? 0} → ${m.estimated_cycles_after ?? 0} cycles`;
    $("barCycleRed").style.width = `${Math.min(100, cycRed)}%`;

    $("metricChanges").textContent = m.total_transformations ?? 0;
    $("metricIters").textContent = `${m.iterations_run ?? 0} iter${m.iterations_run === 1 ? "" : "s"}${m.converged ? " (converged)" : ""}`;

    $("metricBlocks").textContent = `${m.optimized_blocks ?? 0} / ${m.loops_detected ?? 0}`;
    $("metricTemps").textContent = `${m.original_temps ?? 0} → ${m.optimized_temps ?? 0} temps`;
    $("passBadge").textContent = (res.pass_history || []).length;
  }

  function renderDiagnostics(res) {
    const counts = res.diagnostic_counts || { errors: 0, warnings: 0, info: 0 };
    $("errCount").textContent = `${counts.errors} Error${counts.errors === 1 ? "" : "s"}`;
    $("warnCount").textContent = `${counts.warnings} Warning${counts.warnings === 1 ? "" : "s"}`;
    $("infoCount").textContent = `${counts.info} Info`;

    const list = $("diagList");
    const diags = res.diagnostics || [];
    if (!diags.length) {
      list.innerHTML = `<div class="empty-inline" style="color: var(--emerald);">No errors or warnings detected. Clean input!</div>`;
      return;
    }

    list.innerHTML = diags
      .map(
        (d) => `
        <div class="diag-item ${d.severity}" data-line="${d.line}">
          <div class="diag-top">
            <span class="diag-code">${esc(d.code)} • ${esc(d.phase.toUpperCase())}</span>
            <span class="diag-loc">Ln ${d.line}, Col ${d.column}</span>
          </div>
          <div class="diag-msg">${esc(d.message)}</div>
          ${d.suggestion ? `<div class="diag-fix">Fix: ${esc(d.suggestion)}</div>` : ""}
        </div>`
      )
      .join("");

    list.querySelectorAll(".diag-item").forEach((el) => {
      el.addEventListener("click", () => jumpToLine(Number(el.dataset.line || 1)));
    });
  }

  function renderTimeline(res) {
    const history = res.pass_history || [];
    const container = $("timelineContainer");
    if (!history.length) {
      container.innerHTML = '<div class="empty-state">No transformations were applied (already optimal or O0 selected).</div>';
      return;
    }

    container.innerHTML = `<div class="timeline-list">${history
      .map((step, idx) => {
        const expanded = state.allExpanded || idx === 0;
        const itemsHtml = step.changes
          .map(
            (c) => `
            <div class="change-item">
              <div class="change-rule">${esc(c.rule)}${c.line ? ` (Ln ${c.line})` : ""}</div>
              <div class="change-transform">
                <span class="code-before">${esc(c.before)}</span>
                <span>→</span>
                <span class="code-after">${esc(c.after)}</span>
              </div>
              <div class="change-expl">${esc(c.explanation)}</div>
            </div>`
          )
          .join("");
        return `
          <div class="timeline-card">
            <button class="timeline-head" type="button" data-idx="${idx}">
              <div class="timeline-left">
                <span class="iter-badge">Iter ${step.iteration}</span>
                <span class="pass-name">${esc(step.pass_name)}</span>
              </div>
              <span class="change-count-badge">${step.changes_count} change${step.changes_count === 1 ? "" : "s"}</span>
            </button>
            <div class="timeline-body ${expanded ? "" : "collapsed"}" id="tl-body-${idx}">
              ${itemsHtml || '<div class="muted">IR reordered or simplified.</div>'}
            </div>
          </div>`;
      })
      .join("")}</div>`;

    container.querySelectorAll(".timeline-head").forEach((btn) => {
      btn.addEventListener("click", () => {
        const body = $(`tl-body-${btn.dataset.idx}`);
        body.classList.toggle("collapsed");
      });
    });
  }

  function renderInspect(res) {
    const container = $("inspectContainer");
    const filterVal = $("tokenFilter").value.trim().toLowerCase();

    if (state.inspectMode === "ast") {
      if (res.ast) {
        container.innerHTML = `<pre class="ast-pre">${esc(JSON.stringify(res.ast, null, 2))}</pre>`;
      } else {
        container.innerHTML = `<pre class="ast-pre">${esc(JSON.stringify(res.original_instructions || [], null, 2))}</pre>`;
      }
      return;
    }

    const tokens = (res.tokens || []).filter((t) => {
      if (!filterVal) return true;
      return t.value.toLowerCase().includes(filterVal) || t.kind.toLowerCase().includes(filterVal);
    });

    if (!tokens.length) {
      container.innerHTML = '<div class="empty-state">No matching tokens.</div>';
      return;
    }

    const rows = tokens
      .map(
        (t, idx) => `
        <tr>
          <td>${idx + 1}</td>
          <td><span class="tok-kind ${esc(t.kind)}">${esc(t.kind)}</span></td>
          <td>${esc(t.value)}</td>
          <td>Ln ${t.line}, Col ${t.column}</td>
        </tr>`
      )
      .join("");

    container.innerHTML = `
      <table class="tok-table">
        <thead><tr><th>#</th><th>Type</th><th>Lexeme</th><th>Location</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    `;
  }

  function renderCurrentCFG() {
    if (!state.lastResult) return;
    const cfg = state.cfgMode === "before" ? state.lastResult.cfg_before : state.lastResult.cfg_after;
    window.CFGViewer.render($("cfgCanvas"), $("cfgInspector"), cfg, state.cfgZoom);
    $("cfgZoomLabel").textContent = `${Math.round(state.cfgZoom * 100)}%`;
  }

  function renderExecution(exec) {
    const container = $("outputContainer");
    const badge = $("outputBadge");
    if (!exec) {
      badge.textContent = "–";
      badge.className = "tab-badge";
      container.innerHTML = '<div class="empty-state">Execution is available when connected to the Python backend API.</div>';
      return;
    }

    const outLines = exec.output || [];
    const hasErr = exec.status === "runtime_error" || exec.status === "compile_error";

    if (hasErr) {
      badge.textContent = "ERR";
      badge.className = "tab-badge err";
    } else if (outLines.length) {
      badge.textContent = String(outLines.length);
      badge.className = "tab-badge ok";
    } else {
      badge.textContent = "OK";
      badge.className = "tab-badge ok";
    }

    let bannerHtml = "";
    if (exec.status === "compile_error") {
      bannerHtml = `<div class="exec-banner err"><span>Compile Error</span><span>Execution skipped</span></div>`;
    } else if (exec.status === "runtime_error") {
      bannerHtml = `<div class="exec-banner err"><span>Runtime Error</span><span>${esc(exec.error || "Execution failed")}</span></div>`;
    } else if (exec.outputs_match === true) {
      bannerHtml = `<div class="exec-banner ok"><span>Semantics Verified — Original &amp; Optimized outputs match</span><span>${esc(exec.step_reduction_percent ?? 0)}% fewer steps</span></div>`;
    } else if (exec.outputs_match === false) {
      bannerHtml = `<div class="exec-banner warn"><span>Output Differs — Check before/after behavior</span><span>Review optimizations</span></div>`;
    }

    const beforeSteps = exec.before ? exec.before.steps_executed : "–";
    const afterSteps = exec.after ? exec.after.steps_executed : "–";
    const duration = exec.after ? `${exec.after.duration_ms} ms` : "–";
    const retVal = exec.return_value !== null && exec.return_value !== undefined ? exec.return_value : "void";

    const consoleBody = hasErr
      ? `<pre class="console-pre err-text">${esc(exec.error || "Execution failed.")}</pre>`
      : outLines.length
        ? `<pre class="console-pre">${esc(outLines.join("\n"))}</pre>`
        : `<pre class="console-pre"><span class="console-empty">(no stdout output — use print(...) to display values)</span></pre>`;

    const vars = Object.entries(exec.variables || {});
    const varsHtml = vars.length
      ? `
        <table class="tok-table">
          <thead><tr><th>Variable</th><th>Final Value</th></tr></thead>
          <tbody>${vars.map(([k, v]) => `<tr><td><code>${esc(k)}</code></td><td>${esc(v)}</td></tr>`).join("")}</tbody>
        </table>`
      : '<div class="empty-inline">No user variables recorded.</div>';

    container.innerHTML = `
      ${bannerHtml}
      <div class="exec-summary-grid">
        <div class="exec-card">
          <div class="exec-card-label">Return Value</div>
          <div class="exec-card-val ${hasErr ? "err" : "ok"}">${esc(retVal)}</div>
        </div>
        <div class="exec-card">
          <div class="exec-card-label">VM Steps (Before → After)</div>
          <div class="exec-card-val accent">${esc(beforeSteps)} → ${esc(afterSteps)}</div>
        </div>
        <div class="exec-card">
          <div class="exec-card-label">Step Savings</div>
          <div class="exec-card-val ok">${esc(exec.step_reduction_percent ?? 0)}%</div>
        </div>
        <div class="exec-card">
          <div class="exec-card-label">Exec Time</div>
          <div class="exec-card-val">${esc(duration)}</div>
        </div>
      </div>
      <div class="console-box">
        <div class="console-head"><span>Program Output (stdout)</span><span>${outLines.length} line${outLines.length === 1 ? "" : "s"}</span></div>
        ${consoleBody}
      </div>
      <div class="insp-k" style="margin-bottom: 6px;">Final Variable State</div>
      ${varsHtml}
    `;
  }

  function renderCompare(data) {
    const container = $("compareContainer");
    const levels = data?.levels || [];
    if (!levels.length) {
      container.innerHTML = '<div class="empty-state">No benchmark data returned.</div>';
      return;
    }
    const minInst = Math.min(...levels.map((l) => l.instructions));
    const rows = levels
      .map((l) => {
        const isBest = l.instructions === minInst && l.reduction_percent > 0;
        return `
          <tr class="${isBest ? "compare-best" : ""}">
            <td><strong>${esc(l.level)}</strong>${isBest ? '<span class="compare-badge">BEST</span>' : ""}</td>
            <td>${esc(l.instructions)} <span class="muted">(${esc(l.reduction_percent)}%)</span></td>
            <td>${esc(l.estimated_cycles)} <span class="muted">(${esc(l.cycle_reduction_percent)}%)</span></td>
            <td>${esc(l.transformations)}</td>
            <td>${esc(l.iterations)}</td>
            <td>${esc(l.temps)}</td>
            <td>${esc(l.blocks)}</td>
            <td>${l.runtime_steps !== null && l.runtime_steps !== undefined ? esc(l.runtime_steps) : "–"}</td>
          </tr>`;
      })
      .join("");

    container.innerHTML = `
      <table class="tok-table">
        <thead>
          <tr>
            <th>Level</th>
            <th>Insts (Saved)</th>
            <th>Est. Cycles (Saved)</th>
            <th>Changes</th>
            <th>Iters</th>
            <th>Temps</th>
            <th>Blocks</th>
            <th>VM Steps</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
      ${data.error_count ? `<div class="exec-banner warn" style="margin-top: 10px;"><span>Note: ${data.error_count} compile error(s) present — runtime VM steps skipped.</span></div>` : ""}
    `;
  }

  async function runExecutionOnly() {
    if (state.useClientEngine) {
      showToast("Live VM execution requires the Python backend server.");
      return;
    }
    const btn = $("runExecBtn");
    btn.disabled = true;
    try {
      const resp = await fetch("/api/execute", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code: codeEditor.value,
          language: state.language,
          opt_level: state.optLevel,
          passes: Array.from(state.selectedPasses),
          max_iterations: Number($("maxIters").value) || 8,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
      renderExecution(data);
      if (data.status === "ok") showToast(`Executed in ${data.after?.duration_ms ?? 0} ms`);
      else showToast(data.error || "Execution finished with errors.");
    } catch (err) {
      showToast(`Execution error: ${err.message}`);
    } finally {
      btn.disabled = false;
    }
  }

  async function runCompare() {
    if (state.useClientEngine) {
      showToast("Benchmark comparison requires the Python backend server.");
      return;
    }
    const btn = $("compareBtn");
    btn.disabled = true;
    try {
      const resp = await fetch("/api/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code: codeEditor.value,
          language: state.language,
          max_iterations: Number($("maxIters").value) || 8,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
      renderCompare(data);
      showToast("Benchmark complete across O0–O3.");
    } catch (err) {
      showToast(`Benchmark error: ${err.message}`);
    } finally {
      btn.disabled = false;
    }
  }

  async function formatEditorCode() {
    if (state.useClientEngine) {
      showToast("Code formatter requires the Python backend server.");
      return;
    }
    try {
      const resp = await fetch("/api/format", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: codeEditor.value, language: state.language }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
      codeEditor.value = data.formatted;
      updateEditorGutter(state.lastResult ? state.lastResult.diagnostics : []);
      updateCaretInfo();
      showToast("Code formatted.");
    } catch (err) {
      showToast(`Format error: ${err.message}`);
    }
  }

  async function runAnalysis() {
    const code = codeEditor.value;
    const runBtn = $("runBtn");
    runBtn.disabled = true;
    const payload = {
      code,
      language: state.language,
      opt_level: state.optLevel,
      passes: Array.from(state.selectedPasses),
      max_iterations: Number($("maxIters").value) || 8,
    };
    try {
      let res;
      if (state.useClientEngine && window.ClientEngine) {
        res = window.ClientEngine.analyze(payload);
        setStatus(true, "Browser Engine");
      } else {
        const resp = await fetch("/api/analyze", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        if (!resp.ok) {
          const err = await resp.json().catch(() => ({}));
          throw new Error(err.error || `HTTP ${resp.status}`);
        }
        res = await resp.json();
        setStatus(true, "Python API");
      }
      state.lastResult = res;
      updateEditorGutter(res.diagnostics || []);
      renderDiagnostics(res);
      renderMetrics(res);
      renderExecution(res.execution || null);
      window.DiffViewer.render($("diffContainer"), res, state.diffMode);
      renderTimeline(res);
      renderCurrentCFG();
      renderInspect(res);
    } catch (err) {
      setStatus(false, "Error");
      showToast(`Analysis error: ${err.message}`);
    } finally {
      runBtn.disabled = false;
    }
  }

  async function loadHistory() {
    try {
      let entries = [];
      if (state.useClientEngine && window.ClientEngine) {
        entries = window.ClientEngine.history.list();
      } else {
        const resp = await fetch("/api/history");
        const data = await resp.json();
        entries = data.entries || [];
      }
      const list = $("historyList");
      if (!entries.length) {
        list.innerHTML = '<div class="empty-state">No saved snapshots yet.</div>';
        return;
      }
      list.innerHTML = entries
        .map(
          (e) => `
          <div class="history-card">
            <div class="history-top">
              <span class="history-title">${esc(e.title)}</span>
              <span class="iter-badge">${esc(e.opt_level)}</span>
            </div>
            <div class="history-meta">${esc(e.language)} • ${esc(e.metrics?.reduction_percent ?? 0)}% reduced • ${esc((e.created_at || "").replace("T", " ").replace("+00:00", " UTC"))}</div>
            <div class="history-actions">
              <button class="btn btn-sm btn-ghost" data-load-id="${e.id}">Load</button>
              <button class="btn btn-sm btn-ghost" data-rename-id="${e.id}">Rename</button>
              <button class="btn btn-sm btn-danger-ghost" data-del-id="${e.id}">Delete</button>
            </div>
          </div>`
        )
        .join("");

      list.querySelectorAll("[data-load-id]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const entry = entries.find((x) => x.id === btn.dataset.loadId);
          if (!entry) return;
          setLanguage(entry.language, false);
          codeEditor.value = entry.code;
          updateEditorGutter([]);
          updateCaretInfo();
          closeDrawer();
          runAnalysis();
          showToast(`Loaded "${entry.title}"`);
        });
      });

      list.querySelectorAll("[data-rename-id]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const entry = entries.find((x) => x.id === btn.dataset.renameId);
          if (!entry) return;
          openSnapshotModal(entry);
        });
      });

      list.querySelectorAll("[data-del-id]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          if (state.useClientEngine && window.ClientEngine) {
            window.ClientEngine.history.remove(btn.dataset.delId);
          } else {
            await fetch(`/api/history/${btn.dataset.delId}`, { method: "DELETE" });
          }
          loadHistory();
        });
      });
    } catch {
      showToast("Failed to fetch history.");
    }
  }

  function openDrawer() {
    $("drawerBackdrop").hidden = false;
    $("historyDrawer").hidden = false;
    loadHistory();
  }

  function closeDrawer() {
    $("drawerBackdrop").hidden = true;
    $("historyDrawer").hidden = true;
  }

  function openSnapshotModal(existingEntry = null) {
    state.editingSnapshotId = existingEntry ? existingEntry.id : null;
    $("snapshotModalTitle").textContent = existingEntry ? "Rename Snapshot" : "Save Snapshot";
    $("confirmSaveSnapshotBtn").textContent = existingEntry ? "Save Name" : "Save Snapshot";
    const defaultName = existingEntry
      ? existingEntry.title
      : `${state.language === "tac" ? "TAC" : "C-like"} ${state.optLevel} Run`;
    const input = $("snapshotTitleInput");
    input.value = defaultName;
    const red = state.lastResult?.metrics?.reduction_percent ?? 0;
    $("snapshotMeta").textContent = existingEntry
      ? `${existingEntry.language} • ${existingEntry.opt_level} • ${existingEntry.metrics?.reduction_percent ?? 0}% reduced`
      : `${state.language} • ${state.optLevel} • ${red}% reduced`;
    $("snapshotBackdrop").hidden = false;
    $("snapshotModal").hidden = false;
    setTimeout(() => {
      input.focus();
      input.select();
    }, 0);
  }

  function closeSnapshotModal() {
    state.editingSnapshotId = null;
    $("snapshotBackdrop").hidden = true;
    $("snapshotModal").hidden = true;
  }

  function downloadFile(filename, content) {
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function wireEvents() {
    // Editor sync & shortcuts
    codeEditor.addEventListener("input", () => {
      updateEditorGutter(state.lastResult ? state.lastResult.diagnostics : []);
      updateCaretInfo();
    });
    codeEditor.addEventListener("scroll", () => {
      editorGutter.scrollTop = codeEditor.scrollTop;
    });
    codeEditor.addEventListener("click", updateCaretInfo);
    codeEditor.addEventListener("keyup", updateCaretInfo);
    codeEditor.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        runAnalysis();
        return;
      }
      if (e.key === "Tab") {
        e.preventDefault();
        const start = codeEditor.selectionStart;
        const end = codeEditor.selectionEnd;
        codeEditor.value = codeEditor.value.slice(0, start) + "    " + codeEditor.value.slice(end);
        codeEditor.selectionStart = codeEditor.selectionEnd = start + 4;
        updateEditorGutter();
        updateCaretInfo();
      }
    });

    // Top controls
    document.querySelectorAll("[data-lang]").forEach((btn) => {
      btn.addEventListener("click", () => setLanguage(btn.dataset.lang, true));
    });
    document.querySelectorAll("[data-level]").forEach((btn) => {
      btn.addEventListener("click", () => {
        setOptLevel(btn.dataset.level);
        runAnalysis();
      });
    });
    sampleSelect.addEventListener("change", () => {
      const sample = state.samples.find((s) => s.id === sampleSelect.value);
      if (!sample) return;
      codeEditor.value = sample.code;
      updateEditorGutter([]);
      updateCaretInfo();
      runAnalysis();
    });
    $("runBtn").addEventListener("click", runAnalysis);

    // Theme toggle
    const savedTheme = localStorage.getItem("opticore-theme");
    if (savedTheme === "light" || savedTheme === "dark") {
      document.documentElement.setAttribute("data-theme", savedTheme);
    }
    $("themeBtn").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme") || "dark";
      const next = cur === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("opticore-theme", next);
    });

    // Upload / Download / Clear
    $("formatBtn").addEventListener("click", formatEditorCode);
    $("uploadInput").addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const text = await file.text();
      if (file.name.endsWith(".tac") || file.name.endsWith(".ir")) {
        setLanguage("tac", false);
      } else {
        setLanguage("c_like", false);
      }
      codeEditor.value = text;
      $("editorFileLabel").textContent = file.name;
      updateEditorGutter([]);
      updateCaretInfo();
      runAnalysis();
      e.target.value = "";
    });
    $("downloadSrcBtn").addEventListener("click", () => {
      const name = state.language === "tac" ? "program.tac" : "main.c";
      downloadFile(name, codeEditor.value);
    });
    $("clearEditorBtn").addEventListener("click", () => {
      codeEditor.value = "";
      updateEditorGutter([]);
      updateCaretInfo();
    });

    // Tabs
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tab = btn.dataset.tab;
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
        if (tab === "cfg") renderCurrentCFG();
      });
    });

    // Diff mode
    document.querySelectorAll("[data-diffmode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.diffMode = btn.dataset.diffmode;
        document.querySelectorAll("[data-diffmode]").forEach((b) => b.classList.toggle("active", b === btn));
        window.DiffViewer.render($("diffContainer"), state.lastResult, state.diffMode);
      });
    });
    $("copyIrBtn").addEventListener("click", async () => {
      const text = (state.lastResult?.optimized_tac || []).join("\n");
      if (!text) return showToast("Nothing to copy yet.");
      try {
        await navigator.clipboard.writeText(text);
        showToast("Optimized IR copied to clipboard.");
      } catch {
        showToast("Clipboard permission denied.");
      }
    });
    $("exportIrBtn").addEventListener("click", () => {
      const text = (state.lastResult?.optimized_tac || []).join("\n");
      if (!text) return showToast("Nothing to export yet.");
      downloadFile("optimized.tac", text);
    });

    // Timeline expand/collapse
    $("toggleAllPassesBtn").addEventListener("click", () => {
      state.allExpanded = !state.allExpanded;
      $("toggleAllPassesBtn").textContent = state.allExpanded ? "Collapse All" : "Expand All";
      document.querySelectorAll(".timeline-body").forEach((el) => {
        el.classList.toggle("collapsed", !state.allExpanded);
      });
    });

    // CFG controls
    document.querySelectorAll("[data-cfgmode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.cfgMode = btn.dataset.cfgmode;
        document.querySelectorAll("[data-cfgmode]").forEach((b) => b.classList.toggle("active", b === btn));
        renderCurrentCFG();
      });
    });
    $("cfgZoomIn").addEventListener("click", () => {
      state.cfgZoom = Math.min(2.0, +(state.cfgZoom + 0.15).toFixed(2));
      renderCurrentCFG();
    });
    $("cfgZoomOut").addEventListener("click", () => {
      state.cfgZoom = Math.max(0.5, +(state.cfgZoom - 0.15).toFixed(2));
      renderCurrentCFG();
    });
    $("cfgResetBtn").addEventListener("click", () => {
      state.cfgZoom = 1.0;
      renderCurrentCFG();
    });

    // Inspect controls
    document.querySelectorAll("[data-inspectmode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.inspectMode = btn.dataset.inspectmode;
        document.querySelectorAll("[data-inspectmode]").forEach((b) => b.classList.toggle("active", b === btn));
        if (state.lastResult) renderInspect(state.lastResult);
      });
    });
    $("tokenFilter").addEventListener("input", () => {
      if (state.lastResult) renderInspect(state.lastResult);
    });

    // Run output & compare buttons
    $("runExecBtn").addEventListener("click", runExecutionOnly);
    $("compareBtn").addEventListener("click", runCompare);

    // History drawer
    $("historyBtn").addEventListener("click", openDrawer);
    $("closeDrawerBtn").addEventListener("click", closeDrawer);
    $("drawerBackdrop").addEventListener("click", closeDrawer);
    $("closeSnapshotModalBtn").addEventListener("click", closeSnapshotModal);
    $("cancelSaveSnapshotBtn").addEventListener("click", closeSnapshotModal);
    $("snapshotBackdrop").addEventListener("click", closeSnapshotModal);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (!$("snapshotModal").hidden) closeSnapshotModal();
        else if (!$("historyDrawer").hidden) closeDrawer();
      }
    });
    $("clearHistoryBtn").addEventListener("click", async () => {
      try {
        if (state.useClientEngine && window.ClientEngine) {
          window.ClientEngine.history.clear();
        } else {
          const resp = await fetch("/api/history", { method: "DELETE" });
          if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        }
        loadHistory();
        showToast("History cleared.");
      } catch (err) {
        showToast(`Failed to clear history: ${err.message}`);
      }
    });
    $("saveSnapshotBtn").addEventListener("click", () => openSnapshotModal(null));
    $("snapshotForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const title = $("snapshotTitleInput").value.trim();
      if (!title) {
        showToast("Please enter a snapshot name.");
        return;
      }
      const editingId = state.editingSnapshotId;
      try {
        if (editingId) {
          if (state.useClientEngine) {
            throw new Error("Rename requires the Python backend server.");
          }
          const resp = await fetch(`/api/history/${editingId}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ title }),
          });
          if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
          closeSnapshotModal();
          loadHistory();
          showToast(`Renamed to "${title}"`);
          return;
        }
        const snap = {
          title,
          language: state.language,
          opt_level: state.optLevel,
          code: codeEditor.value,
          metrics: state.lastResult?.metrics || {},
        };
        if (state.useClientEngine && window.ClientEngine) {
          window.ClientEngine.history.add(snap);
        } else {
          const resp = await fetch("/api/history", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(snap),
          });
          if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        }
        closeSnapshotModal();
        if (!$("historyDrawer").hidden) loadHistory();
        showToast(`Saved "${title}"`);
      } catch (err) {
        showToast(`Failed to save snapshot: ${err.message}`);
      }
    });
  }

  async function init() {
    wireEvents();
    let health, samplesData;
    try {
      if (location.protocol === "file:" || location.hostname.endsWith("github.io")) {
        throw new Error("Static host");
      }
      const [healthRes, samplesRes] = await Promise.all([
        fetch("/api/health"),
        fetch("/api/samples"),
      ]);
      if (!healthRes.ok || !samplesRes.ok) throw new Error("API unavailable");
      health = await healthRes.json();
      samplesData = await samplesRes.json();
      state.useClientEngine = false;
      setStatus(true, "Python API");
    } catch {
      if (!window.ClientEngine) {
        setStatus(false, "Backend offline");
        showToast("Could not connect to backend API.");
        return;
      }
      health = window.ClientEngine.health();
      samplesData = window.ClientEngine.samples();
      state.useClientEngine = true;
      setStatus(true, "Browser Engine");
    }

    $("apiVersion").textContent = `v${health.version}`;
    state.passes = health.passes || [];
    state.presets = health.presets || {};
    state.samples = samplesData.samples || [];
    setOptLevel("O3");
    setLanguage("c_like", true);
  }

  init();
})();
