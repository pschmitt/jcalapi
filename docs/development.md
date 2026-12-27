# Development

```sh
git clone https://github.com/pschmitt/jcalapi.git
cd jcalapi
uv sync --group dev          # install jcalapi and the dev tools
uv run python -m jcalapi     # start it
uv run pytest                # run the tests
uv run black --check src tests
uv run flake8 --max-line-length 100 src tests
```

`nix develop` gives you a shell with Python, [uv](https://github.com/astral-sh/uv)
and the formatters. `nix build` builds the package and runs the tests.

The tests use made-up events and never contact a calendar server.
