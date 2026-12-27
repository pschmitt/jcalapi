# API

Every endpoint answers with JSON. If a [password](configuration.md#password) is
set, add `-u ":$JCALAPI_SECRET"` to the `curl` commands.

<http://localhost:7042/api/> has the commands to copy or try, and
<http://localhost:7042/docs> is the reference generated from the code.

## Endpoints

| Endpoint | Answer |
|---|---|
| `GET /today` | Events of today that have not ended yet |
| `GET /today/-2` | The same, plus events that ended in the last 2 hours |
| `GET /now` | Events that have started and not ended yet |
| `GET /tomorrow` | Events of tomorrow |
| `GET /agenda/{when}` | Events of another day: `today`, `tomorrow`, `yesterday`, `monday` (the next one), or a number of days such as `+3` or `-1` |
| `GET /events` | Everything that is loaded |
| `GET /events/{backend}` | Only `google`, `exchange` or `confluence` |
| `GET /events/{backend}/{calendar}` | Only one calendar |
| `GET /meta` | Last update and number of events per backend |
| `GET /settings.json` | The current settings; passwords only as set or not set |
| `POST /reload` | Fetch all calendars again |
| `POST /reload/{backend}` | Fetch one backend again |

`/today`, `/now`, `/tomorrow` and `/agenda` take `ignore_calendars` to leave
calendars out. Repeat it for more than one:

```sh
curl -s 'http://localhost:7042/today?ignore_calendars=Family&ignore_calendars=Birthdays'
```

Only days between `PAST_DAYS_IMPORT` and `FUTURE_DAYS_IMPORT` are loaded, see
[Configuration](configuration.md).

## Events

```json
{
  "uid": "event1",
  "backend": "exchange",
  "calendar": "Work",
  "organizer": "Alex Example",
  "attendees": [
    {
      "name": "Robin Example",
      "email": "robin@example.com",
      "optional": false,
      "response": "Accept"
    }
  ],
  "summary": "Architecture review",
  "description": "Agenda: storage migration",
  "location": "Room 4.12",
  "start": "2026-12-22T13:00:00+01:00",
  "end": "2026-12-22T14:00:00+01:00",
  "whole_day": false,
  "is_recurring": false,
  "categories": ["Projects"],
  "status": "confirmed",
  "extra": {
    "conference_type": null,
    "meeting_workspace_url": null,
    "net_show_url": null
  },
  "conference_url": "https://teams.microsoft.com/l/meetup-join/..."
}
```

- `conference_url` is the first Zoom or Teams link found in the event.
- `extra` depends on the backend. For Google it has a `link` to the event, for
  Confluence a `url`.

## Examples

Today as a plain list:

```sh
curl -s http://localhost:7042/today |
  jq -r 'sort_by(.start)[] | "\(.start[11:16]) \(.summary)"'
```
