# Configuration

jcalapi reads its configuration from environment variables when it starts.
There is no configuration file. Restart jcalapi after a change.

- [`.envrc-sample`](../.envrc-sample) is a starting point.
- <http://localhost:7042/settings/> shows what a running jcalapi uses, and what
  a calendar source still needs. Passwords are never shown.
- The NixOS and Home Manager modules have options for most variables, see
  [Installation](install.md#nixos-and-home-manager).

A calendar source is on as soon as all its required variables are set. You can
use one, two or all three.

Switches accept `true`, `yes`, `1` or `enable`; anything else means off.

## Google Calendar

```sh
export GOOGLE_CREDENTIALS=~/.config/jcalapi/google-credentials.json
export GOOGLE_CALENDAR_REGEX='^(Work|Family)'
```

### `GOOGLE_CREDENTIALS`

Required. Path of an OAuth client file or a complete login. See
[Google Calendar](google.md) for both kinds.

### `GOOGLE_CLIENT_FILE`

Path of an OAuth client file for the "Sign in with Google" button. Only needed
if `GOOGLE_CREDENTIALS` is a complete login, which cannot start a sign-in.

### `GOOGLE_TOKEN_FILE`

Default: `google-token.json` in the directory of `GOOGLE_CREDENTIALS`

Where a sign-in through the web page is stored. jcalapi has to be able to write
there.

### `GOOGLE_REDIRECT_URL`

Default: the address you opened jcalapi with

The full public address of `/auth/google/callback`, for example
`https://calendar.example.com/auth/google/callback`. Set it if jcalapi is behind
a reverse proxy.

### `GOOGLE_CALENDAR_REGEX`

Default: all calendars

Only load calendars whose name matches this regular expression. It matches
anywhere in the name and is case-sensitive: `^Work` matches "Work" and "Work
travel", but not "Homework".

## Exchange

```sh
export EXCHANGE_USERNAME=john.doe@example.com
export EXCHANGE_PASSWORD=XXX
export EXCHANGE_SHARED_INBOXES=team-001@example.com,team-002@example.com
```

Without autodiscovery:

```sh
export EXCHANGE_AUTODISCOVERY=false
export EXCHANGE_SERVICE_ENDPOINT=https://mail.example.com/EWS/Exchange.asmx
export EXCHANGE_AUTH_TYPE=NTLM
```

### `EXCHANGE_USERNAME` and `EXCHANGE_PASSWORD`

Required.

### `EXCHANGE_EMAIL`

Default: `EXCHANGE_USERNAME`

Email address of the mailbox, if you sign in with something else.

### `EXCHANGE_SHARED_INBOXES`

Email addresses of other mailboxes whose calendars you may read, separated by
commas.

### `EXCHANGE_AUTODISCOVERY`

Default: `true`

Find the server from the email address. While it is on, the three variables
below are ignored.

### `EXCHANGE_SERVICE_ENDPOINT`

Address of the Exchange Web Services endpoint. Required without autodiscovery.

### `EXCHANGE_AUTH_TYPE`

Default: detected (`NTLM` in the container image)

Authentication type, for example `NTLM` or `basic`.

### `EXCHANGE_VERSION`

Default: detected

Leave it empty. It is passed on as text, which the Exchange library does not
understand.

## Confluence

```sh
export CONFLUENCE_URL=https://confluence.example.com
export CONFLUENCE_USERNAME=john.doe
export CONFLUENCE_PASSWORD=XXX
```

### `CONFLUENCE_URL`

Required. Address of the Confluence server.

### `CONFLUENCE_USERNAME` and `CONFLUENCE_PASSWORD`

Required.

### `CONFLUENCE_CONVERT_EMAIL`

Default: `false`

Turn the email address in `organizer` into a name.

## Which days are loaded

### `PAST_DAYS_IMPORT`

Default: `0`

Number of days before today to load. With `0`, events are loaded from Monday of
the current week.

### `FUTURE_DAYS_IMPORT`

Default: `14`

Number of days after today to load. More days make every update slower.

Confluence events that do not repeat are always loaded, whatever their date.

## Server

### `JCALAPI_SECRET`

Default: no password

Ask for a password on every address: the API, the web page and the reference.
See [Password](#password).

### `HOST`

Default: `127.0.0.1` (`0.0.0.0` in the container image)

Address to listen on. With `0.0.0.0`, other machines can connect: set
`JCALAPI_SECRET` first.

### `PORT`

Default: `7042`

### `WORKERS`

Default: `2`

Number of worker processes.

### `LOG_LEVEL`

Default: `INFO`

`DEBUG`, `INFO`, `WARNING` or `ERROR`. The log contains event details, with
`DEBUG` for every event.

### `JSON_LOGS`

Default: `false`

Write the log as JSON.

### `DEBUG` and `RELOAD`

Default: `false`

Only for development: restart jcalapi when its code changes.

### `XDG_CACHE_HOME`

Default: `~/.cache`

The fetched events are cached in `jcalapi` in this directory.

## Password

```sh
export JCALAPI_SECRET=XXX
```

jcalapi then uses HTTP basic auth. The password is the secret, and the username
can be anything or empty. The browser asks for it once.

```sh
curl -s -u ":$JCALAPI_SECRET" http://localhost:7042/today
```

Without `JCALAPI_SECRET`, or if it is empty, there is no password.

Basic auth does not encrypt anything. If other machines connect to jcalapi, put
it behind a reverse proxy with HTTPS.
