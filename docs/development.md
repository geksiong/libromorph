# Development

[← README](../README.md)

How to run the tests and update bundled libraries.

## Running Tests

pytest is a development dependency. With [uv](https://docs.astral.sh/uv/), `uv run` installs it into the project environment and runs the suite:

```bash
uv run pytest -v tests/test_libromorph.py
```

Without uv, install it yourself (`pip install pytest`) and run `pytest -v tests/test_libromorph.py`.

## Updating the Bundled Score Libraries

To pick up changes in musojianpu or abctabjs, run `npm install` in their checkouts and rebuild the bundled copies from source:

```bash
uv run --no-project --with fonttools --with brotli python tools/vendor_scores.py ../musojianpu ../abctabjs
```
