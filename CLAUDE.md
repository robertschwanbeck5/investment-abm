# Notes for Claude

Conventions for contributing to the project are in CONTRIBUTING.md, which is
imported below. Follow these conventions whenever you add, change, move, or
document anything.

@CONTRIBUTING.md

The following rules are the most important.

- When you change a file in `source/`, keep its page in `docs/` and its test
  file in `tests/` in step with it. The three files keep matching paths, and the
  sections of the page stay current.
- Do not add packaging, such as a `pyproject.toml` file, a `setup.py` file, or
  an `__init__.py` file in `source/`.
- Do not edit `results/` or `products/` unless you are asked to. The docs do not
  refer to them.
- Run the tests from the repository root with `python -m pytest tests`, using
  the Python installation of the virtual environment in `.venv/`. When a test
  file cannot be loaded, pytest reports the file as an error and still runs the
  tests in the other files.
