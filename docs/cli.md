# Terminal

`jcal` shows the calendar of a running jcalapi. It is installed together with
`jcalapi`.

![jcal tui with the events of a week and the details of one](screenshots/tui.png)

## Days

```sh
jcal                  # the rest of today
jcal tom              # tomorrow
jcal fri              # the next Friday
jcal +3               # three days from now
jcal 2026-12-31
jcal week             # Monday to Sunday, next-week for the one after
jcal today -n 3       # three days, starting today
```

If today is one of the days, events that have ended are left out. `--all` shows
them. Only the days that jcalapi loads are there, see
[Configuration](configuration.md#which-days-are-loaded).

## Commands

| Command | |
|---|---|
| `jcal now` | What is happening right now |
| `jcal next` | The next event |
| `jcal join` | Open the current meeting in the browser, or one that starts within 15 minutes. `--print` only prints the link |
| `jcal tui` | [Browse the calendar](#calendar-view) |
| `jcal calendars` | The calendars that have events |
| `jcal meta` | Last update and number of events |
| `jcal reload [BACKEND]` | Fetch the calendars again |

## Options

| Option | |
|---|---|
| `-W`, `--wide` | Also show calendar, organizer and description |
| `-c NAME`, `-i NAME` | Only this calendar, or all but this one. Repeat it for more |
| `-s TEXT` | Only events with these words in the title, calendar, organizer or location |
| `-j`, `--json` | Short JSON for scripts |
| `-r`, `--raw` | The events as the [API](api.md#events) has them |
| `-u URL` | Address of jcalapi |

In a pipe, `jcal` prints one line for each event, with the time, the title and
the meeting link or location separated by tabs.

The exit status is 1 if something failed, or if there is nothing to join.

## Calendar view

| Key | |
|---|---|
| `←` `→` or `h` `l` | Previous or next day or week |
| `↑` `↓` or `k` `j` | Select an event |
| `t` | Today |
| `w` | Switch between day and week |
| `o` or `Enter` | Join the meeting |
| `e` | Open the event in its own calendar |
| `y` | Copy the meeting link |
| `/`, `Escape` | Search, clear the search |
| `r` | Fetch the calendars again |
| `q` | Quit |

It updates itself every minute. `-c`, `-i` and `-s` work here too.

## Another address or a password

```sh
export JCAL_URL=https://calendar.example.com
export JCALAPI_SECRET=XXX
```

`JCAL_URL` is `http://localhost:7042` by default. `JCALAPI_SECRET` is only
needed if jcalapi has a [password](configuration.md#password).
