# Contributing to OptiCore

Thanks for your interest in improving **OptiCore**.

## Development Setup

No third-party dependencies are required—only **Python 3.10+**.

```bash
python -m backend.server
```

Open `http://127.0.0.1:8000` in your browser.

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## Adding a New Optimization Pass

1. Implement `pass_<name>(instructions)` in `backend/optimizer.py` returning `(new_instructions, list_of_OptChange)`.
2. Register the pass in `PASS_CATALOG`, `PASS_REGISTRY`, and the appropriate `OPT_LEVEL_PRESETS`.
3. Add unit tests in `tests/test_toolkit.py` covering both the transformation and edge cases (e.g., division by zero, block boundaries, side effects).
4. Submit a pull request with a clear description and sample input/output.
