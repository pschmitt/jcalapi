# Agent instructions

`jcalapi` is a local calendar cache with a JSON API and a small web page, for
Google Calendar, Exchange and Confluence. Preserve its API responses and cache
behavior when changing request handling or calendar parsing.

## Documentation

Read the matching page before you change something, and update it in the same
commit. The docs describe the project as it is; a change that makes a page
wrong is not finished.

| Page | Update it when you change |
|---|---|
| [`README.md`](README.md) | What jcalapi offers, the shortest install or the quick start. Keep it short, details go to `docs/` |
| [`docs/install.md`](docs/install.md) | Packaging, the container image, the NixOS or Home Manager module |
| [`docs/configuration.md`](docs/configuration.md) | An environment variable: its name, default or effect |
| [`docs/google.md`](docs/google.md) | Google credentials or the sign-in |
| [`docs/api.md`](docs/api.md) | An endpoint, a parameter or a field of the answer |
| [`docs/cli.md`](docs/cli.md) | The `jcal` command: a word, an option or a key |
| [`docs/web.md`](docs/web.md) | The web pages |
| [`docs/development.md`](docs/development.md) | Setup, tests or checks |

A new page needs a row here and in the README's table.

A new environment variable also belongs in `src/jcalapi/settings.py` (the
settings page), `.envrc-sample`, and, if people are likely to set it, in
`nix/module-common.nix`. Mark passwords as secret there, so they are never
shown.

If the calendar page looks different, retake `docs/screenshots/` in light and
dark. Use made-up events only, never a real calendar.

## Working and validation

- Setup and checks are in [`docs/development.md`](docs/development.md) and
  `pyproject.toml`.
- Add or update focused tests for API and caching changes; use local fixtures
  rather than live calendar services.
- Everything is behind `JCALAPI_SECRET` when it is set (`src/jcalapi/auth.py`).
  Do not add an address that bypasses it. The calendar feeds also accept a key
  of their own, which opens nothing else.
- The web page (`src/jcalapi/web/`) is plain HTML, CSS and JavaScript without a
  build step. Every button has an icon, and the header stays in the same place
  on all pages. `assets/logo.svg` and `src/jcalapi/web/icon.svg` are the same
  file.
- Before changing GitHub Actions, check whether [pschmitt/ci-workflows](https://github.com/pschmitt/ci-workflows) provides a reusable workflow or action. Preserve current behavior and check coverage, and use `@main` for shared workflow or action references.

- `jcal` (`src/jcalapi/cli.py`, `tui.py`, `views.py`) only talks to the API through
  `client.py`. It must not import `jcalapi.app`, which opens the cache. Pass
  event text through `clean()` before printing it: anybody can send an
  invitation. Take `docs/screenshots/tui.png` with made-up events only.
- A new `jcal` option, command or day also belongs in all three files of
  `src/jcalapi/completions/`. A test checks that none is missing.

## Release

The version is in `pyproject.toml`, `flake.nix` and `uv.lock`. Pushing a tag
such as `0.3.0`, without a `v`, publishes to PyPI.

## Nix

- Keep `packages.default` canonical and preserve the named `jcalapi` package
  output; do not add the legacy `defaultPackage` alias.
- Export modules through `nixosModules.default` (`nix/module.nix`) and
  `homeManagerModules.default` (`nix/module-hm.nix`). Options and everything
  they share are in `nix/module-common.nix`.
- Run Nix evaluation and builds on an `rworker`, never on the local host.
