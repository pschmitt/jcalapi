"""jcal tui: browse the calendar."""

import datetime

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Footer, Input, OptionList, Static
from textual.widgets.option_list import Option

from jcalapi.cli import badge, day_name, time_range, title
from jcalapi.client import (
    ONE_DAY,
    JcalError,
    clean,
    duration,
    now,
    select,
    upcoming,
)

REFRESH_SECONDS = 60


class JcalApp(App):
    TITLE = "jcal"
    ENABLE_COMMAND_PALETTE = False
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (100, "-wide")]
    CSS = """
    #top { height: 1; background: $panel; }
    #day { width: 1fr; padding: 0 1; }
    #next { width: auto; max-width: 60%; padding: 0 1; }
    #body { height: 1fr; }
    #events, #detail { height: 1fr; border: round $primary;
                       background: $background; }
    #events { width: 3fr; }
    #events > .option-list--option-highlighted {
        background: $primary-muted; color: $text; }
    #detail { width: 2fr; padding: 0 1; }
    #search { display: none; }
    #search.open { display: block; }
    .-narrow #body { layout: vertical; }
    .-narrow #events, .-narrow #detail { width: 1fr; }
    """
    BINDINGS = [
        Binding("left,h", "move(-1)", "Back"),
        Binding("right,l", "move(1)", "Forward"),
        Binding("j", "cursor('down')", "Down", show=False),
        Binding("k", "cursor('up')", "Up", show=False),
        Binding("t", "today", "Today"),
        Binding("w", "week", "Day/week"),
        Binding("o", "join", "Join"),
        Binding("e", "open_event", "Open event"),
        Binding("y", "copy", "Copy link"),
        Binding("slash", "search", "Search"),
        Binding("r", "reload", "Reload"),
        Binding("escape", "close_search", "Clear search", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, client, calendars=(), ignore=(), search=""):
        super().__init__()
        self.client = client
        self.calendars = calendars
        self.ignore = ignore
        self.search = search
        self.day = now().date()
        self.today = self.day
        self.week = False
        self.loaded = False
        self.events = []
        self.shown = []

    def compose(self) -> ComposeResult:
        with Horizontal(id="top"):
            yield Static(id="day", markup=False)
            yield Static(id="next", markup=False)
        with Horizontal(id="body"):
            yield OptionList(id="events")
            with VerticalScroll(id="detail", can_focus=False):
                yield Static(id="text", markup=False)
        yield Input(self.search, placeholder="Search", id="search")
        yield Footer()

    def on_mount(self):
        self.query_one("#events").focus()
        self.query_one("#search").set_class(bool(self.search), "open")
        self.show_events()
        self.load()
        self.set_interval(REFRESH_SECONDS, self.load)

    @work(thread=True, exclusive=True, group="load")
    def load(self, fetch=False):
        """Get the events; with fetch, jcalapi asks the servers first."""
        try:
            failed = []
            if fetch:
                res = self.client.reload()
                failed = [x for x, info in res.items() if info.get("error")]
            events = self.client.events()
        except JcalError as e:
            self.call_from_thread(self.on_error, str(e))
            return
        self.call_from_thread(self.on_loaded, events, fetch, failed)

    def on_error(self, message):
        self.notify(message, severity="error", markup=False)
        # Times go on even if jcalapi is gone
        self.show_events()

    def on_loaded(self, events, fetched, failed):
        self.events = events
        self.loaded = True
        if failed:
            self.notify(
                f"Failed: {', '.join(failed)}",
                severity="error",
                markup=False,
            )
        elif fetched:
            self.notify("Calendars are up to date")
        self.show_events()

    @property
    def days(self):
        if not self.week:
            return self.day, self.day
        monday = self.day - ONE_DAY * self.day.weekday()
        return monday, monday + 6 * ONE_DAY

    @property
    def current(self):
        index = self.query_one("#events").highlighted
        if index is None or not 0 <= index < len(self.shown):
            return None
        return self.shown[index]

    def show_events(self):
        at = now()
        if at.date() != self.today:
            # Past midnight, today is another day
            if self.day == self.today:
                self.day = at.date()
            self.today = at.date()
        first, last = self.days
        previous = self.current
        events = select(
            self.events,
            first,
            last,
            self.calendars,
            self.ignore,
            self.search,
        )

        # The entries of the list, with None for the name of a day
        self.shown = []
        options = []
        day = None
        for event in events:
            starts = max(event.start.date(), first)
            if self.week and starts != day:
                day = starts
                self.shown.append(None)
                options.append(
                    Option(
                        Text(day_name(day, self.today), "bold magenta"),
                        disabled=True,
                    )
                )
            self.shown.append(event)
            options.append(Option(self.line(event, at)))
        if not events:
            self.shown.append(None)
            options.append(
                Option(
                    "No events" if self.loaded else "Loading", disabled=True
                )
            )

        widget = self.query_one("#events")
        widget.clear_options()
        widget.add_options(options)
        widget.highlighted = self.index_for(previous, at)

        heading = day_name(self.day, self.today)
        if self.week:
            heading = (
                f"Week {first.isocalendar()[1]}, "
                f"{first:%d.%m.} - {last:%d.%m.%Y}"
            )
        self.query_one("#day").update(Text(heading, "bold"))
        self.show_next(at)
        self.show_detail()

    def index_for(self, previous, at):
        """Stay on the same event, or else pick the one that matters now."""
        entries = [(i, x) for i, x in enumerate(self.shown) if x]
        if previous:
            for i, event in entries:
                if event.key == previous.key:
                    return i
        for i, event in entries:
            if not event.whole_day and not event.ended(at):
                return i
        return entries[0][0] if entries else None

    def line(self, event, at):
        res = Text(no_wrap=True, overflow="ellipsis")
        res.append(f"{time_range(event):<15}")
        res.append_text(title(event, at))
        if extra := badge(event, at):
            res.append("  ")
            res.append_text(extra)
        return res

    def show_next(self, at):
        text = Text(no_wrap=True, overflow="ellipsis")
        events = select(
            self.events,
            self.today,
            datetime.date.max,
            self.calendars,
            self.ignore,
        )
        if following := upcoming(events, at)[:1]:
            event = following[0]
            text.append("Next: ", "dim")
            text.append(f"{event.summary} ")
            text.append(f"in {duration(event.start - at)}", "yellow")
        self.query_one("#next").update(text)

    def show_detail(self):
        event = self.current
        text = Text()
        if event:
            text.append(event.summary, "bold")
            text.append("\n\n")
            rows = [
                ("When", time_range(event, dated=True)),
                (
                    "Where",
                    event.location if event.location != event.join_url else "",
                ),
                ("Join", event.join_url),
                ("Calendar", event.calendar),
                ("Organizer", event.organizer),
                ("Status", "cancelled" if event.cancelled else ""),
            ]
            for name, value in rows:
                if value:
                    text.append(f"{name:<10}", "dim")
                    text.append(f"{value}\n")
            if attendees := self.attendees(event):
                text.append(f"\nAttendees ({len(attendees)})\n", "bold")
                text.append("".join(f"  {x}\n" for x in attendees))
            if event.description:
                text.append(f"\n{event.description}")
        self.query_one("#text").update(text)
        self.query_one("#detail").scroll_home(animate=False)

    @staticmethod
    def attendees(event):
        res = []
        for person in event.raw.get("attendees") or []:
            if not isinstance(person, dict):
                continue
            name = clean(
                person.get("name")
                or person.get("display_name")
                or person.get("email")
            )
            answer = clean(
                person.get("response") or person.get("response_status")
            )
            if name:
                res.append(f"{name} ({answer})" if answer else name)
        return res

    def on_option_list_option_highlighted(self, _):
        self.show_detail()

    def on_option_list_option_selected(self, _):
        self.action_join()

    def on_input_changed(self, event):
        self.search = event.value
        self.show_events()

    def on_input_submitted(self, _):
        self.query_one("#events").focus()

    def action_cursor(self, direction):
        widget = self.query_one("#events")
        getattr(widget, f"action_cursor_{direction}")()

    def action_move(self, step):
        self.day += ONE_DAY * step * (7 if self.week else 1)
        self.show_events()

    def action_today(self):
        self.day = now().date()
        self.show_events()

    def action_week(self):
        event = self.current
        if self.week and event:
            self.day = max(event.start.date(), self.days[0])
        self.week = not self.week
        self.show_events()

    def action_search(self):
        widget = self.query_one("#search")
        widget.add_class("open")
        widget.focus()

    def action_close_search(self):
        widget = self.query_one("#search")
        widget.value = ""
        widget.remove_class("open")
        self.query_one("#events").focus()

    def action_reload(self):
        self.notify("Fetching the calendars")
        self.load(fetch=True)

    def action_join(self):
        self.open_link(self.current and self.current.join_url, "meeting link")

    def action_open_event(self):
        self.open_link(self.current and self.current.link, "link of its own")

    def open_link(self, url, what):
        if url:
            self.open_url(url)
        elif self.current:
            self.notify(f"This event has no {what}", severity="warning")

    def action_copy(self):
        event = self.current
        url = event and (event.join_url or event.link)
        if url:
            self.copy_to_clipboard(url)
            self.notify("Link copied")
        elif event:
            self.notify("This event has no link", severity="warning")
