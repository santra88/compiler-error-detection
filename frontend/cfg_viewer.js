/* Interactive SVG Control Flow Graph renderer for OptiCore */
(function () {
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  function renderCFG(container, inspector, cfg, zoom = 1) {
    if (!cfg || !cfg.blocks || !cfg.blocks.length) {
      container.innerHTML = '<div class="empty-state">No basic blocks to display.</div>';
      inspector.innerHTML = '<h4>Block Inspector</h4><p class="muted">No CFG available.</p>';
      return;
    }

    const NODE_W = 225;
    const LINE_H = 16;
    const HEAD_H = 26;
    const PAD_Y = 12;
    const GAP_X = 48;
    const GAP_Y = 56;
    const MARGIN = 44;

    // Group blocks by depth
    const byDepth = new Map();
    for (const b of cfg.blocks) {
      if (!byDepth.has(b.depth)) byDepth.set(b.depth, []);
      byDepth.get(b.depth).push(b);
    }

    const maxRowWidth = Math.max(
      ...Array.from(byDepth.values()).map((arr) => arr.length * NODE_W + (arr.length - 1) * GAP_X),
      NODE_W
    );

    const posMap = new Map();
    let curY = MARGIN;
    const sortedDepths = Array.from(byDepth.keys()).sort((a, b) => a - b);

    for (const d of sortedDepths) {
      const row = byDepth.get(d).sort((a, b) => a.column - b.column);
      const rowWidth = row.length * NODE_W + (row.length - 1) * GAP_X;
      const startX = MARGIN + (maxRowWidth - rowWidth) / 2;
      let rowMaxH = 0;

      row.forEach((blk, idx) => {
        const shownLines = blk.instructions.slice(0, 7);
        const extra = blk.instructions.length > 7 ? 1 : 0;
        const h = HEAD_H + Math.max(1, shownLines.length + extra) * LINE_H + PAD_Y;
        const x = startX + idx * (NODE_W + GAP_X);
        posMap.set(blk.id, { x, y: curY, w: NODE_W, h, blk });
        if (h > rowMaxH) rowMaxH = h;
      });
      curY += rowMaxH + GAP_Y;
    }

    const hasBackEdge = cfg.edges.some((e) => e.is_back_edge);
    const totalW = maxRowWidth + MARGIN * 2 + (hasBackEdge ? 92 : 40);
    const totalH = curY + 20;

    const edgeColor = (e) => {
      if (e.is_back_edge) return "#a78bfa";
      if (e.kind === "branch_true") return "#34d399";
      if (e.kind === "branch_false") return "#fb7185";
      return "#64748b";
    };

    const edgeMarker = (e) => {
      if (e.is_back_edge) return "url(#arrow-back)";
      if (e.kind === "branch_true") return "url(#arrow-true)";
      if (e.kind === "branch_false") return "url(#arrow-false)";
      return "url(#arrow-fall)";
    };

    const edgesSvg = cfg.edges
      .map((e) => {
        const s = posMap.get(e.source);
        const t = posMap.get(e.target);
        if (!s || !t) return "";
        const color = edgeColor(e);
        const marker = edgeMarker(e);

        if (e.is_back_edge) {
          // Loop back-edge curving cleanly around the right side
          const x1 = s.x + s.w;
          const y1 = s.y + s.h * 0.5;
          const x2 = t.x + t.w;
          const y2 = t.y + HEAD_H * 0.65;
          const bendX = Math.max(x1, x2) + 46;
          const d = `M ${x1} ${y1} C ${bendX} ${y1}, ${bendX} ${y2}, ${x2 + 2} ${y2}`;
          const lx = bendX - 18;
          const ly = (y1 + y2) / 2;
          return `
            <path d="${d}" fill="none" stroke="${color}" stroke-width="2" stroke-dasharray="5,3" marker-end="${marker}" />
            <text x="${lx}" y="${ly}" fill="${color}" font-size="10" font-family="monospace" font-weight="700">loop</text>
          `;
        }

        const x1 = s.x + s.w / 2;
        const y1 = s.y + s.h;
        const x2 = t.x + t.w / 2;
        const y2 = t.y;
        const dy = Math.max(24, (y2 - y1) * 0.45);
        const d = `M ${x1} ${y1} C ${x1} ${y1 + dy}, ${x2} ${y2 - dy}, ${x2} ${y2 - 2}`;
        const label = e.kind === "branch_true" ? "T" : e.kind === "branch_false" ? "F" : "";
        const lx = (x1 + x2) / 2 + (e.kind === "branch_true" ? -10 : 8);
        const ly = (y1 + y2) / 2;
        return `
          <path d="${d}" fill="none" stroke="${color}" stroke-width="1.9" marker-end="${marker}" />
          ${label ? `<text x="${lx}" y="${ly}" fill="${color}" font-size="10.5" font-family="monospace" font-weight="700">${label}</text>` : ""}
        `;
      })
      .join("");

    const nodesSvg = Array.from(posMap.values())
      .map(({ x, y, w, h, blk }) => {
        const stroke = !blk.reachable ? "#fb7185" : blk.in_loop ? "#a78bfa" : "#334155";
        const dash = !blk.reachable ? 'stroke-dasharray="5,3"' : "";
        const badge = !blk.reachable ? "DEAD" : blk.in_loop ? "LOOP" : blk.index === 0 ? "ENTRY" : "";
        const badgeColor = !blk.reachable ? "#fb7185" : blk.in_loop ? "#a78bfa" : "#22d3ee";
        const headerTitle = blk.label ? `${blk.id} (${blk.label})` : blk.id;

        const shown = blk.instructions.slice(0, 7);
        const linesSvg = shown
          .map((txt, idx) => {
            const clipped = txt.length > 28 ? txt.slice(0, 27) + "…" : txt;
            return `<text x="${x + 10}" y="${y + HEAD_H + 14 + idx * LINE_H}" fill="var(--text)" font-size="11" font-family="monospace">${esc(clipped)}</text>`;
          })
          .join("");
        const moreSvg =
          blk.instructions.length > 7
            ? `<text x="${x + 10}" y="${y + HEAD_H + 14 + 7 * LINE_H}" fill="var(--text-dim)" font-size="10.5" font-family="monospace">+${blk.instructions.length - 7} more…</text>`
            : "";

        return `
          <g class="cfg-node" data-bid="${blk.id}">
            <rect class="node-box" x="${x}" y="${y}" width="${w}" height="${h}" rx="8" fill="var(--surface)" stroke="${stroke}" stroke-width="1.6" ${dash} />
            <rect x="${x + 1}" y="${y + 1}" width="${w - 2}" height="${HEAD_H - 1}" rx="7" fill="var(--surface-2)" />
            <text x="${x + 10}" y="${y + 17}" fill="var(--cyan)" font-size="11.5" font-weight="700" font-family="monospace">${esc(headerTitle)}</text>
            ${badge ? `<text x="${x + w - 10}" y="${y + 16}" text-anchor="end" fill="${badgeColor}" font-size="9.5" font-weight="700" font-family="sans-serif">${badge}</text>` : ""}
            ${linesSvg}
            ${moreSvg}
          </g>
        `;
      })
      .join("");

    const scaledW = Math.round(totalW * zoom);
    const scaledH = Math.round(totalH * zoom);

    container.innerHTML = `
      <svg width="${scaledW}" height="${scaledH}" viewBox="0 0 ${totalW} ${totalH}" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <marker id="arrow-fall" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b"/></marker>
          <marker id="arrow-true" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#34d399"/></marker>
          <marker id="arrow-false" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#fb7185"/></marker>
          <marker id="arrow-back" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#a78bfa"/></marker>
        </defs>
        ${edgesSvg}
        ${nodesSvg}
      </svg>
    `;

    const selectBlock = (bid) => {
      const entry = posMap.get(bid);
      if (!entry) return;
      container.querySelectorAll(".cfg-node").forEach((n) => n.classList.remove("selected"));
      const el = container.querySelector(`.cfg-node[data-bid="${bid}"]`);
      if (el) el.classList.add("selected");
      const b = entry.blk;
      inspector.innerHTML = `
        <h4>Block ${esc(b.id)} ${b.label ? `(${esc(b.label)})` : ""}</h4>
        <div class="insp-kv">
          <div class="insp-k">Status</div>
          <div class="insp-v">${b.reachable ? "Reachable" : "Unreachable (Dead)"}${b.in_loop ? " • In Loop" : ""}</div>
        </div>
        <div class="insp-kv">
          <div class="insp-k">Predecessors</div>
          <div class="insp-v">${b.preds.length ? esc(b.preds.join(", ")) : "(none)"}</div>
        </div>
        <div class="insp-kv">
          <div class="insp-k">Successors</div>
          <div class="insp-v">${b.succs.length ? esc(b.succs.join(", ")) : "(exit)"}</div>
        </div>
        <div class="insp-kv">
          <div class="insp-k">Dominators</div>
          <div class="insp-v">${b.dominators.length ? esc(b.dominators.join(", ")) : "(n/a)"}</div>
        </div>
        <div class="insp-kv">
          <div class="insp-k">Instructions (${b.instruction_count})</div>
          <div class="insp-code">${esc(b.instructions.join("\n"))}</div>
        </div>
      `;
    };

    container.querySelectorAll(".cfg-node").forEach((node) => {
      node.addEventListener("click", () => selectBlock(node.dataset.bid));
    });

    // Auto-select entry block
    if (cfg.blocks.length) selectBlock(cfg.blocks[0].id);
  }

  window.CFGViewer = { render: renderCFG };
})();
