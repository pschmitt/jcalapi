# API

Every endpoint answers with JSON, except the [calendar feeds](#calendar-feeds) and
[CalDAV](#caldav). If a [password](configuration.md#password) is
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
| `GET /calendar.ics` | All calendars as one [iCalendar feed](#calendar-feeds) |
| `GET /calendars/{backend}/{calendar}.ics` | One calendar as an iCalendar feed |
| `/dav/` | All calendars over [CalDAV](#caldav) |
| `GET /meta` | Last update and number of events per backend |
| `GET /settings.json` | The current settings; passwords only as set or not set |
| `POST /reload` | Fetch all calendars again |
| `POST /reload/{backend}` | Fetch one backend again |

`/today`, `/now`, `/tomorrow`, `/agenda` and `/calendar.ics` take `ignore_calendars` to leave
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
  "reminders": [15],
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
- `reminders` are minutes before the start. Google and Exchange have them.
- `color` is the color of the event, or else of its calendar. `selected` says
  whether the calendar is ticked in Google Calendar. Only Google has both.
- `extra` depends on the backend. For Google it has a `link` to the event, for
  Confluence a `url`.

## Calendar feeds

Calendar apps can subscribe to jcalapi, read-only. `/calendar.ics` has all
calendars, `/calendars/{backend}/{calendar}.ics` only one, for example
`/calendars/google/Work.ics`. The [API page](http://localhost:7042/api/) lists
the address of every calendar that has events, ready to copy.

A feed has the days that are loaded, with meeting links, colors and reminders.
An unknown calendar gives an empty feed, not an error. Until the first events
are loaded, the answer is 503.

`/calendar.ics?only_selected=true` leaves out the calendars that are not ticked
in Google Calendar.

If a [password](configuration.md#password) is set, use the address from the API
page: it ends in `?key=...` (add more parameters with `&`) and works without the password, because many
calendar apps cannot send one. A key opens only its own feed. Treat the address
like a password. It changes when you change `JCALAPI_SECRET`.

[Noctalia](https://docs.noctalia.dev) for example:

```toml
[calendar.account.jcalapi]
type = "ics"
server_url = "http://localhost:7042/calendar.ics"
```

## CalDAV

Apps that support CalDAV find all calendars, with their names and colors, at
`http://localhost:7042/dav/`. For apps that ask for a server, the address
without `/dav/` works too.

- It is read-only: jcalapi refuses new, changed and deleted events.
- Repeating events are already expanded, so every occurrence is its own event.
- A calendar is only listed while it has events in the days that are loaded.
- If a [password](configuration.md#password) is set, sign in with it. Any
  username works. Without a password, enter anything if the app insists.

Many apps, on phones for example, only accept HTTPS. jcalapi does not offer that
itself, so put a reverse proxy in front of it.

## Examples

Today as a plain list:

```sh
curl -s http://localhost:7042/today |
  jq -r 'sort_by(.start)[] | "\(.start[11:16]) \(.summary)"'
```
