/* Pure-JavaScript client-side engine for OptiCore (enables full functionality on GitHub Pages without Python backend). */
(function () {
  const VERSION = "1.0.0";

  const PASS_CATALOG = [
    { id: "constant_folding", name: "Constant Folding", short: "CF", description: "Evaluates arithmetic, relational, and logical expressions whose operands are compile-time constants." },
    { id: "constant_propagation", name: "Constant Propagation", short: "CP", description: "Replaces variable reads with their known constant values within basic blocks." },
    { id: "copy_propagation", name: "Copy Propagation", short: "CopyP", description: "Replaces uses of copied variables (x = y) with the original source variable when safe." },
    { id: "algebraic_simplification", name: "Algebraic Simplification", short: "Alg", description: "Simplifies identities like x + 0 -> x, x * 1 -> x, x * 0 -> 0, x - x -> 0." },
    { id: "strength_reduction", name: "Strength Reduction", short: "SR", description: "Replaces costly multiplies/divides by powers of two with shifts or additions." },
    { id: "cse", name: "Common Subexpression Elimination", short: "CSE", description: "Reuses previously computed pure expressions within the same basic block." },
    { id: "licm", name: "Loop-Invariant Code Motion", short: "LICM", description: "Hoists loop-invariant pure computations out of natural loops into a pre-header." },
    { id: "dead_code_elimination", name: "Dead Code Elimination", short: "DCE", description: "Removes constant dead branches, unreachable basic blocks, and unused variable assignments via liveness analysis." },
    { id: "peephole", name: "Peephole Optimization", short: "PH", description: "Eliminates redundant jumps, threads jump chains, removes self-assignments, and drops unused labels." },
  ];

  const OPT_LEVEL_PRESETS = {
    O0: [],
    O1: ["constant_folding", "constant_propagation", "algebraic_simplification", "peephole"],
    O2: ["constant_folding", "constant_propagation", "copy_propagation", "algebraic_simplification", "strength_reduction", "cse", "dead_code_elimination", "peephole"],
    O3: PASS_CATALOG.map((p) => p.id),
  };

  const SAMPLES = [
    {
      id: "c_full_opt",
      title: "Full Optimization Showcase",
      language: "c_like",
      category: "Optimization",
      description: "Triggers constant folding, propagation, algebraic simplification, strength reduction, CSE, and dead branch elimination.",
      code: `int main() {\n    int a = 4;\n    int b = 6;\n    int c = a + b;\n    int x = c * 1 + 0;\n    int y = (a + b) * 8;\n    int z = (a + b) * 8;\n    int dead = 999;\n\n    if (10 > 20) {\n        y = y + 100;\n    } else {\n        y = y / 4;\n    }\n\n    int result = x + y + z;\n    print(result);\n    return result;\n}\n`,
    },
    {
      id: "c_licm_loop",
      title: "Loop Optimization & LICM",
      language: "c_like",
      category: "Loops",
      description: "Demonstrates loop-invariant code motion, strength reduction, and CFG natural loop detection.",
      code: `int main() {\n    int n = 10;\n    int scale = 4;\n    int offset = 3;\n    int sum = 0;\n    int i = 0;\n\n    while (i < n) {\n        int factor = scale * 2 + offset;\n        int term = i * 8;\n        sum = sum + term + factor;\n        i++;\n    }\n\n    print(sum);\n    return sum;\n}\n`,
    },
    {
      id: "c_error_demo",
      title: "Error & Warning Detection",
      language: "c_like",
      category: "Diagnostics",
      description: "Contains intentional lexical/semantic bugs: typo suggestion, division by zero, uninitialized read, unused variable, and unreachable code.",
      code: `int main() {\n    int count = 10;\n    int uninit;\n    int unused = 42;\n    int bad = count / 0;\n    int total = coutn + uninit;\n    int flag = 5;\n\n    if (1) {\n        return total;\n        int unreachable = 7;\n    }\n    return bad;\n}\n`,
    },
    {
      id: "tac_multi_pass",
      title: "TAC Multi-Pass Pipeline",
      language: "tac",
      category: "Optimization",
      description: "Exercises folding, copy propagation, algebraic rules, strength reduction, CSE, dead store removal, and peephole jumps.",
      code: `# Multi-pass TAC optimization example\na = 3 + 5\nb = a\nt1 = b * 1\nt2 = t1 + 0\nt3 = x * 8\nt4 = x * 8\nt5 = t3 + t4\nunused_tmp = 123 + 456\nt6 = t5 - 0\nt7 = t6 / 2\nif 1 goto L_keep\nt8 = 999\ngoto L_exit\nL_keep:\nt9 = t7\ngoto L_mid\nL_mid:\ngoto L_exit\nL_exit:\nt9 = t9\nprint t9\nreturn t9\n`,
    },
    {
      id: "tac_licm_loop",
      title: "TAC Loop & Back-Edge CFG",
      language: "tac",
      category: "Loops",
      description: "Shows natural loop detection and hoisting a loop-invariant calculation outside the loop.",
      code: `# Loop with invariant expression inside body\ni = 0\nn = 10\nbase = 6\nstep = 4\nacc = 0\nL_loop:\nif i >= n goto L_done\ninv = base * step\nt1 = i * 2\nt2 = t1 + inv\nacc = acc + t2\ni = i + 1\ngoto L_loop\nL_done:\nprint acc\nreturn acc\n`,
    },
    {
      id: "tac_error_demo",
      title: "TAC Error & Anomaly Audit",
      language: "tac",
      category: "Diagnostics",
      description: "Triggers duplicate label, undefined jump target, division by zero, unreachable code, self-assignment, and redundant goto.",
      code: `# TAC diagnostics showcase\nx = 10\ny = x / 0\nx = x\ngoto L_next\nL_next:\ngoto L_missing\ndead_after = 42\nL_dup:\nz = unknown_var + 1\nL_dup:\nprint z\nreturn z\n`,
    },
  ];

  const BIN_OPS = new Set(["+", "-", "*", "/", "%", "==", "!=", "<", "<=", ">", ">=", "&&", "||", "<<", ">>", "&", "|", "^"]);
  const UN_OPS = new Set(["-", "!", "~"]);
  const COMMUTATIVE_OPS = new Set(["+", "*", "==", "!=", "&&", "||", "&", "|", "^"]);
  const KEYWORDS = new Set(["int", "float", "bool", "void", "if", "else", "while", "for", "return", "print", "true", "false"]);
  const IDENT_RE = /^[A-Za-z_][A-Za-z0-9_]*$/;
  const NUM_RE = /^-?\d+(?:\.\d+)?$/;

  const isNumber = (v) => v !== null && v !== undefined && v !== "" && NUM_RE.test(String(v).trim());
  const isIntLit = (v) => v !== null && v !== undefined && /^[+-]?\d+$/.test(String(v).trim());
  const isOperand = (s) => IDENT_RE.test(s) || NUM_RE.test(s);
  const isTempVar = (s) => Boolean(s && s.length >= 2 && s[0] === "t" && /^\d+$/.test(s.slice(1)));

  function fmtNum(val) {
    if (typeof val === "boolean") return val ? "1" : "0";
    if (Number.isInteger(val)) return String(val);
    if (Number.isFinite(val) && Math.floor(val) === val) return String(Math.floor(val));
    return String(Number(val.toPrecision(6)));
  }

  function formatInst(inst) {
    switch (inst.kind) {
      case "label": return `${inst.label}:`;
      case "assign": return `${inst.dest} = ${inst.arg1}`;
      case "binop": return `${inst.dest} = ${inst.arg1} ${inst.op} ${inst.arg2}`;
      case "unop": return `${inst.dest} = ${inst.op}${inst.arg1}`;
      case "goto": return `goto ${inst.label}`;
      case "if_goto": return inst.op && inst.arg2 != null ? `if ${inst.arg1} ${inst.op} ${inst.arg2} goto ${inst.label}` : `if ${inst.arg1} goto ${inst.label}`;
      case "if_false_goto": return inst.op && inst.arg2 != null ? `ifFalse ${inst.arg1} ${inst.op} ${inst.arg2} goto ${inst.label}` : `ifFalse ${inst.arg1} goto ${inst.label}`;
      case "param": return `param ${inst.arg1}`;
      case "call": return inst.dest ? `${inst.dest} = call ${inst.arg1}, ${inst.arg_count ?? 0}` : `call ${inst.arg1}, ${inst.arg_count ?? 0}`;
      case "print": return `print ${inst.arg1}`;
      case "return": return inst.arg1 != null ? `return ${inst.arg1}` : "return";
      default: return "";
    }
  }

  const cloneInst = (i) => ({ ...i });

  function readVars(inst) {
    const out = [];
    if (["assign", "unop", "param", "print", "return"].includes(inst.kind)) {
      if (inst.arg1 && !isNumber(inst.arg1)) out.push(inst.arg1);
    } else if (["binop", "if_goto", "if_false_goto"].includes(inst.kind)) {
      if (inst.arg1 && !isNumber(inst.arg1)) out.push(inst.arg1);
      if (inst.arg2 && !isNumber(inst.arg2)) out.push(inst.arg2);
    }
    return out;
  }

  function levenshtein(a, b) {
    const m = a.length, n = b.length;
    const dp = Array.from({ length: m + 1 }, (_, i) => [i, ...Array(n).fill(0)]);
    for (let j = 1; j <= n; j++) dp[0][j] = j;
    for (let i = 1; i <= m; i++) {
      for (let j = 1; j <= n; j++) {
        dp[i][j] = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      }
    }
    return dp[m][n];
  }

  function suggestCloseName(name, candidates) {
    let best = null, bestScore = 0;
    for (const c of candidates) {
      if (c === name) continue;
      const dist = levenshtein(name.toLowerCase(), c.toLowerCase());
      const score = 1 - dist / Math.max(name.length, c.length, 1);
      if (score >= 0.6 && score > bestScore) {
        best = c;
        bestScore = score;
      }
    }
    return best ? `Did you mean '${best}'?` : null;
  }

  /* ---------- TAC Parser & Validator ---------- */
  function stripComment(line) {
    for (const m of ["//", "#"]) {
      const idx = line.indexOf(m);
      if (idx !== -1) line = line.slice(0, idx);
    }
    line = line.trim();
    if (line.endsWith(";")) line = line.slice(0, -1).trim();
    return line;
  }

  function tokenizeTac(source) {
    const tokens = [];
    const re = /==|!=|<=|>=|&&|\|\||<<|>>|[+\-*/%<>&|^!~=:,]|\d+\.\d+|\d+|[A-Za-z_][A-Za-z0-9_]*|\S/g;
    source.split(/\r?\n/).forEach((raw, idx) => {
      const line = stripComment(raw);
      if (!line) return;
      let m;
      re.lastIndex = 0;
      while ((m = re.exec(line)) !== null) {
        const val = m[0];
        let kind = "UNKNOWN";
        if (/^(==|!=|<=|>=|&&|\|\||<<|>>|[+\-*/%<>&|^!~=:,])$/.test(val)) kind = val.length === 2 ? "OP2" : "OP1";
        else if (/^\d+\.\d+$/.test(val)) kind = "FLOAT";
        else if (/^\d+$/.test(val)) kind = "INT";
        else if (IDENT_RE.test(val)) kind = "IDENT";
        tokens.push({ kind, value: val, line: idx + 1, column: m.index + 1 });
      }
    });
    return tokens;
  }

  function parseTac(source) {
    const instructions = [];
    const diagnostics = [];
    const tokens = tokenizeTac(source);
    const definedLabels = {};
    const lines = source.split(/\r?\n/);

    for (let idx = 0; idx < lines.length; idx++) {
      const lineNo = idx + 1;
      let line = stripComment(lines[idx]);
      if (!line) continue;

      const lblM = line.match(/^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$/);
      if (lblM) {
        const lbl = lblM[1];
        const rest = lblM[2].trim();
        if (definedLabels[lbl] !== undefined) {
          diagnostics.push({ severity: "error", phase: "syntax", code: "TAC101", message: `Duplicate label '${lbl}' (first defined on line ${definedLabels[lbl]}).`, line: lineNo, column: 1, suggestion: `Rename label '${lbl}' to a unique name such as '${lbl}_2'.` });
        } else {
          definedLabels[lbl] = lineNo;
        }
        instructions.push({ kind: "label", label: lbl, src_line: lineNo });
        if (!rest) continue;
        line = rest;
      }

      let m;
      if ((m = line.match(/^goto\s+([A-Za-z_][A-Za-z0-9_]*)$/i))) {
        instructions.push({ kind: "goto", label: m[1], src_line: lineNo });
        continue;
      }
      if ((m = line.match(/^(if|ifFalse|if_false)\s+(.+?)\s+goto\s+([A-Za-z_][A-Za-z0-9_]*)$/i))) {
        const kind = m[1].toLowerCase() === "if" ? "if_goto" : "if_false_goto";
        const parts = m[2].trim().split(/\s+/);
        if (parts.length === 1 && isOperand(parts[0])) {
          instructions.push({ kind, arg1: parts[0], op: null, arg2: null, label: m[3], src_line: lineNo });
        } else if (parts.length === 3 && isOperand(parts[0]) && BIN_OPS.has(parts[1]) && isOperand(parts[2])) {
          instructions.push({ kind, arg1: parts[0], op: parts[1], arg2: parts[2], label: m[3], src_line: lineNo });
        } else {
          diagnostics.push({ severity: "error", phase: "syntax", code: "TAC102", message: `Invalid branch condition '${m[2]}'.`, line: lineNo, column: 1, suggestion: "Use 'if t1 goto L1' or 'if a < b goto L1'." });
        }
        continue;
      }
      if ((m = line.match(/^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*call\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*,\s*(\d+))?$/i))) {
        instructions.push({ kind: "call", dest: m[1], arg1: m[2], arg_count: m[3] ? Number(m[3]) : 0, src_line: lineNo });
        continue;
      }
      if ((m = line.match(/^call\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*,\s*(\d+))?$/i))) {
        instructions.push({ kind: "call", arg1: m[1], arg_count: m[2] ? Number(m[2]) : 0, src_line: lineNo });
        continue;
      }
      if ((m = line.match(/^param\s+(\S+)$/i)) && isOperand(m[1])) {
        instructions.push({ kind: "param", arg1: m[1], src_line: lineNo });
        continue;
      }
      if ((m = line.match(/^print\s+(\S+)$/i)) && isOperand(m[1])) {
        instructions.push({ kind: "print", arg1: m[1], src_line: lineNo });
        continue;
      }
      if ((m = line.match(/^return(?:\s+(\S+))?$/i))) {
        if (m[1] && !isOperand(m[1])) {
          diagnostics.push({ severity: "error", phase: "syntax", code: "TAC103", message: `Invalid return operand '${m[1]}'.`, line: lineNo, column: 1, suggestion: "Return a single variable or constant." });
        } else {
          instructions.push({ kind: "return", arg1: m[1] ?? null, src_line: lineNo });
        }
        continue;
      }
      if ((m = line.match(/^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$/))) {
        const dest = m[1], rhs = m[2].trim();
        if (isOperand(rhs)) {
          instructions.push({ kind: "assign", dest, arg1: rhs, src_line: lineNo });
        } else if (rhs.length >= 2 && UN_OPS.has(rhs[0]) && isOperand(rhs.slice(1).trim())) {
          const op = rhs[0], arg = rhs.slice(1).trim();
          if (op === "-" && isNumber(arg)) instructions.push({ kind: "assign", dest, arg1: `-${arg}`, src_line: lineNo });
          else instructions.push({ kind: "unop", dest, op, arg1: arg, src_line: lineNo });
        } else {
          const bm = rhs.match(/^(-?\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*)\s*(==|!=|<=|>=|&&|\|\||<<|>>|[+\-*/%<>&|^])\s*(-?\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*)$/);
          if (bm && BIN_OPS.has(bm[2])) {
            instructions.push({ kind: "binop", dest, op: bm[2], arg1: bm[1], arg2: bm[3], src_line: lineNo });
          } else {
            diagnostics.push({ severity: "error", phase: "syntax", code: "TAC104", message: `Invalid right-hand side '${rhs}' in assignment to '${dest}'.`, line: lineNo, column: 1, suggestion: "TAC allows at most one operator per instruction (e.g. 't1 = a + b')." });
          }
        }
        continue;
      }
      diagnostics.push({ severity: "error", phase: "syntax", code: "TAC100", message: `Unrecognized TAC statement: '${line}'.`, line: lineNo, column: 1, suggestion: "Use forms like 'x = y', 't = a + b', 'L1:', 'goto L1', 'if a < b goto L1', 'print x', 'return x'." });
    }

    // Semantic / IR validation
    const referencedLabels = new Set();
    const definedVars = new Set();
    let afterTerm = false, termLine = 0;

    instructions.forEach((inst, i) => {
      const ln = inst.src_line || 1;
      if (inst.kind === "label") { afterTerm = false; return; }
      if (afterTerm) {
        diagnostics.push({ severity: "warning", phase: "semantic", code: "TAC201", message: `Unreachable instruction '${formatInst(inst)}' after unconditional jump/return on line ${termLine}.`, line: ln, column: 1, suggestion: "Remove dead code or add a label before this line." });
        afterTerm = false;
      }
      if (["goto", "if_goto", "if_false_goto"].includes(inst.kind) && inst.label) {
        referencedLabels.add(inst.label);
        if (definedLabels[inst.label] === undefined) {
          diagnostics.push({ severity: "error", phase: "semantic", code: "TAC202", message: `Undefined label target '${inst.label}'.`, line: ln, column: 1, suggestion: `Define '${inst.label}:' or check the spelling.` });
        }
      }
      if (inst.kind === "goto" && i + 1 < instructions.length && instructions[i + 1].kind === "label" && instructions[i + 1].label === inst.label) {
        diagnostics.push({ severity: "info", phase: "ir", code: "TAC301", message: `Redundant 'goto ${inst.label}' jumps to the immediately following label.`, line: ln, column: 1, suggestion: "Peephole optimization can remove this jump." });
      }
      if (inst.kind === "binop" && (inst.op === "/" || inst.op === "%") && isNumber(inst.arg2) && Number(inst.arg2) === 0) {
        diagnostics.push({ severity: "error", phase: "semantic", code: "TAC203", message: `Division or modulo by zero in '${formatInst(inst)}'.`, line: ln, column: 1, suggestion: "Replace divisor '0' with a non-zero value." });
      }
      if (inst.kind === "assign" && inst.dest === inst.arg1) {
        diagnostics.push({ severity: "warning", phase: "ir", code: "TAC204", message: `Redundant self-assignment '${inst.dest} = ${inst.arg1}'.`, line: ln, column: 1, suggestion: "Remove this no-op instruction." });
      }
      for (const op of readVars(inst)) {
        if (!definedVars.has(op)) {
          diagnostics.push({ severity: "warning", phase: "semantic", code: "TAC205", message: `Variable '${op}' may be used before being assigned in this TAC stream.`, line: ln, column: 1, suggestion: `Assign an initial value to '${op}' before reading it.` });
          definedVars.add(op);
        }
      }
      if (inst.dest) definedVars.add(inst.dest);
      if (inst.kind === "goto" || inst.kind === "return") { afterTerm = true; termLine = ln; }
    });

    for (const [lbl, ln] of Object.entries(definedLabels)) {
      if (!referencedLabels.has(lbl)) {
        diagnostics.push({ severity: "info", phase: "ir", code: "TAC302", message: `Label '${lbl}' is never targeted by any jump instruction.`, line: ln, column: 1, suggestion: "Peephole optimization can remove unused labels." });
      }
    }

    return { instructions, diagnostics, tokens };
  }

  /* ---------- C-like Lexer, Parser, Semantic Analyzer & TAC Generator ---------- */
  function tokenizeCLike(source) {
    const tokens = [], diagnostics = [];
    let i = 0, line = 1, col = 1;
    const n = source.length;
    const adv = (cnt = 1) => {
      const s = source.slice(i, i + cnt);
      for (const ch of s) { if (ch === "\n") { line++; col = 1; } else col++; }
      i += cnt;
      return s;
    };
    while (i < n) {
      const ch = source[i];
      if (" \t\r\n".includes(ch)) { adv(); continue; }
      if (ch === "/" && source[i + 1] === "/") { while (i < n && source[i] !== "\n") adv(); continue; }
      if (ch === "/" && source[i + 1] === "*") {
        const sl = line, sc = col;
        adv(2);
        let closed = false;
        while (i < n) { if (source[i] === "*" && source[i + 1] === "/") { adv(2); closed = true; break; } adv(); }
        if (!closed) diagnostics.push({ severity: "error", phase: "lexical", code: "LEX001", message: "Unterminated block comment '/*'.", line: sl, column: sc, suggestion: "Add a closing '*/'." });
        continue;
      }
      if (/\d/.test(ch)) {
        const sl = line, sc = col;
        let num = "", hasDot = false, malformed = false;
        while (i < n && (/\d/.test(source[i]) || source[i] === ".")) {
          if (source[i] === ".") { if (hasDot) malformed = true; hasDot = true; }
          num += adv();
        }
        if (i < n && /[A-Za-z_]/.test(source[i])) {
          while (i < n && /[A-Za-z0-9_]/.test(source[i])) num += adv();
          diagnostics.push({ severity: "error", phase: "lexical", code: "LEX002", message: `Invalid numeric literal '${num}'.`, line: sl, column: sc, suggestion: "Identifiers cannot start with a digit." });
          continue;
        }
        if (malformed || num.endsWith(".")) {
          diagnostics.push({ severity: "error", phase: "lexical", code: "LEX003", message: `Malformed float '${num}'.`, line: sl, column: sc, suggestion: "Use at most one decimal point followed by digits." });
          continue;
        }
        tokens.push({ kind: hasDot ? "FLOAT" : "INT", value: num, line: sl, column: sc });
        continue;
      }
      if (/[A-Za-z_]/.test(ch)) {
        const sl = line, sc = col;
        let id = "";
        while (i < n && /[A-Za-z0-9_]/.test(source[i])) id += adv();
        tokens.push({ kind: KEYWORDS.has(id) ? "KEYWORD" : "IDENT", value: id, line: sl, column: sc });
        continue;
      }
      const two = source.slice(i, i + 2);
      if (["==", "!=", "<=", ">=", "&&", "||", "++", "--", "<<", ">>"].includes(two)) {
        tokens.push({ kind: "OP", value: two, line, column: col }); adv(2); continue;
      }
      if ("+-*/%<>=!&|^~".includes(ch)) { tokens.push({ kind: "OP", value: ch, line, column: col }); adv(); continue; }
      if ("(){};,".includes(ch)) { tokens.push({ kind: "PUNCT", value: ch, line, column: col }); adv(); continue; }
      diagnostics.push({ severity: "error", phase: "lexical", code: "LEX004", message: `Unexpected character '${ch}'.`, line, column: col, suggestion: "Remove this invalid character." });
      adv();
    }
    return { tokens, diagnostics };
  }

  const PREC = { "||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, "<=": 7, ">": 7, ">=": 7, "<<": 8, ">>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10 };

  function compileCLike(source) {
    const { tokens, diagnostics } = tokenizeCLike(source);
    let pos = 0;
    const peek = (o = 0) => tokens[pos + o] || null;
    const adv = () => tokens[pos++] || null;
    const match = (...vals) => { const t = peek(); if (t && vals.includes(t.value)) { pos++; return t; } return null; };
    const expect = (val, msg) => {
      const t = peek();
      if (t && t.value === val) { pos++; return t; }
      const ln = t ? t.line : (tokens.length ? tokens[tokens.length - 1].line : 1);
      const cl = t ? t.column : 1;
      diagnostics.push({ severity: "error", phase: "syntax", code: "SYN001", message: msg || `Expected '${val}' but found ${t ? `'${t.value}'` : "end of file"}.`, line: ln, column: cl, suggestion: `Insert '${val}'.` });
      return null;
    };
    const sync = () => {
      while (peek()) {
        const t = peek();
        if (t.value === ";") { adv(); return; }
        if (t.value === "}" || (t.kind === "KEYWORD" && ["int", "float", "bool", "void", "if", "while", "for", "return", "print"].includes(t.value))) return;
        adv();
      }
    };

    const parseUnary = () => {
      const t = peek();
      if (t && ["-", "!", "~"].includes(t.value)) {
        adv();
        const opnd = parseUnary();
        return opnd ? { kind: "UnOp", line: t.line, op: t.value, operand: opnd } : null;
      }
      if (!t) return null;
      if (t.kind === "INT") { adv(); return { kind: "Literal", line: t.line, value: t.value, lit_type: "int" }; }
      if (t.kind === "FLOAT") { adv(); return { kind: "Literal", line: t.line, value: t.value, lit_type: "float" }; }
      if (t.kind === "KEYWORD" && (t.value === "true" || t.value === "false")) { adv(); return { kind: "Literal", line: t.line, value: t.value === "true" ? "1" : "0", lit_type: "bool" }; }
      if (t.kind === "IDENT") {
        adv();
        if (match("(")) {
          const args = [];
          if (peek() && peek().value !== ")") {
            do { const a = parseExpr(); if (a) args.push(a); } while (match(","));
          }
          expect(")");
          return { kind: "Call", line: t.line, name: t.value, args };
        }
        return { kind: "Var", line: t.line, name: t.value };
      }
      if (t.value === "(") { adv(); const e = parseExpr(); expect(")", "Unclosed parenthesis '('."); return e; }
      diagnostics.push({ severity: "error", phase: "syntax", code: "SYN007", message: `Unexpected token '${t.value}' in expression.`, line: t.line, column: t.column });
      return null;
    };

    const parseBin = (minP) => {
      let left = parseUnary();
      if (!left) return null;
      while (peek() && PREC[peek().value] >= minP) {
        const opTok = adv();
        const right = parseBin(PREC[opTok.value] + 1);
        if (!right) break;
        left = { kind: "BinOp", line: opTok.line, op: opTok.value, left, right };
      }
      return left;
    };
    const parseExpr = () => parseBin(0);

    const parseAssignLike = () => {
      const nameTok = adv(), opTok = adv();
      if (!nameTok || !opTok) return null;
      if (opTok.value === "++" || opTok.value === "--") {
        return { kind: "Assign", line: nameTok.line, name: nameTok.value, value: { kind: "BinOp", line: opTok.line, op: opTok.value === "++" ? "+" : "-", left: { kind: "Var", line: nameTok.line, name: nameTok.value }, right: { kind: "Literal", line: opTok.line, value: "1", lit_type: "int" } } };
      }
      return { kind: "Assign", line: nameTok.line, name: nameTok.value, value: parseExpr() };
    };

    const parseVarDecl = () => {
      const typeTok = adv();
      const decls = [];
      do {
        const nt = peek();
        if (!nt || nt.kind !== "IDENT") { sync(); return null; }
        adv();
        const init = match("=") ? parseExpr() : null;
        decls.push({ kind: "VarDecl", line: nt.line, var_type: typeTok.value, name: nt.value, init });
      } while (match(","));
      expect(";", "Missing semicolon ';' at end of variable declaration.");
      return decls.length === 1 ? decls[0] : { kind: "MultiVarDecl", line: typeTok.line, decls };
    };

    const parseBlock = () => {
      const br = expect("{", "Expected '{' to open block.");
      const body = [];
      while (peek() && peek().value !== "}") {
        const b = pos;
        const s = parseStmt();
        if (s) body.push(s);
        if (pos === b) adv();
      }
      expect("}", "Expected '}' to close block.");
      return { kind: "Block", line: br ? br.line : 1, body };
    };

    const parseStmt = () => {
      const t = peek();
      if (!t) return null;
      if (t.value === "{") return parseBlock();
      if (t.value === ";") { adv(); return null; }
      if (t.kind === "KEYWORD" && ["int", "float", "bool"].includes(t.value)) return parseVarDecl();
      if (t.kind === "KEYWORD" && t.value === "if") {
        adv(); expect("("); const cond = parseExpr(); expect(")");
        const thenB = parseStmt();
        const elseB = match("else") ? parseStmt() : null;
        return { kind: "If", line: t.line, cond, then: thenB, else: elseB };
      }
      if (t.kind === "KEYWORD" && t.value === "while") {
        adv(); expect("("); const cond = parseExpr(); expect(")");
        return { kind: "While", line: t.line, cond, body: parseStmt() };
      }
      if (t.kind === "KEYWORD" && t.value === "for") {
        adv(); expect("(");
        let init = null;
        if (peek() && peek().value !== ";") {
          if (peek().kind === "KEYWORD" && ["int", "float", "bool"].includes(peek().value)) init = parseVarDecl();
          else { init = parseAssignLike(); expect(";"); }
        } else match(";");
        const cond = peek() && peek().value !== ";" ? parseExpr() : null;
        expect(";");
        const update = peek() && peek().value !== ")" ? parseAssignLike() : null;
        expect(")");
        return { kind: "For", line: t.line, init, cond, update, body: parseStmt() };
      }
      if (t.kind === "KEYWORD" && t.value === "return") {
        adv();
        const val = peek() && peek().value !== ";" ? parseExpr() : null;
        expect(";", "Missing semicolon ';' after 'return'.");
        return { kind: "Return", line: t.line, value: val };
      }
      if (t.kind === "KEYWORD" && t.value === "print") {
        adv(); expect("("); const val = parseExpr(); expect(")"); expect(";");
        return { kind: "Print", line: t.line, value: val };
      }
      if (t.kind === "IDENT" && peek(1) && ["=", "++", "--"].includes(peek(1).value)) {
        const node = parseAssignLike();
        expect(";", "Missing semicolon ';' after statement.");
        return node;
      }
      const expr = parseExpr();
      if (expr) { expect(";"); return { kind: "ExprStmt", line: expr.line, expr }; }
      sync();
      return null;
    };

    const body = [];
    while (peek()) {
      const b = pos;
      const t0 = peek(), t1 = peek(1), t2 = peek(2);
      if (t0 && t0.kind === "KEYWORD" && ["int", "float", "bool", "void"].includes(t0.value) && t1 && t1.kind === "IDENT" && t2 && t2.value === "(") {
        adv(); adv(); expect("(");
        const params = [];
        if (peek() && peek().value !== ")") {
          do {
            const pt = adv(), pn = adv();
            if (pt && pn) params.push({ type: pt.value, name: pn.value });
          } while (match(","));
        }
        expect(")");
        body.push({ kind: "FunctionDecl", line: t0.line, return_type: t0.value, name: t1.value, params, body: parseBlock() });
      } else {
        const s = parseStmt();
        if (s) body.push(s);
      }
      if (pos === b) adv();
    }
    const ast = { kind: "Program", line: 1, body };

    // Semantic analysis
    const scopes = [{}];
    const push = () => scopes.push({});
    const pop = () => {
      const sc = scopes.pop();
      for (const sym of Object.values(sc)) {
        if (!sym.used) diagnostics.push({ severity: "warning", phase: "semantic", code: "SEM201", message: `Unused variable '${sym.name}' declared on line ${sym.line}.`, line: sym.line, column: 1, suggestion: `Remove '${sym.name}' or use it.` });
      }
    };
    const lookup = (n) => { for (let i = scopes.length - 1; i >= 0; i--) if (scopes[i][n]) return scopes[i][n]; return null; };
    const allNames = () => scopes.flatMap((s) => Object.keys(s));
    const evalConst = (node) => {
      if (!node) return null;
      if (node.kind === "Literal") return Number(node.value);
      if (node.kind === "UnOp") {
        const v = evalConst(node.operand);
        if (v === null) return null;
        return node.op === "-" ? -v : node.op === "!" ? (v ? 0 : 1) : null;
      }
      if (node.kind === "BinOp") {
        const l = evalConst(node.left), r = evalConst(node.right);
        if (l === null || r === null) return null;
        switch (node.op) {
          case "+": return l + r; case "-": return l - r; case "*": return l * r;
          case "/": return r === 0 ? null : l / r; case "%": return r === 0 ? null : l % r;
          case "==": return l === r ? 1 : 0; case "!=": return l !== r ? 1 : 0;
          case "<": return l < r ? 1 : 0; case "<=": return l <= r ? 1 : 0;
          case ">": return l > r ? 1 : 0; case ">=": return l >= r ? 1 : 0;
          case "&&": return l && r ? 1 : 0; case "||": return l || r ? 1 : 0;
        }
      }
      return null;
    };
    const visitExpr = (node) => {
      if (!node) return;
      if (node.kind === "Var") {
        const sym = lookup(node.name);
        if (!sym) {
          const sug = suggestCloseName(node.name, allNames());
          diagnostics.push({ severity: "error", phase: "semantic", code: "SEM103", message: `Use of undeclared variable '${node.name}'.`, line: node.line, column: 1, suggestion: sug || `Declare '${node.name}' before using it.` });
          return;
        }
        sym.used = true;
        if (!sym.initialized) diagnostics.push({ severity: "warning", phase: "semantic", code: "SEM205", message: `Variable '${node.name}' may be used before initialization.`, line: node.line, column: 1, suggestion: `Initialize '${node.name}' when declaring it.` });
      } else if (node.kind === "UnOp") visitExpr(node.operand);
      else if (node.kind === "BinOp") {
        visitExpr(node.left); visitExpr(node.right);
        if ((node.op === "/" || node.op === "%") && evalConst(node.right) === 0) {
          diagnostics.push({ severity: "error", phase: "semantic", code: "SEM104", message: `Division or modulo by zero detected in '${node.op}' expression.`, line: node.line, column: 1, suggestion: "Change the divisor to a non-zero expression." });
        }
      } else if (node.kind === "Call") node.args.forEach(visitExpr);
    };
    const visitStmt = (node) => {
      if (!node) return false;
      if (node.kind === "FunctionDecl") {
        push();
        node.params.forEach((p) => { scopes[scopes.length - 1][p.name] = { name: p.name, line: node.line, initialized: true, used: true }; });
        visitStmt(node.body); pop(); return false;
      }
      if (node.kind === "Block") {
        push(); let ret = false, warned = false;
        for (const s of node.body) {
          if (ret && !warned) { diagnostics.push({ severity: "warning", phase: "semantic", code: "SEM202", message: "Unreachable code after 'return' statement.", line: s.line, column: 1, suggestion: "Remove unreachable statements." }); warned = true; }
          if (visitStmt(s)) ret = true;
        }
        pop(); return ret;
      }
      if (node.kind === "MultiVarDecl") { node.decls.forEach(visitStmt); return false; }
      if (node.kind === "VarDecl") {
        const cur = scopes[scopes.length - 1];
        if (cur[node.name]) diagnostics.push({ severity: "error", phase: "semantic", code: "SEM101", message: `Variable '${node.name}' is already declared in this scope.`, line: node.line, column: 1 });
        if (node.init) visitExpr(node.init);
        cur[node.name] = { name: node.name, line: node.line, initialized: Boolean(node.init), used: false };
        return false;
      }
      if (node.kind === "Assign") {
        const sym = lookup(node.name);
        if (!sym) diagnostics.push({ severity: "error", phase: "semantic", code: "SEM102", message: `Assignment to undeclared variable '${node.name}'.`, line: node.line, column: 1, suggestion: suggestCloseName(node.name, allNames()) || `Declare '${node.name}' before use.` });
        visitExpr(node.value);
        if (sym) sym.initialized = true;
        return false;
      }
      if (node.kind === "If") {
        visitExpr(node.cond);
        const cv = evalConst(node.cond);
        if (cv !== null) diagnostics.push({ severity: "warning", phase: "semantic", code: "SEM203", message: `Constant condition in 'if' statement (always ${cv ? "true" : "false"}).`, line: node.line, column: 1, suggestion: "Dead code elimination can remove the unreachable branch." });
        const r1 = visitStmt(node.then), r2 = node.else ? visitStmt(node.else) : false;
        return r1 && r2;
      }
      if (node.kind === "While") {
        visitExpr(node.cond);
        if (evalConst(node.cond) === 0) diagnostics.push({ severity: "warning", phase: "semantic", code: "SEM204", message: "Loop condition is always false.", line: node.line, column: 1 });
        visitStmt(node.body); return false;
      }
      if (node.kind === "For") { push(); visitStmt(node.init); visitExpr(node.cond); visitStmt(node.update); visitStmt(node.body); pop(); return false; }
      if (node.kind === "Return") { visitExpr(node.value); return true; }
      if (node.kind === "Print") { visitExpr(node.value); return false; }
      if (node.kind === "ExprStmt") { visitExpr(node.expr); return false; }
      return false;
    };
    body.forEach(visitStmt);
    pop();

    // TAC generation
    const tac = [];
    let tid = 0, lid = 0;
    const newT = () => `t${++tid}`;
    const newL = () => `L${++lid}`;
    const genExpr = (node) => {
      if (!node) return "0";
      if (node.kind === "Literal") return String(node.value);
      if (node.kind === "Var") return node.name;
      if (node.kind === "UnOp") {
        const opnd = genExpr(node.operand);
        if (node.op === "-" && isNumber(opnd)) return fmtNum(-Number(opnd));
        const t = newT(); tac.push({ kind: "unop", dest: t, op: node.op, arg1: opnd, src_line: node.line }); return t;
      }
      if (node.kind === "BinOp") {
        const l = genExpr(node.left), r = genExpr(node.right);
        const t = newT(); tac.push({ kind: "binop", dest: t, op: node.op, arg1: l, arg2: r, src_line: node.line }); return t;
      }
      if (node.kind === "Call") {
        const args = node.args.map(genExpr);
        args.forEach((a) => tac.push({ kind: "param", arg1: a, src_line: node.line }));
        const t = newT(); tac.push({ kind: "call", dest: t, arg1: node.name, arg_count: args.length, src_line: node.line }); return t;
      }
      return "0";
    };
    const emitBranchFalse = (cond, target, line) => {
      if (!cond) return;
      if (cond.kind === "BinOp" && ["==", "!=", "<", "<=", ">", ">="].includes(cond.op)) {
        const l = genExpr(cond.left), r = genExpr(cond.right);
        tac.push({ kind: "if_false_goto", arg1: l, op: cond.op, arg2: r, label: target, src_line: line });
      } else {
        tac.push({ kind: "if_false_goto", arg1: genExpr(cond), label: target, src_line: line });
      }
    };
    const genStmt = (node) => {
      if (!node) return;
      if (node.kind === "FunctionDecl") return genStmt(node.body);
      if (node.kind === "Block") return node.body.forEach(genStmt);
      if (node.kind === "MultiVarDecl") return node.decls.forEach(genStmt);
      if (node.kind === "VarDecl" && node.init) { tac.push({ kind: "assign", dest: node.name, arg1: genExpr(node.init), src_line: node.line }); return; }
      if (node.kind === "Assign") { tac.push({ kind: "assign", dest: node.name, arg1: genExpr(node.value), src_line: node.line }); return; }
      if (node.kind === "Print") { tac.push({ kind: "print", arg1: genExpr(node.value), src_line: node.line }); return; }
      if (node.kind === "Return") { tac.push({ kind: "return", arg1: node.value ? genExpr(node.value) : null, src_line: node.line }); return; }
      if (node.kind === "ExprStmt") { genExpr(node.expr); return; }
      if (node.kind === "If") {
        const le = newL(), lend = node.else ? newL() : le;
        emitBranchFalse(node.cond, le, node.line);
        genStmt(node.then);
        if (node.else) {
          tac.push({ kind: "goto", label: lend, src_line: node.line });
          tac.push({ kind: "label", label: le, src_line: node.line });
          genStmt(node.else);
          tac.push({ kind: "label", label: lend, src_line: node.line });
        } else {
          tac.push({ kind: "label", label: le, src_line: node.line });
        }
        return;
      }
      if (node.kind === "While") {
        const ls = newL(), le = newL();
        tac.push({ kind: "label", label: ls, src_line: node.line });
        emitBranchFalse(node.cond, le, node.line);
        genStmt(node.body);
        tac.push({ kind: "goto", label: ls, src_line: node.line });
        tac.push({ kind: "label", label: le, src_line: node.line });
        return;
      }
      if (node.kind === "For") {
        if (node.init) genStmt(node.init);
        const ls = newL(), le = newL();
        tac.push({ kind: "label", label: ls, src_line: node.line });
        if (node.cond) emitBranchFalse(node.cond, le, node.line);
        if (node.body) genStmt(node.body);
        if (node.update) genStmt(node.update);
        tac.push({ kind: "goto", label: ls, src_line: node.line });
        tac.push({ kind: "label", label: le, src_line: node.line });
      }
    };
    body.forEach(genStmt);
    return { instructions: tac, diagnostics, tokens, ast };
  }

  /* ---------- CFG Builder ---------- */
  function buildCFG(instructions) {
    if (!instructions.length) return { blocks: [], edges: [], loops: [], entry: null, blockMap: {}, stats: { total_blocks: 0, reachable_blocks: 0, unreachable_blocks: 0, edges: 0, loops: 0 } };
    const leaders = new Set([0]), labelIdx = {};
    instructions.forEach((inst, i) => { if (inst.kind === "label" && inst.label) { labelIdx[inst.label] = i; leaders.add(i); } });
    instructions.forEach((inst, i) => {
      if (["goto", "if_goto", "if_false_goto"].includes(inst.kind)) {
        if (inst.label && labelIdx[inst.label] !== undefined) leaders.add(labelIdx[inst.label]);
        if (i + 1 < instructions.length) leaders.add(i + 1);
      } else if (inst.kind === "return" && i + 1 < instructions.length) leaders.add(i + 1);
    });
    const sorted = Array.from(leaders).sort((a, b) => a - b);
    const blocks = [], blockMap = {}, labelToBlock = {};
    sorted.forEach((start, idx) => {
      const end = idx + 1 < sorted.length ? sorted[idx + 1] : instructions.length;
      const slice = instructions.slice(start, end);
      const id = `B${idx}`;
      const b = { id, index: idx, start_idx: start, end_idx: end, label: slice[0]?.kind === "label" ? slice[0].label : null, rawInsts: slice, instructions: slice.map(formatInst), instruction_count: slice.length, preds: [], succs: [], reachable: false, dominators: [], in_loop: false, depth: 0, column: 0 };
      blocks.push(b); blockMap[id] = b;
      slice.forEach((x) => { if (x.kind === "label" && x.label) labelToBlock[x.label] = id; });
    });
    const edges = [], ekeys = new Set();
    const addEdge = (src, dst, kind) => {
      const k = `${src}|${dst}|${kind}`;
      if (ekeys.has(k)) return;
      ekeys.add(k); edges.push({ source: src, target: dst, kind, is_back_edge: false });
      if (!blockMap[src].succs.includes(dst)) blockMap[src].succs.push(dst);
      if (!blockMap[dst].preds.includes(src)) blockMap[dst].preds.push(src);
    };
    blocks.forEach((b, idx) => {
      const last = b.rawInsts[b.rawInsts.length - 1];
      const next = blocks[idx + 1]?.id || null;
      if (!last) return;
      if (last.kind === "goto") { if (labelToBlock[last.label]) addEdge(b.id, labelToBlock[last.label], "jump"); }
      else if (last.kind === "if_goto") { if (labelToBlock[last.label]) addEdge(b.id, labelToBlock[last.label], "branch_true"); if (next) addEdge(b.id, next, "branch_false"); }
      else if (last.kind === "if_false_goto") { if (labelToBlock[last.label]) addEdge(b.id, labelToBlock[last.label], "branch_false"); if (next) addEdge(b.id, next, "branch_true"); }
      else if (last.kind !== "return" && next) addEdge(b.id, next, "fallthrough");
    });
    // Reachability
    const entry = blocks[0].id;
    const q = [entry]; blockMap[entry].reachable = true;
    while (q.length) {
      const cur = q.shift();
      for (const nx of blockMap[cur].succs) if (!blockMap[nx].reachable) { blockMap[nx].reachable = true; q.push(nx); }
    }
    // Dominators
    const rids = blocks.filter((b) => b.reachable).map((b) => b.id);
    const dom = {};
    rids.forEach((id) => { dom[id] = id === entry ? new Set([entry]) : new Set(rids); });
    let ch = true;
    while (ch) {
      ch = false;
      for (const id of rids) {
        if (id === entry) continue;
        const rp = blockMap[id].preds.filter((p) => dom[p]);
        const nextDom = new Set([id]);
        if (rp.length) {
          for (const x of dom[rp[0]]) if (rp.every((p) => dom[p].has(x))) nextDom.add(x);
        }
        if (nextDom.size !== dom[id].size || Array.from(nextDom).some((x) => !dom[id].has(x))) { dom[id] = nextDom; ch = true; }
      }
    }
    blocks.forEach((b) => { b.dominators = b.reachable ? Array.from(dom[b.id]).sort((a, c) => Number(a.slice(1)) - Number(c.slice(1))) : []; });
    // Loops
    const loops = [];
    for (const e of edges) {
      if (dom[e.source] && dom[e.source].has(e.target)) {
        e.is_back_edge = true;
        const lset = new Set([e.target, e.source]), st = [e.source];
        while (st.length) {
          const cur = st.pop();
          for (const p of blockMap[cur].preds) if (!lset.has(p) && blockMap[p].reachable) { lset.add(p); st.push(p); }
        }
        const ordered = Array.from(lset).sort((a, c) => Number(a.slice(1)) - Number(c.slice(1)));
        ordered.forEach((id) => { blockMap[id].in_loop = true; });
        loops.push({ header: e.target, tail: e.source, blocks: ordered });
      }
    }
    // Layout
    const depth = { [entry]: 0 }, lq = [entry], vis = new Set([entry]);
    while (lq.length) {
      const cur = lq.shift();
      for (const e of edges) {
        if (e.source === cur && !e.is_back_edge && !vis.has(e.target)) { vis.add(e.target); depth[e.target] = depth[cur] + 1; lq.push(e.target); }
      }
    }
    let maxD = Math.max(0, ...Object.values(depth));
    blocks.forEach((b) => { if (depth[b.id] === undefined) depth[b.id] = ++maxD; b.depth = depth[b.id]; });
    const rows = {};
    blocks.forEach((b) => { (rows[b.depth] = rows[b.depth] || []).push(b); });
    Object.values(rows).forEach((arr) => arr.forEach((b, c) => { b.column = c; }));
    return {
      blocks, edges, loops, entry, blockMap,
      stats: { total_blocks: blocks.length, reachable_blocks: rids.length, unreachable_blocks: blocks.length - rids.length, edges: edges.length, loops: loops.length },
    };
  }

  /* ---------- Optimization Passes ---------- */
  function evalBin(op, as, bs) {
    if (!isNumber(as) || !isNumber(bs)) return null;
    const a = Number(as), b = Number(bs), bi = isIntLit(as) && isIntLit(bs);
    switch (op) {
      case "+": return fmtNum(a + b);
      case "-": return fmtNum(a - b);
      case "*": return fmtNum(a * b);
      case "/": return b === 0 ? null : fmtNum(bi ? Math.trunc(a / b) : a / b);
      case "%": return b === 0 ? null : fmtNum(a % b);
      case "==": return a === b ? "1" : "0";
      case "!=": return a !== b ? "1" : "0";
      case "<": return a < b ? "1" : "0";
      case "<=": return a <= b ? "1" : "0";
      case ">": return a > b ? "1" : "0";
      case ">=": return a >= b ? "1" : "0";
      case "&&": return a !== 0 && b !== 0 ? "1" : "0";
      case "||": return a !== 0 || b !== 0 ? "1" : "0";
      case "<<": return bi && b >= 0 && b <= 30 ? fmtNum(a << b) : null;
      case ">>": return bi && b >= 0 && b <= 30 ? fmtNum(a >> b) : null;
      case "&": return bi ? fmtNum(a & b) : null;
      case "|": return bi ? fmtNum(a | b) : null;
      case "^": return bi ? fmtNum(a ^ b) : null;
      default: return null;
    }
  }

  const pow2Exp = (n) => (n >= 2 && (n & (n - 1)) === 0 ? Math.round(Math.log2(n)) : null);

  function passConstantFolding(insts) {
    const out = [], changes = [];
    for (const inst of insts) {
      let cur = cloneInst(inst); const before = formatInst(cur);
      if (cur.kind === "binop") {
        const f = evalBin(cur.op, cur.arg1, cur.arg2);
        if (f !== null) {
          cur = { kind: "assign", dest: cur.dest, arg1: f, src_line: cur.src_line };
          changes.push({ pass_name: "constant_folding", rule: `Fold '${inst.arg1} ${inst.op} ${inst.arg2}'`, before, after: formatInst(cur), line: cur.src_line, explanation: `Constant expression evaluates to ${f} at compile time.` });
        }
      } else if (cur.kind === "unop" && isNumber(cur.arg1)) {
        const a = Number(cur.arg1);
        const f = cur.op === "-" ? fmtNum(-a) : cur.op === "!" ? (a ? "0" : "1") : cur.op === "~" && isIntLit(cur.arg1) ? fmtNum(~a) : null;
        if (f !== null) {
          cur = { kind: "assign", dest: cur.dest, arg1: f, src_line: cur.src_line };
          changes.push({ pass_name: "constant_folding", rule: `Fold '${inst.op}${inst.arg1}'`, before, after: formatInst(cur), line: cur.src_line, explanation: `Unary constant folds to ${f}.` });
        }
      } else if ((cur.kind === "if_goto" || cur.kind === "if_false_goto") && cur.op && cur.arg2 != null) {
        const f = evalBin(cur.op, cur.arg1, cur.arg2);
        if (f !== null) {
          cur = { kind: cur.kind, arg1: f, op: null, arg2: null, label: cur.label, src_line: cur.src_line };
          changes.push({ pass_name: "constant_folding", rule: "Fold branch condition", before, after: formatInst(cur), line: cur.src_line, explanation: `Branch condition is always ${f}.` });
        }
      }
      out.push(cur);
    }
    return { out, changes };
  }

  function passConstantProp(insts) {
    const out = [], changes = []; let consts = {};
    for (const inst of insts) {
      const cur = cloneInst(inst); const before = formatInst(cur);
      if (cur.kind === "label") { consts = {}; out.push(cur); continue; }
      const sub = (v) => (v && consts[v] !== undefined ? consts[v] : v);
      if (["assign", "unop", "param", "print", "return"].includes(cur.kind)) cur.arg1 = sub(cur.arg1);
      else if (["binop", "if_goto", "if_false_goto"].includes(cur.kind)) { cur.arg1 = sub(cur.arg1); cur.arg2 = sub(cur.arg2); }
      if (formatInst(cur) !== before) changes.push({ pass_name: "constant_propagation", rule: "Substitute known constant", before, after: formatInst(cur), line: cur.src_line, explanation: "Replaced variable with its known constant in this basic block." });
      if (cur.dest) { if (cur.kind === "assign" && isNumber(cur.arg1)) consts[cur.dest] = cur.arg1; else delete consts[cur.dest]; }
      out.push(cur);
      if (["goto", "if_goto", "if_false_goto", "return"].includes(cur.kind)) consts = {};
    }
    return { out, changes };
  }

  function passCopyProp(insts) {
    const out = [], changes = []; let copies = {};
    const resolve = (n) => { const seen = new Set(); let c = n; while (copies[c] && !seen.has(c)) { seen.add(c); c = copies[c]; } return c; };
    for (const inst of insts) {
      const cur = cloneInst(inst); const before = formatInst(cur);
      if (cur.kind === "label") { copies = {}; out.push(cur); continue; }
      const sub = (v) => (v && !isNumber(v) ? resolve(v) : v);
      if (["assign", "unop", "param", "print", "return"].includes(cur.kind)) cur.arg1 = sub(cur.arg1);
      else if (["binop", "if_goto", "if_false_goto"].includes(cur.kind)) { cur.arg1 = sub(cur.arg1); cur.arg2 = sub(cur.arg2); }
      if (formatInst(cur) !== before) changes.push({ pass_name: "copy_propagation", rule: "Propagate copy", before, after: formatInst(cur), line: cur.src_line, explanation: "Replaced variable with the source variable it was copied from." });
      if (cur.dest) {
        const nextCopies = {};
        for (const [k, v] of Object.entries(copies)) if (k !== cur.dest && v !== cur.dest) nextCopies[k] = v;
        copies = nextCopies;
        if (cur.kind === "assign" && cur.arg1 && !isNumber(cur.arg1) && cur.arg1 !== cur.dest) copies[cur.dest] = cur.arg1;
      }
      out.push(cur);
      if (["goto", "if_goto", "if_false_goto", "return"].includes(cur.kind)) copies = {};
    }
    return { out, changes };
  }

  function passAlgebraic(insts) {
    const out = [], changes = [];
    for (const inst of insts) {
      let cur = cloneInst(inst); const before = formatInst(cur);
      if (cur.kind === "binop") {
        const { arg1: a, op, arg2: b, dest, src_line } = cur;
        let rep = null, rule = null;
        if (op === "+" && b === "0") { rep = { kind: "assign", dest, arg1: a, src_line }; rule = "x + 0 -> x"; }
        else if (op === "+" && a === "0") { rep = { kind: "assign", dest, arg1: b, src_line }; rule = "0 + x -> x"; }
        else if (op === "-" && b === "0") { rep = { kind: "assign", dest, arg1: a, src_line }; rule = "x - 0 -> x"; }
        else if (op === "-" && a === "0") { rep = { kind: "unop", dest, op: "-", arg1: b, src_line }; rule = "0 - x -> -x"; }
        else if (op === "-" && a === b) { rep = { kind: "assign", dest, arg1: "0", src_line }; rule = "x - x -> 0"; }
        else if (op === "*" && b === "1") { rep = { kind: "assign", dest, arg1: a, src_line }; rule = "x * 1 -> x"; }
        else if (op === "*" && a === "1") { rep = { kind: "assign", dest, arg1: b, src_line }; rule = "1 * x -> x"; }
        else if (op === "*" && (a === "0" || b === "0")) { rep = { kind: "assign", dest, arg1: "0", src_line }; rule = "x * 0 -> 0"; }
        else if (op === "/" && b === "1") { rep = { kind: "assign", dest, arg1: a, src_line }; rule = "x / 1 -> x"; }
        else if (op === "/" && a === b && a !== "0") { rep = { kind: "assign", dest, arg1: "1", src_line }; rule = "x / x -> 1"; }
        else if (op === "%" && b === "1") { rep = { kind: "assign", dest, arg1: "0", src_line }; rule = "x % 1 -> 0"; }
        else if (op === "&&" && b === "1") { rep = { kind: "assign", dest, arg1: a, src_line }; rule = "x && 1 -> x"; }
        else if (op === "&&" && a === "1") { rep = { kind: "assign", dest, arg1: b, src_line }; rule = "1 && x -> x"; }
        else if (op === "&&" && (a === "0" || b === "0")) { rep = { kind: "assign", dest, arg1: "0", src_line }; rule = "x && 0 -> 0"; }
        else if (op === "||" && b === "0") { rep = { kind: "assign", dest, arg1: a, src_line }; rule = "x || 0 -> x"; }
        else if (op === "||" && a === "0") { rep = { kind: "assign", dest, arg1: b, src_line }; rule = "0 || x -> x"; }
        else if (op === "||" && (a === "1" || b === "1")) { rep = { kind: "assign", dest, arg1: "1", src_line }; rule = "x || 1 -> 1"; }
        else if (op === "^" && b === "0") { rep = { kind: "assign", dest, arg1: a, src_line }; rule = "x ^ 0 -> x"; }
        else if (op === "^" && a === b) { rep = { kind: "assign", dest, arg1: "0", src_line }; rule = "x ^ x -> 0"; }
        else if (op === "|" && b === "0") { rep = { kind: "assign", dest, arg1: a, src_line }; rule = "x | 0 -> x"; }
        else if (op === "&" && b === "0") { rep = { kind: "assign", dest, arg1: "0", src_line }; rule = "x & 0 -> 0"; }
        else if (op === "<<" && b === "0") { rep = { kind: "assign", dest, arg1: a, src_line }; rule = "x << 0 -> x"; }
        else if (op === ">>" && b === "0") { rep = { kind: "assign", dest, arg1: a, src_line }; rule = "x >> 0 -> x"; }
        if (rep) {
          cur = rep;
          changes.push({ pass_name: "algebraic_simplification", rule, before, after: formatInst(cur), line: src_line, explanation: `Applied algebraic identity '${rule}'.` });
        }
      }
      out.push(cur);
    }
    return { out, changes };
  }

  function passStrengthReduction(insts) {
    const out = [], changes = [];
    for (const inst of insts) {
      let cur = cloneInst(inst); const before = formatInst(cur);
      if (cur.kind === "binop" && cur.op === "*") {
        const [v, ns] = isIntLit(cur.arg2) ? [cur.arg1, cur.arg2] : [cur.arg2, cur.arg1];
        if (isIntLit(ns) && !isNumber(v)) {
          const kv = Number(ns);
          if (kv === 2) {
            cur = { kind: "binop", dest: cur.dest, op: "+", arg1: v, arg2: v, src_line: cur.src_line };
            changes.push({ pass_name: "strength_reduction", rule: "x * 2 -> x + x", before, after: formatInst(cur), line: cur.src_line, explanation: "Replaced multiplication by 2 with self-addition." });
          } else {
            const exp = pow2Exp(kv);
            if (exp !== null) {
              cur = { kind: "binop", dest: cur.dest, op: "<<", arg1: v, arg2: String(exp), src_line: cur.src_line };
              changes.push({ pass_name: "strength_reduction", rule: `x * ${kv} -> x << ${exp}`, before, after: formatInst(cur), line: cur.src_line, explanation: `Replaced multiply by 2^${exp} with left shift.` });
            }
          }
        }
      } else if (cur.kind === "binop" && cur.op === "/" && !isNumber(cur.arg1) && isIntLit(cur.arg2)) {
        const kv = Number(cur.arg2), exp = pow2Exp(kv);
        if (exp !== null) {
          cur = { kind: "binop", dest: cur.dest, op: ">>", arg1: cur.arg1, arg2: String(exp), src_line: cur.src_line };
          changes.push({ pass_name: "strength_reduction", rule: `x / ${kv} -> x >> ${exp}`, before, after: formatInst(cur), line: cur.src_line, explanation: `Replaced divide by 2^${exp} with right shift.` });
        }
      }
      out.push(cur);
    }
    return { out, changes };
  }

  function passCSE(insts) {
    const out = [], changes = []; let avail = {}, v2e = {};
    const makeKey = (i) => {
      if (i.kind === "binop") {
        let a1 = i.arg1, a2 = i.arg2;
        if (COMMUTATIVE_OPS.has(i.op) && a1 > a2) [a1, a2] = [a2, a1];
        return `binop|${i.op}|${a1}|${a2}`;
      }
      if (i.kind === "unop") return `unop|${i.op}|${i.arg1}`;
      return null;
    };
    const inval = (v) => {
      if (v2e[v]) { const k = v2e[v]; delete v2e[v]; if (avail[k] === v) delete avail[k]; }
      for (const k of Object.keys(avail)) {
        const ops = k.split("|").slice(2);
        if (ops.includes(v)) { const h = avail[k]; delete avail[k]; delete v2e[h]; }
      }
    };
    for (const inst of insts) {
      let cur = cloneInst(inst); const before = formatInst(cur);
      if (cur.kind === "label") { avail = {}; v2e = {}; out.push(cur); continue; }
      const key = makeKey(cur);
      if (key && avail[key]) {
        const h = avail[key];
        cur = { kind: "assign", dest: cur.dest, arg1: h, src_line: cur.src_line };
        changes.push({ pass_name: "cse", rule: "Reuse available expression", before, after: formatInst(cur), line: cur.src_line, explanation: `Expression already computed in '${h}' in this block.` });
        if (cur.dest) inval(cur.dest);
      } else {
        if (cur.dest) inval(cur.dest);
        if (key && cur.dest && !key.split("|").slice(2).includes(cur.dest)) { avail[key] = cur.dest; v2e[cur.dest] = key; }
      }
      out.push(cur);
      if (["goto", "if_goto", "if_false_goto", "return"].includes(cur.kind)) { avail = {}; v2e = {}; }
    }
    return { out, changes };
  }

  function passLICM(insts) {
    if (!insts.length) return { out: insts, changes: [] };
    const cfg = buildCFG(insts);
    if (!cfg.loops.length) return { out: insts.map(cloneInst), changes: [] };
    const changes = [], hoisted = new Set(), insertions = {};
    for (const loop of cfg.loops) {
      const hdr = cfg.blockMap[loop.header];
      const lblks = loop.blocks.map((id) => cfg.blockMap[id]);
      const ldefs = new Set(), dcnt = {};
      lblks.forEach((b) => b.rawInsts.forEach((i) => { if (i.dest) { ldefs.add(i.dest); dcnt[i.dest] = (dcnt[i.dest] || 0) + 1; } }));
      const invVars = new Set(), hlist = [];
      for (const b of lblks) {
        b.rawInsts.forEach((inst, off) => {
          const gidx = b.start_idx + off;
          if (hoisted.has(gidx) || !["binop", "unop", "assign"].includes(inst.kind) || !inst.dest || dcnt[inst.dest] !== 1) return;
          if (inst.kind === "binop" && (inst.op === "/" || inst.op === "%") && !(isNumber(inst.arg2) && Number(inst.arg2) !== 0)) return;
          if (b.id === hdr.id && off === 0) return;
          if (readVars(inst).every((op) => !ldefs.has(op) || invVars.has(op))) {
            hoisted.add(gidx); invVars.add(inst.dest); hlist.push(cloneInst(inst));
            changes.push({ pass_name: "licm", rule: `Hoist invariant out of loop ${loop.header}`, before: formatInst(inst), after: `[before ${loop.header}] ${formatInst(inst)}`, line: inst.src_line, explanation: `Operands are invariant across loop ${loop.header}.` });
          }
        });
      }
      if (hlist.length) (insertions[hdr.start_idx] = insertions[hdr.start_idx] || []).push(...hlist);
    }
    if (!changes.length) return { out: insts.map(cloneInst), changes: [] };
    const out = [];
    insts.forEach((inst, i) => {
      if (insertions[i]) out.push(...insertions[i]);
      if (!hoisted.has(i)) out.push(cloneInst(inst));
    });
    return { out, changes };
  }

  function passDCE(insts) {
    const changes = [];
    let work = [];
    for (const inst of insts) {
      if ((inst.kind === "if_goto" || inst.kind === "if_false_goto") && !inst.op && isNumber(inst.arg1)) {
        const val = Number(inst.arg1);
        const taken = inst.kind === "if_goto" ? val !== 0 : val === 0;
        if (taken) {
          const g = { kind: "goto", label: inst.label, src_line: inst.src_line };
          changes.push({ pass_name: "dead_code_elimination", rule: "Always-taken branch -> goto", before: formatInst(inst), after: formatInst(g), line: inst.src_line, explanation: "Condition is always true." });
          work.push(g);
        } else {
          changes.push({ pass_name: "dead_code_elimination", rule: "Remove never-taken branch", before: formatInst(inst), after: "(removed)", line: inst.src_line, explanation: "Condition is always false." });
        }
      } else work.push(cloneInst(inst));
    }
    if (!work.length) return { out: work, changes };
    let cfg = buildCFG(work);
    const keepIdx = new Set();
    cfg.blocks.forEach((b) => {
      if (b.reachable) for (let i = b.start_idx; i < b.end_idx; i++) keepIdx.add(i);
      else b.rawInsts.forEach((x) => changes.push({ pass_name: "dead_code_elimination", rule: `Remove unreachable block ${b.id}`, before: formatInst(x), after: "(removed)", line: x.src_line, explanation: `Block ${b.id} is unreachable.` }));
    });
    work = work.filter((_, i) => keepIdx.has(i));
    if (!work.length) return { out: work, changes };

    cfg = buildCFG(work);
    const liveIn = {}, liveOut = {}, useM = {}, defM = {};
    cfg.blocks.forEach((b) => {
      liveIn[b.id] = new Set(); liveOut[b.id] = new Set();
      const u = new Set(), d = new Set();
      b.rawInsts.forEach((x) => { readVars(x).forEach((v) => { if (!d.has(v)) u.add(v); }); if (x.dest) d.add(x.dest); });
      useM[b.id] = u; defM[b.id] = d;
    });
    const hasOut = work.some((x) => x.kind === "print" || x.kind === "return");
    const userVars = new Set(work.filter((x) => x.dest && !isTempVar(x.dest)).map((x) => x.dest));
    let ch = true;
    while (ch) {
      ch = false;
      for (let i = cfg.blocks.length - 1; i >= 0; i--) {
        const b = cfg.blocks[i];
        const no = new Set();
        b.succs.forEach((s) => liveIn[s].forEach((v) => no.add(v)));
        if (!b.succs.length && !hasOut) userVars.forEach((v) => no.add(v));
        const ni = new Set(useM[b.id]);
        no.forEach((v) => { if (!defM[b.id].has(v)) ni.add(v); });
        if (no.size !== liveOut[b.id].size || ni.size !== liveIn[b.id].size) { liveOut[b.id] = no; liveIn[b.id] = ni; ch = true; }
      }
    }
    const mask = work.map(() => true);
    cfg.blocks.forEach((b) => {
      const live = new Set(liveOut[b.id]);
      for (let off = b.rawInsts.length - 1; off >= 0; off--) {
        const inst = b.rawInsts[off], gi = b.start_idx + off;
        if (["assign", "binop", "unop"].includes(inst.kind) && inst.dest && !live.has(inst.dest)) {
          if (inst.kind === "binop" && (inst.op === "/" || inst.op === "%") && isNumber(inst.arg2) && Number(inst.arg2) === 0) continue;
          mask[gi] = false;
          changes.push({ pass_name: "dead_code_elimination", rule: `Remove dead assignment to '${inst.dest}'`, before: formatInst(inst), after: "(removed)", line: inst.src_line, explanation: `Assigned value in '${inst.dest}' is never read.` });
          continue;
        }
        if (inst.dest) live.delete(inst.dest);
        readVars(inst).forEach((v) => live.add(v));
      }
    });
    return { out: work.filter((_, i) => mask[i]), changes };
  }

  function passPeephole(insts) {
    const changes = [];
    let work = insts.filter((inst) => {
      if (inst.kind === "assign" && inst.dest === inst.arg1) {
        changes.push({ pass_name: "peephole", rule: "Remove self-assignment", before: formatInst(inst), after: "(removed)", line: inst.src_line, explanation: "Self-assignment is a no-op." });
        return false;
      }
      return true;
    }).map(cloneInst);

    const redir = {};
    for (let i = 0; i < work.length - 1; i++) {
      if (work[i].kind === "label" && work[i].label) {
        let j = i + 1;
        while (j < work.length && work[j].kind === "label") j++;
        if (j < work.length && work[j].kind === "goto" && work[j].label && work[j].label !== work[i].label) redir[work[i].label] = work[j].label;
      }
    }
    const resolveL = (l) => { const s = new Set(); let c = l; while (redir[c] && !s.has(c)) { s.add(c); c = redir[c]; } return c; };
    work.forEach((inst) => {
      if (["goto", "if_goto", "if_false_goto"].includes(inst.kind) && inst.label) {
        const nl = resolveL(inst.label);
        if (nl !== inst.label) {
          const b = formatInst(inst); inst.label = nl;
          changes.push({ pass_name: "peephole", rule: "Thread jump-to-jump", before: b, after: formatInst(inst), line: inst.src_line, explanation: `Redirected jump directly to '${nl}'.` });
        }
      }
    });

    const step3 = [];
    for (let i = 0; i < work.length; i++) {
      if (i + 2 < work.length && (work[i].kind === "if_false_goto" || work[i].kind === "if_goto") && work[i + 1].kind === "goto" && work[i + 2].kind === "label" && work[i].label === work[i + 2].label) {
        const br = work[i], gt = work[i + 1];
        const nb = { ...br, kind: br.kind === "if_false_goto" ? "if_goto" : "if_false_goto", label: gt.label };
        changes.push({ pass_name: "peephole", rule: "Invert branch to eliminate goto", before: `${formatInst(br)}; ${formatInst(gt)}`, after: formatInst(nb), line: br.src_line, explanation: "Flipped branch condition to drop extra goto." });
        step3.push(nb); i++;
      } else step3.push(work[i]);
    }
    work = step3;
    work = work.filter((inst, idx) => {
      if (inst.kind === "goto" && inst.label) {
        for (let j = idx + 1; j < work.length && work[j].kind === "label"; j++) {
          if (work[j].label === inst.label) {
            changes.push({ pass_name: "peephole", rule: "Remove redundant jump", before: formatInst(inst), after: "(removed)", line: inst.src_line, explanation: `Falls through directly to '${inst.label}'.` });
            return false;
          }
        }
      }
      return true;
    });
    const used = new Set(work.filter((x) => ["goto", "if_goto", "if_false_goto"].includes(x.kind) && x.label).map((x) => x.label));
    work = work.filter((inst) => {
      if (inst.kind === "label" && inst.label && !used.has(inst.label)) {
        changes.push({ pass_name: "peephole", rule: `Remove unused label '${inst.label}'`, before: formatInst(inst), after: "(removed)", line: inst.src_line, explanation: "Label is never jumped to." });
        return false;
      }
      return true;
    });
    return { out: work, changes };
  }

  const PASS_FN = {
    constant_folding: passConstantFolding,
    constant_propagation: passConstantProp,
    copy_propagation: passCopyProp,
    algebraic_simplification: passAlgebraic,
    strength_reduction: passStrengthReduction,
    cse: passCSE,
    licm: passLICM,
    dead_code_elimination: passDCE,
    peephole: passPeephole,
  };

  function estimateCycles(insts) {
    let t = 0;
    for (const i of insts) {
      if (i.kind === "label") continue;
      if (i.kind === "binop") t += i.op === "/" || i.op === "%" ? 10 : i.op === "*" ? 3 : 1;
      else if (["goto", "if_goto", "if_false_goto"].includes(i.kind)) t += 2;
      else if (i.kind === "call") t += 5;
      else if (i.kind === "print") t += 4;
      else t += 1;
    }
    return t;
  }

  function countTemps(insts) {
    const s = new Set();
    insts.forEach((i) => [i.dest, i.arg1, i.arg2].forEach((v) => { if (isTempVar(v)) s.add(v); }));
    return s.size;
  }

  function computeDiff(a, b) {
    const m = a.length, n = b.length;
    const dp = Array.from({ length: m + 1 }, () => Array(n + 1).fill(0));
    for (let i = m - 1; i >= 0; i--) {
      for (let j = n - 1; j >= 0; j--) {
        dp[i][j] = a[i] === b[j] ? 1 + dp[i + 1][j + 1] : Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
    const diff = []; let i = 0, j = 0;
    while (i < m && j < n) {
      if (a[i] === b[j]) { diff.push({ type: "equal", old_line: i + 1, new_line: j + 1, old_text: a[i], new_text: b[j] }); i++; j++; }
      else if (dp[i + 1][j] >= dp[i][j + 1]) { diff.push({ type: "delete", old_line: i + 1, new_line: null, old_text: a[i], new_text: null }); i++; }
      else { diff.push({ type: "insert", old_line: null, new_line: j + 1, old_text: null, new_text: b[j] }); j++; }
    }
    while (i < m) { diff.push({ type: "delete", old_line: i + 1, new_line: null, old_text: a[i], new_text: null }); i++; }
    while (j < n) { diff.push({ type: "insert", old_line: null, new_line: j + 1, old_text: null, new_text: b[j] }); j++; }
    return diff;
  }

  function stripCFG(cfg) {
    return { blocks: cfg.blocks.map(({ rawInsts, ...rest }) => rest), edges: cfg.edges, loops: cfg.loops, entry: cfg.entry, stats: cfg.stats };
  }

  function analyze(payload) {
    const code = String(payload.code || "");
    const language = String(payload.language || "c_like").toLowerCase() === "tac" ? "tac" : "c_like";
    const optLevel = OPT_LEVEL_PRESETS[payload.opt_level] ? payload.opt_level : "O3";
    const selected = Array.isArray(payload.passes) ? payload.passes.filter((p) => PASS_FN[p]) : OPT_LEVEL_PRESETS[optLevel];
    const maxIters = Math.max(1, Math.min(Number(payload.max_iterations || 8), 20));

    let parsed;
    if (language === "tac") parsed = { ...parseTac(code), ast: null };
    else parsed = compileCLike(code);

    const original = parsed.instructions.map(cloneInst);
    const cfgBefore = buildCFG(original);
    let current = original.map(cloneInst);
    const passHistory = [], allChanges = [];
    let iters = 0, converged = true;

    if (selected.length) {
      converged = false;
      for (let it = 1; it <= maxIters; it++) {
        iters = it; let changed = false;
        for (const pid of selected) {
          const bTxt = current.map(formatInst);
          const { out, changes } = PASS_FN[pid](current);
          const aTxt = out.map(formatInst);
          if (changes.length || bTxt.join("\n") !== aTxt.join("\n")) {
            changed = true;
            const meta = PASS_CATALOG.find((p) => p.id === pid) || { name: pid, short: pid };
            passHistory.push({ iteration: it, pass_id: pid, pass_name: meta.name, pass_short: meta.short, changes_count: changes.length, changes, before: bTxt, after: aTxt });
            allChanges.push(...changes);
            current = out;
          }
        }
        if (!changed) { converged = true; break; }
      }
    }

    const cfgAfter = buildCFG(current);
    const origLines = original.map(formatInst), optLines = current.map(formatInst);
    const oExec = original.filter((i) => i.kind !== "label").length;
    const nExec = current.filter((i) => i.kind !== "label").length;
    const cb = estimateCycles(original), ca = estimateCycles(current);
    const sevRank = { error: 0, warning: 1, info: 2 };
    const diags = parsed.diagnostics.sort((a, b) => (sevRank[a.severity] ?? 3) - (sevRank[b.severity] ?? 3) || a.line - b.line);

    return {
      language, opt_level: optLevel, diagnostics: diags,
      diagnostic_counts: {
        errors: diags.filter((d) => d.severity === "error").length,
        warnings: diags.filter((d) => d.severity === "warning").length,
        info: diags.filter((d) => d.severity === "info").length,
        total: diags.length,
      },
      tokens: parsed.tokens.slice(0, 400), token_count: parsed.tokens.length, ast: parsed.ast,
      original_tac: origLines, optimized_tac: optLines,
      original_instructions: original.map((i) => ({ ...i, text: formatInst(i) })),
      optimized_instructions: current.map((i) => ({ ...i, text: formatInst(i) })),
      diff: computeDiff(origLines, optLines),
      pass_history: passHistory, changes: allChanges,
      cfg_before: stripCFG(cfgBefore), cfg_after: stripCFG(cfgAfter),
      metrics: {
        original_instructions: oExec, optimized_instructions: nExec, instructions_removed: oExec - nExec,
        reduction_percent: oExec > 0 ? Math.round(((oExec - nExec) / oExec) * 1000) / 10 : 0,
        original_lines: origLines.length, optimized_lines: optLines.length,
        original_temps: countTemps(original), optimized_temps: countTemps(current),
        original_blocks: cfgBefore.blocks.length, optimized_blocks: cfgAfter.blocks.length,
        unreachable_blocks_removed: cfgBefore.blocks.filter((b) => !b.reachable).length,
        loops_detected: cfgBefore.loops.length,
        estimated_cycles_before: cb, estimated_cycles_after: ca,
        cycle_reduction_percent: cb > 0 ? Math.round(((cb - ca) / cb) * 1000) / 10 : 0,
        total_transformations: allChanges.length, iterations_run: iters, converged,
      },
      enabled_passes: selected,
    };
  }

  /* LocalStorage history fallback */
  const HKEY = "opticore-local-history";
  const readHist = () => { try { return JSON.parse(localStorage.getItem(HKEY) || "[]"); } catch { return []; } };
  const writeHist = (arr) => localStorage.setItem(HKEY, JSON.stringify(arr.slice(0, 25)));

  window.ClientEngine = {
    health: () => ({ status: "ok", version: VERSION, passes: PASS_CATALOG, presets: OPT_LEVEL_PRESETS }),
    samples: () => ({ samples: SAMPLES }),
    analyze,
    history: {
      list: () => readHist(),
      add: (payload) => {
        const entry = {
          id: Math.random().toString(36).slice(2, 12),
          title: String(payload.title || "Untitled Snapshot").slice(0, 80),
          language: payload.language || "c_like",
          opt_level: payload.opt_level || "O3",
          code: String(payload.code || ""),
          metrics: payload.metrics || {},
          created_at: new Date().toISOString().replace(/\.\d{3}Z$/, "+00:00"),
        };
        const list = readHist();
        list.unshift(entry);
        writeHist(list);
        return entry;
      },
      remove: (id) => writeHist(readHist().filter((e) => e.id !== id)),
      clear: () => writeHist([]),
    },
  };
})();
