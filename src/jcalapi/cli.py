"""The jcal command: the calendar in the terminal."""

import argparse
import datetime
import json
import os
import sys
import webbrowser
from importlib.metadata import version
from importlib.resources import files

from rich import box
from rich.console import Console
from rich.style import Style
from rich.table import Table
from rich.text import Text

from jcalapi.client import (
    BACKENDS,
    DEFAULT_URL,
    ONE_DAY,
    Client,
    JcalError,
    clean,
    duration,
    now,
    parse_time,
    parse_when,
    select,
    to_join,
    upcoming,
)

EPILOG = """\
days:
  today, tomorrow (tom), yesterday
  monday ... sunday     the next one, "mon" works too
  week, next-week       Monday to Sunday
  +3, -1                days from today
  2026-12-31            a date

commands:
  now                   what is happening right now
  next                  the next event
  join                  open the current meeting, or one about to start
  tui                   browse the calendar (also: ui)
  calendars             the calendars that have events
  meta                  last update and number of events (also: status)
  reload [BACKEND]      fetch the calendars again (also: fetch)

environment:
  JCAL_URL              address of jcalapi, default http://localhost:7042
  JCALAPI_SECRET        password of jcalapi, if it has one
"""
COMPLETIONS = {"bash": "jcal.bash", "fish": "jcal.fish", "zsh": "_jcal"}
COMMANDS = {
    "now": "now",
    "next": "next",
    "join": "join",
    "tui": "tui",
    "ui": "tui",
    "calendars": "calendars",
    "meta": "meta",
    "status": "meta",
    "reload": "reload",
    "fetch": "reload",
}


class PrintCompletions(argparse.Action):
    def __call__(self, parser, namespace, shell, option_string=None):
        path = files("jcalapi") / "completions" / COMPLETIONS[shell]
        print(path.read_text(encoding="utf-8"), end="")
        parser.exit()


def build_parser():
    parser = argparse.ArgumentParser(
        prog="jcal",
        description="Show the calendar of a running jcalapi.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "what", nargs="?", default="today", help="a day or a command"
    )
    parser.add_argument(
        "backend", nargs="?", choices=BACKENDS, help="only for reload"
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        "-j", "--json", action="store_true", help="print short JSON"
    )
    output.add_argument(
        "-r", "--raw", action="store_true", help="print the JSON of the API"
    )
    output.add_argument(
        "-W",
        "--wide",
        action="store_true",
        help="also show calendar, organizer and description",
    )
    parser.add_argument(
        "-a",
        "--all",
        action="store_true",
        help="include events that have ended",
    )
    parser.add_argument(
        "-n", "--days", type=int, metavar="N", help="show N days"
    )
    parser.add_argument(
        "-c",
        "--calendar",
        action="append",
        default=[],
        metavar="NAME",
        help="only this calendar (repeatable)",
    )
    parser.add_argument(
        "-i",
        "--ignore",
        action="append",
        default=[],
        metavar="NAME",
        help="leave this calendar out (repeatable)",
    )
    parser.add_argument(
        "-s", "--search", default="", metavar="TEXT", help="only matches"
    )
    parser.add_argument(
        "-p",
        "--print",
        action="store_true",
        help="join: print the link instead of opening it",
    )
    parser.add_argument(
        "--view",
        choices=("agenda", "day", "week", "month"),
        default="agenda",
        help="tui: the view to start with",
    )
    parser.add_argument(
        "-u",
        "--url",
        default=os.environ.get("JCAL_URL") or DEFAULT_URL,
        help="address of jcalapi",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"jcal {version('jcalapi')}",
    )
    parser.add_argument(
        "--completions",
        action=PrintCompletions,
        choices=sorted(COMPLETIONS),
        help="print the completions for a shell",
    )
    return parser


def parse_args(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    args.command = COMMANDS.get(args.what.lower())
    if args.backend and args.command != "reload":
        parser.error(f"{args.what} takes no backend")
    if args.days is not None and not 1 <= args.days <= 3660:
        parser.error("--days must be between 1 and 3660")
    return args


def time_range(event, dated=False):
    first, last = event.start.date(), event.end.date()
    if event.whole_day:
        if last > first:
            return f"{event.start:%d.%m.} - {event.end:%d.%m.}"
        return f"{event.start:%a %d.%m.} all day" if dated else "all day"
    start = (
        f"{event.start:%a %d.%m. %H:%M}" if dated else f"{event.start:%H:%M}"
    )
    end = f"{event.end:%H:%M}"
    if last > first and event.end - event.start >= ONE_DAY:
        end = f"{event.end:%d.%m. %H:%M}"
    return f"{start} - {end}"


def short(event):
    return {
        "time": time_range(event, dated=True),
        "start": event.start.isoformat(),
        "end": event.end.isoformat(),
        "whole_day": event.whole_day,
        "summary": event.summary,
        "calendar": event.calendar or None,
        "organizer": event.organizer or None,
        "location": event.location or None,
        "join_url": event.join_url,
        "description": event.description or None,
    }


def link_name(url):
    host = url.split("/")[2].lower().rpartition("@")[2].partition(":")[0]
    for domain, name in (
        ("teams.microsoft.com", "Teams"),
        ("teams.live.com", "Teams"),
        ("zoom.us", "Zoom"),
        ("meet.google.com", "Meet"),
    ):
        if host == domain or host.endswith(f".{domain}"):
            return name
    return clean(host)


def where(event):
    """The room and the meeting link, both if there are both."""
    res = Text()
    url = event.join_url
    if event.location and event.location != url:
        res.append(event.location, "green")
    if url:
        if res:
            res.append("  ")
        res.append(
            link_name(url), Style(color="cyan", underline=True, link=url)
        )
    return res


def badge(event, at):
    if event.cancelled:
        return Text("cancelled", "red")
    if event.whole_day:
        return Text()
    if event.running(at):
        return Text(f"{duration(event.end - at)} left", "bold green")
    if at < event.start <= at + datetime.timedelta(hours=12):
        return Text(f"in {duration(event.start - at)}", "yellow")
    return Text()


def title(event, at):
    res = Text()
    res.append("● ", event.color or "blue")
    style = "bold"
    if event.cancelled:
        style = "dim strike"
    elif event.ended(at):
        style = "dim"
    res.append(event.summary, style)
    return res


def day_name(day, today):
    names = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}
    name = names.get((day - today).days)
    date = f"{day:%A, %d.%m.%Y}"
    return f"{name}, {date}" if name else date


def show_events(console, events, at, first, wide=False):
    """A table for each day; an event is only shown on its first one."""
    days = {}
    for event in events:
        days.setdefault(max(event.start.date(), first), []).append(event)
    for number, (day, items) in enumerate(sorted(days.items())):
        if number:
            console.print()
        console.print(Text(day_name(day, at.date()), "bold magenta"))
        table = Table(box=box.SIMPLE, show_header=wide, pad_edge=False)
        table.add_column("Time", style="red", no_wrap=True)
        table.add_column("Event", overflow="fold")
        table.add_column("", no_wrap=True)
        table.add_column("Where", overflow="ellipsis", max_width=40)
        if wide:
            table.add_column("Calendar", overflow="fold", style="blue")
            table.add_column("Organizer", overflow="fold")
            table.add_column("Description", overflow="fold", style="dim")
        for event in items:
            row = [
                time_range(event),
                title(event, at),
                badge(event, at),
                where(event),
            ]
            if wide:
                text = clean(event.description)
                row += [
                    Text(event.calendar),
                    Text(event.organizer),
                    Text(text[:200] + ("…" if len(text) > 200 else "")),
                ]
            table.add_row(*row)
        console.print(table)


def print_plain(events, dated, wide=False):
    """One line for each event, for pipes."""
    for event in events:
        fields = [time_range(event, dated), event.summary]
        fields.append(event.join_url or event.location)
        if wide:
            fields += [
                event.calendar,
                event.organizer,
                clean(event.description),
            ]
        print("\t".join(fields))


def print_json(data):
    print(json.dumps(data, indent=2, ensure_ascii=False))


def show(args, console, events, at, first, last):
    if args.raw:
        print_json([x.raw for x in events])
    elif args.json:
        print_json([short(x) for x in events])
    elif not events:
        print("No events", file=sys.stderr)
    elif console.is_terminal:
        show_events(console, events, at, first, args.wide)
    else:
        print_plain(events, first != last, args.wide)


def show_meta(args, console, meta, at):
    if args.json or args.raw:
        print_json(meta)
        return
    table = Table(box=box.SIMPLE, pad_edge=False)
    for name in ("Backend", "Events", "Last update"):
        table.add_column(name)
    for backend, info in meta.items():
        if info:
            updated = parse_time(info["last-update"])
            table.add_row(
                Text(clean(backend)),
                str(info["entries"]),
                f"{duration(at - updated)} ago",
            )
        else:
            table.add_row(Text(clean(backend), "dim"), "-", "never")
    console.print(table)


def reload(args, client, console):
    if console.is_terminal and not (args.json or args.raw):
        with console.status("Fetching the calendars"):
            res = client.reload(args.backend)
    else:
        res = client.reload(args.backend)
    failed = [x for x, info in res.items() if info.get("error")]
    if args.json or args.raw:
        print_json(res)
    else:
        for backend, info in res.items():
            if info.get("error"):
                text = Text(f"failed ({clean(info['error'])})", "red")
            elif info.get("events") is None:
                text = Text("not configured", "dim")
            else:
                text = Text(f"{info['events']} events", "green")
            console.print(Text(f"{clean(backend)}: ") + text)
    return 1 if failed else 0


def join(args, events, at):
    event = to_join(events, at)
    if not event:
        later = [x for x in upcoming(events, at) if x.join_url]
        hint = (
            f" The next one is {later[0].summary}"
            f" ({time_range(later[0], dated=True)})."
            if later
            else ""
        )
        raise JcalError(f"No meeting to join right now.{hint}")
    if args.print:
        print(event.join_url)
        return
    print(f"Joining {event.summary}", file=sys.stderr)
    if not webbrowser.open(event.join_url):
        raise JcalError(f"Cannot open a browser: {event.join_url}")


def run(args, client, console):
    at = now()
    today = at.date()
    if args.command == "meta":
        show_meta(args, console, client.meta(), at)
        return 0
    if args.command == "reload":
        return reload(args, client, console)
    if args.command == "tui":
        # Slow to load, and not needed for anything else
        from jcalapi.tui import JcalApp

        JcalApp(
            client, args.calendar, args.ignore, args.search, args.view
        ).run()
        return 0

    first = last = today
    if not args.command:
        first, last = parse_when(args.what, today, COMMANDS)
        if args.days:
            last = first + ONE_DAY * (args.days - 1)

    events = client.events()
    if args.command:
        # Whatever the day
        events = select(
            events,
            datetime.date.min,
            datetime.date.max,
            args.calendar,
            args.ignore,
            args.search,
        )
    if args.command == "calendars":
        names = sorted(
            {(x.raw.get("backend") or "", x.calendar) for x in events}
        )
        if args.json or args.raw:
            print_json([{"backend": b, "calendar": c} for b, c in names])
        else:
            for backend, calendar in names:
                print(f"{clean(backend)}\t{calendar}")
        return 0
    if args.command == "join":
        join(args, events, at)
        return 0
    if args.command == "now":
        events = [x for x in events if x.running(at) and not x.cancelled]
    elif args.command == "next":
        events = upcoming(events, at)[:1]
        if events:
            first = last = events[0].start.date()
    else:
        events = select(
            events,
            first,
            last,
            args.calendar,
            args.ignore,
            args.search,
            # On another day, show everything
            since=at if not args.all and first <= today <= last else None,
        )
    show(args, console, events, at, first, last)
    return 0


def main(argv=None):
    args = parse_args(argv)
    client = Client(args.url, os.environ.get("JCALAPI_SECRET"))
    try:
        return run(args, client, Console(highlight=False))
    except JcalError as e:
        print(f"jcal: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        # The reader is gone, for example head
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0


if __name__ == "__main__":
    sys.exit(main())
