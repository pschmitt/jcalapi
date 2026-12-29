<p align="center">
  <img src="assets/logo.svg" width="128" height="128" alt="jcalapi logo: a calendar page with the letter j">
</p>

<h1 align="center">jcalapi</h1>

<p align="center">
  <a href="https://build.brkn.lol/badge/jcalapi"><img src="https://build.brkn.lol/badge/jcalapi.svg" alt="circus"></a>
</p>

<p align="center">
  A local calendar cache with a JSON API, for Google Calendar, Exchange and
  Confluence.
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/calendar-dark.png">
  <img src="docs/screenshots/calendar-light.png" alt="Week view with events from several calendars">
</picture>

## Features

- **Three calendar sources**: Google Calendar, Exchange and Confluence team
  calendars, merged into one list of events. See
  [`docs/configuration.md`](docs/configuration.md).
- **JSON API**: today, right now, tomorrow or any other day, for status bars,
  scripts and dashboards. See [`docs/api.md`](docs/api.md).
- **For calendar apps**: iCalendar (`.ics`) feeds for all calendars or a single
  one, and read-only CalDAV. See [API](docs/api.md#calendar-feeds).
- **`jcal` in the terminal**: today, the week or the next meeting, and a
  calendar to browse. See [`docs/cli.md`](docs/cli.md).
- **Local cache**: events are fetched every 5 minutes, and requests are
  answered from the cache instead of the calendar server.
- **Meeting links**: Zoom and Teams links are picked out of the location and
  description into `conference_url`.
- **Web page**: a read-only week view, a settings overview and ready-made API
  commands. See [`docs/web.md`](docs/web.md).
- **Optional password** for the API and the web page. See
  [`docs/configuration.md`](docs/configuration.md#password).
- **Google sign-in in the browser**, or an existing Google login from a file.
  See [`docs/google.md`](docs/google.md).

## Install

```sh
nix profile install github:pschmitt/jcalapi
```

For the NixOS and Home Manager modules, pip and the container image, see
[`docs/install.md`](docs/install.md).

## Quick start

```sh
export GOOGLE_CREDENTIALS=~/.config/jcalapi/google-credentials.json
jcalapi                                        # listens on 127.0.0.1:7042

curl -s http://localhost:7042/today            # the rest of today, as JSON
curl -s http://localhost:7042/now              # what is happening right now
curl -s http://localhost:7042/agenda/+3        # three days from now
curl -s -X POST http://localhost:7042/reload   # fetch the calendars again
```

In the terminal:

```sh
jcal                                           # the rest of today
jcal week                                      # Monday to Sunday
jcal join                                      # open the current meeting
jcal tui                                       # browse the calendar
```

Open <http://localhost:7042/> for the week view. If a calendar is missing,
<http://localhost:7042/settings/> names the settings it still needs.

> [!WARNING]
> Without a password, everybody who can reach the port can read your calendars.
> Set `JCALAPI_SECRET` before you let other machines connect, and use HTTPS: see
> [Password](docs/configuration.md#password).

## Documentation

| Topic | |
|---|---|
| [Installation](docs/install.md) | Nix, NixOS, Home Manager, pip and the container image |
| [Configuration](docs/configuration.md) | Every environment variable, with examples, and the password |
| [Google Calendar](docs/google.md) | Credentials files and the sign-in |
| [API](docs/api.md) | Endpoints, calendar feeds, CalDAV, event format and examples |
| [Terminal](docs/cli.md) | The `jcal` command and its calendar view |
| [Web page](docs/web.md) | Week view, settings and API pages |
| [Development](docs/development.md) | Setup, tests and formatting |

## License

[GPL-3.0-only](LICENSE)
