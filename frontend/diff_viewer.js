/* Side-by-side, unified diff, and clean output renderer for OptiCore */
(function () {
  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderSplit(result) {
    const diff = result.diff || [];
    if (!diff.length) {
      return '<div class="empty-state">No IR instructions generated.</div>';
    }

    const leftRows = [];
    const rightRows = [];

    for (const row of diff) {
      const cls = row.type;
      if (row.old_text !== null && row.old_text !== undefined) {
        const prefix = row.type === "delete" ? "-" : row.type === "replace" ? "~" : " ";
        leftRows.push(
          `<tr class="diff-row ${cls}">` +
            `<td class="diff-ln">${row.old_line ?? ""}</td>` +
            `<td class="diff-prefix ${row.type === "delete" ? "minus" : ""}">${prefix}</td>` +
            `<td>${escapeHtml(row.old_text)}</td>` +
          `</tr>`
        );
      } else {
        leftRows.push(
          `<tr class="diff-row empty"><td class="diff-ln"></td><td class="diff-prefix"></td><td></td></tr>`
        );
      }

      if (row.new_text !== null && row.new_text !== undefined) {
        const prefix = row.type === "insert" ? "+" : row.type === "replace" ? "~" : " ";
        rightRows.push(
          `<tr class="diff-row ${cls}">` +
            `<td class="diff-ln">${row.new_line ?? ""}</td>` +
            `<td class="diff-prefix ${row.type === "insert" ? "plus" : ""}">${prefix}</td>` +
            `<td>${escapeHtml(row.new_text)}</td>` +
          `</tr>`
        );
      } else {
        rightRows.push(
          `<tr class="diff-row empty"><td class="diff-ln"></td><td class="diff-prefix"></td><td></td></tr>`
        );
      }
    }

    const origCount = result.original_tac ? result.original_tac.length : 0;
    const optCount = result.optimized_tac ? result.optimized_tac.length : 0;

    return `
      <div class="diff-split">
        <div class="diff-col">
          <div class="diff-col-head"><span>Original IR (TAC)</span><span>${origCount} lines</span></div>
          <table class="diff-table"><tbody>${leftRows.join("")}</tbody></table>
        </div>
        <div class="diff-col">
          <div class="diff-col-head"><span>Optimized IR (TAC)</span><span>${optCount} lines</span></div>
          <table class="diff-table"><tbody>${rightRows.join("")}</tbody></table>
        </div>
      </div>
    `;
  }

  function renderUnified(result) {
    const diff = result.diff || [];
    if (!diff.length) {
      return '<div class="empty-state">No IR instructions generated.</div>';
    }
    const rows = [];
    for (const row of diff) {
      if (row.type === "equal") {
        rows.push(
          `<tr class="diff-row equal">` +
            `<td class="diff-ln">${row.old_line ?? ""}</td>` +
            `<td class="diff-ln">${row.new_line ?? ""}</td>` +
            `<td class="diff-prefix"> </td>` +
            `<td>${escapeHtml(row.new_text)}</td>` +
          `</tr>`
        );
      } else if (row.type === "delete") {
        rows.push(
          `<tr class="diff-row delete">` +
            `<td class="diff-ln">${row.old_line ?? ""}</td>` +
            `<td class="diff-ln"></td>` +
            `<td class="diff-prefix minus">-</td>` +
            `<td>${escapeHtml(row.old_text)}</td>` +
          `</tr>`
        );
      } else if (row.type === "insert") {
        rows.push(
          `<tr class="diff-row insert">` +
            `<td class="diff-ln"></td>` +
            `<td class="diff-ln">${row.new_line ?? ""}</td>` +
            `<td class="diff-prefix plus">+</td>` +
            `<td>${escapeHtml(row.new_text)}</td>` +
          `</tr>`
        );
      } else {
        rows.push(
          `<tr class="diff-row delete">` +
            `<td class="diff-ln">${row.old_line ?? ""}</td>` +
            `<td class="diff-ln"></td>` +
            `<td class="diff-prefix minus">-</td>` +
            `<td>${escapeHtml(row.old_text)}</td>` +
          `</tr>`
        );
        rows.push(
          `<tr class="diff-row insert">` +
            `<td class="diff-ln"></td>` +
            `<td class="diff-ln">${row.new_line ?? ""}</td>` +
            `<td class="diff-prefix plus">+</td>` +
            `<td>${escapeHtml(row.new_text)}</td>` +
          `</tr>`
        );
      }
    }
    return `
      <div class="diff-col">
        <div class="diff-col-head"><span>Unified IR Diff</span><span>Old → New</span></div>
        <table class="diff-table"><tbody>${rows.join("")}</tbody></table>
      </div>
    `;
  }

  function renderClean(result) {
    const lines = result.optimized_tac || [];
    if (!lines.length) {
      return '<div class="empty-state">Optimized IR is empty (all instructions were dead code or input was blank).</div>';
    }
    return `<pre class="clean-code">${escapeHtml(lines.join("\n"))}</pre>`;
  }

  window.DiffViewer = {
    render(container, result, mode) {
      if (!result) {
        container.innerHTML = '<div class="empty-state">Run the optimizer to compare original and optimized Three-Address Code.</div>';
        return;
      }
      if (mode === "unified") {
        container.innerHTML = renderUnified(result);
      } else if (mode === "clean") {
        container.innerHTML = renderClean(result);
      } else {
        container.innerHTML = renderSplit(result);
      }
    },
    escapeHtml,
  };
})();
