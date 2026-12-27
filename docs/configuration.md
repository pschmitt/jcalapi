# Configuration

jcalapi is configured with environment variables.
[`.envrc-sample`](../.envrc-sample) has an example, and
<http://localhost:7042/settings/> shows what a running jcalapi uses.

A calendar source is on as soon as all its required variables are set.

## Google Calendar

| Variable | Default | |
|---|---|---|
| `GOOGLE_CREDENTIALS` | | Required. Path of the [credentials file](google.md) |
| `GOOGLE_CLIENT_FILE` | | OAuth client file for the sign-in button, if `GOOGLE_CREDENTIALS` is not one |
| `GOOGLE_TOKEN_FILE` | `google-token.json` next to `GOOGLE_CREDENTIALS` | Where the sign-in is stored |
| `GOOGLE_REDIRECT_URL` | from the request | Address of `/auth/google/callback` behind a reverse proxy |
| `GOOGLE_CALENDAR_REGEX` | all calendars | Only load calendars whose name matches, for example `^Work ` |

## Exchange

| Variable | Default | |
|---|---|---|
| `EXCHANGE_USERNAME` | | Required |
| `EXCHANGE_PASSWORD` | | Required |
| `EXCHANGE_EMAIL` | | Email address of the mailbox |
| `EXCHANGE_SHARED_INBOXES` | | Other mailboxes to load, separated by commas |
| `EXCHANGE_AUTODISCOVERY` | `true` | Find the server automatically |
| `EXCHANGE_SERVICE_ENDPOINT` | | Server to use without autodiscovery |
| `EXCHANGE_AUTH_TYPE` | | Authentication type, for example `NTLM` |
| `EXCHANGE_VERSION` | | Exchange version of the server |

## Confluence

| Variable | Default | |
|---|---|---|
| `CONFLUENCE_URL` | | Required, for example `https://confluence.example.com` |
| `CONFLUENCE_USERNAME` | | Required |
| `CONFLUENCE_PASSWORD` | | Required. Password or API token |
| `CONFLUENCE_CONVERT_EMAIL` | `false` | Convert the email addresses of attendees |

## General

| Variable | Default | |
|---|---|---|
| `HOST` | `127.0.0.1` | Address to listen on (`0.0.0.0` in the container image) |
| `PORT` | `7042` | Port to listen on |
| `WORKERS` | `2` | Number of worker processes |
| `PAST_DAYS_IMPORT` | `0` | Days before today to load |
| `FUTURE_DAYS_IMPORT` | `14` | Days after today to load |
| `LOG_LEVEL` | `INFO` | Log level |
| `JSON_LOGS` | `false` | Write the log as JSON |

The cache is in `$XDG_CACHE_HOME/jcalapi`, by default `~/.cache/jcalapi`.
