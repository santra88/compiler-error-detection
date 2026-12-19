# OptiCore — Compiler Code Optimization & Error Detection Toolkit

[![Live Website](https://img.shields.io/badge/Live%20Website-GitHub%20Pages-22d3ee?style=for-the-badge&logo=github)](https://amanpramanik.github.io/compiler-error-detection/)
[![CI](https://github.com/AmanPramanik/compiler-error-detection/actions/workflows/ci.yml/badge.svg)](https://github.com/AmanPramanik/compiler-error-detection/actions/workflows/ci.yml)
[![Deploy Pages](https://github.com/AmanPramanik/compiler-error-detection/actions/workflows/pages.yml/badge.svg)](https://github.com/AmanPramanik/compiler-error-detection/actions/workflows/pages.yml)

**Open the Website:** **https://amanpramanik.github.io/compiler-error-detection/**  
**GitHub Repository:** **https://github.com/AmanPramanik/compiler-error-detection**

A full-stack, zero-dependency compiler engineering workbench for **Three-Address Code (TAC)** and **C-like source code**. Runs seamlessly both on **GitHub Pages** (built-in browser engine) and locally with the **Python backend**. Write code, catch lexical/syntax/semantic errors with line-level fix suggestions, run multi-pass IR optimizations, inspect pass-by-pass transformations, and visualize Control Flow Graphs (CFGs) in the browser.

## Features

### Dual Input Languages
- **C-like Source Code**: `int`, `float`, `bool`, `void`, functions, variables, `if`/`else`, `while`, `for`, `++`/`--`, `print()`, `return`, comments, and full operator precedence — lowered automatically to Three-Address Code (TAC).
- **Three-Address Code (TAC) IR**: Labels, copies, binary/unary operations, `goto`, `if` / `ifFalse` branches, `param`, `call`, `print`, and `return`.

### Compiler Error & Anomaly Detection
- **Lexical**: Unexpected characters, malformed floats, unterminated block comments.
- **Syntax**: Missing semicolons/parentheses/braces, malformed TAC statements, duplicate labels.
- **Semantic & IR**: Undeclared variables (with *"Did you mean…?"* suggestions), redeclarations, uninitialized reads, unused variables, division/modulo by zero, constant branch conditions, unreachable code after `return`/`goto`, undefined jump targets, self-assignments, and redundant jumps.

### 9 Real Optimization Passes (`O0` – `O3` + Custom Toggles)
1. **Constant Folding** — Compile-time evaluation of constant arithmetic, relational, and logical ops.
2. **Constant Propagation** — Forward propagation of known constants inside basic blocks.
3. **Copy Propagation** — Replaces copied variable uses with their source variable.
4. **Algebraic Simplification** — Identities (`x + 0`, `x * 1`, `x * 0`, `x - x`, `x && 1`, `x ^ x`, etc.).
5. **Strength Reduction** — Replaces integer multiply/divide by powers of 2 with shifts or adds.
6. **Common Subexpression Elimination (CSE)** — Reuses identical pure expressions within basic blocks (including commutative ops).
7. **Loop-Invariant Code Motion (LICM)** — Detects natural loops via dominators and hoists loop-invariant expressions before the loop header.
8. **Dead Code Elimination (DCE)** — Folds constant branches, removes unreachable CFG blocks, and drops dead assignments via backward liveness analysis.
9. **Peephole Optimization** — Removes self-assignments, threads jump-to-jump chains, inverts branch+goto pairs, eliminates redundant fallthrough jumps, and strips unused labels.

### Interactive Frontend Workbench
- Synchronized line-number gutter with clickable error/warning markers (`Ctrl+Enter` to run)
- Side-by-side Diff, Unified Diff, and Clean IR output views with Copy & Export `.tac`
- Pass-by-pass timeline showing every transformation and explanation
- Interactive SVG **Control Flow Graph** (Before/After toggle, zoom, loop back-edges, dead block highlights, block inspector with dominators)
- Token Stream table & AST JSON inspector
- Dark/Light theme toggle + local snapshot history drawer

## Quick Start

Only **Python 3.10+** is required (zero `pip` or `npm` installs).

```bash
python -m backend.server
```

Or on Windows: double-click `run.bat` (or run `.\run.ps1` in PowerShell).

Then open **http://127.0.0.1:8000** in your browser.

To use a custom port:
```bash
python -m backend.server --port 9000
```

## REST API

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/health` | Server status, version, available passes, and presets |
| `GET` | `/api/samples` | Curated C-like and TAC sample programs |
| `POST` | `/api/analyze` | Parse, detect errors, optimize IR, build CFGs, and return metrics |
| `GET` | `/api/history` | List saved optimization snapshots |
| `POST` | `/api/history` | Save a named snapshot |
| `DELETE` | `/api/history/<id>` | Delete a snapshot |
| `DELETE` | `/api/history` | Clear all saved snapshots |

Example `POST /api/analyze` body:
```json
{
  "language": "c_like",
  "opt_level": "O3",
  "code": "int main() { int a = 3 + 4; return a * 8; }"
}
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## GitHub Pages Deployment

This repo includes [pages.yml](.github/workflows/pages.yml) and a pure-JavaScript browser engine (`frontend/client_engine.js`) so the full toolkit runs directly at:

**https://amanpramanik.github.io/compiler-error-detection/**

To activate it once after pushing in GitHub Desktop:
1. Open **https://github.com/AmanPramanik/compiler-error-detection/settings/pages**
2. Under **Build and deployment → Source**, select **GitHub Actions**.
3. Wait ~1 minute for the **Deploy to GitHub Pages** action to turn green, then open **https://amanpramanik.github.io/compiler-error-detection/**.

You can also paste `https://amanpramanik.github.io/compiler-error-detection/` into your repository's **About → Website** field.

## Repository Structure

```text
compiler error detection/
├── .github/
│   ├── workflows/
│   │   ├── ci.yml                 # GitHub Actions CI test pipeline
│   │   └── pages.yml              # GitHub Pages auto-deployment workflow
│   └── ISSUE_TEMPLATE/bug_report.md
├── backend/
│   ├── server.py                  # ThreadingHTTPServer API & static server
│   ├── models.py                  # Shared TAC, Diagnostic, Token, OptChange models
│   ├── c_like_frontend.py         # Lexer, recursive-descent parser, semantic checker, TAC generator
│   ├── tac_parser.py              # TAC lexer, parser & validator
│   ├── optimizer.py               # 9-pass optimizer, diff & cost model
│   ├── cfg.py                     # Basic blocks, dominators, reachability & natural loops
│   ├── samples.py                 # Built-in C-like & TAC sample programs
│   └── history_store.py           # Local JSON snapshot store
├── frontend/
│   ├── index.html                 # Main UI layout
│   ├── styles.css                 # Dark/light IDE theme styles
│   ├── app.js                     # Application controller (auto-uses Python API or Browser Engine)
│   ├── client_engine.js           # Pure-JS compiler & optimizer engine for GitHub Pages
│   ├── diff_viewer.js             # Side-by-side / unified / clean IR diff renderer
│   └── cfg_viewer.js              # Interactive SVG CFG renderer
├── tests/
│   └── test_toolkit.py            # Automated unit & HTTP API test suite
├── .gitignore
├── CONTRIBUTING.md
├── LICENSE
├── README.md
├── run.bat
└── run.ps1
```

## License

MIT License — see [LICENSE](LICENSE).
