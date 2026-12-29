"""jcal tui: browse the calendar."""

import datetime

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.color import Color
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import Footer, Input, OptionList, Static
from textual.widgets.option_list import Option

from jcalapi import views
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
AGENDA_DAYS = 7
MORNING = 7 * 60 // views.ROW_MINUTES


class Drawing(Static):
    """Lines of a view, which says where it was clicked."""

    class Picked(Message):
        def __init__(self, hit):
            super().__init__()
            self.hit = hit

    def __init__(self, **kwargs):
        super().__init__(markup=False, **kwargs)
        self.hits = []

    def draw(self, lines, hits):
        self.hits = hits
        self.styles.height = len(lines)
        self.update(Text("\n", no_wrap=True).join(lines))

    def on_click(self, event):
        if hit := views.hit_at(self.hits, event.x, event.y):
            self.post_message(self.Picked(hit))


class Agenda(OptionList, inherit_bindings=False):
    """The list of events. The app has the keys."""


class Hours(VerticalScroll, inherit_bindings=False):
    """The part that scrolls. The app has the keys."""


class JcalApp(App):
    TITLE = "jcal"
    ENABLE_COMMAND_PALETTE = False
    # Otherwise the search takes the keys
    AUTO_FOCUS = None
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (100, "-wide")]
    CSS = """
    * { scrollbar-size-vertical: 1; scrollbar-background: $background;
        scrollbar-background-hover: $background;
        scrollbar-background-active: $background; }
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
    #calendar { width: 3fr; height: 1fr; border: round $primary;
                background: $background; }
    #head { width: 1fr; }
    #hours { height: 1fr; }
    #grid { width: 1fr; }
    .hidden { display: none; }
    #search { display: none; }
    #search.open { display: block; }
    .-narrow #body { layout: vertical; }
    .-narrow #events, .-narrow #calendar, .-narrow #detail { width: 1fr; }
    .-narrow #calendar { height: 2fr; }
    """
    BINDINGS = [
        Binding("a", "view('agenda')", "Agenda"),
        Binding("d", "view('day')", "Day"),
        Binding("w", "view('week')", "Week"),
        Binding("m", "view('month')", "Month"),
        Binding("t", "today", "Today"),
        Binding("left,h", "move(-1)", "Day back", show=False),
        Binding("right,l", "move(1)", "Next day", show=False),
        Binding("pageup,left_square_bracket", "page(-1)", "Back", show=False),
        Binding(
            "pagedown,right_square_bracket", "page(1)", "Forward", show=False
        ),
        Binding("up,k", "cursor(-1)", "Up", show=False),
        Binding("down,j", "cursor(1)", "Down", show=False),
        # The screen would move the focus
        Binding("tab", "next_event(1)", show=False, priority=True),
        Binding("shift+tab", "next_event(-1)", show=False, priority=True),
        Binding("enter", "open_day", "Open day", show=False),
        Binding("o", "join", "Join"),
        Binding("e", "open_event", "Open event"),
        Binding("y", "copy", "Copy link"),
        Binding("slash", "search", "Search"),
        Binding("r", "reload", "Reload"),
        Binding("escape", "close_search", "Clear search", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(
        self, client, calendars=(), ignore=(), search="", view="agenda"
    ):
        super().__init__()
        self.client = client
        self.calendars = calendars
        self.ignore = ignore
        self.search = search
        self.day = now().date()
        self.today = self.day
        self.view = view
        self.selected = None
        self.drawn = None
        self.loaded = False
        self.events = []
        self.shown = []
        self.entries = []

    def compose(self) -> ComposeResult:
        with Horizontal(id="top"):
            yield Static(id="day", markup=False)
            yield Static(id="next", markup=False)
        with Horizontal(id="body"):
            yield Agenda(id="events")
            with Vertical(id="calendar"):
                yield Drawing(id="head")
                with Hours(id="hours"):
                    yield Drawing(id="grid")
            with VerticalScroll(id="detail", can_focus=False):
                yield Static(id="text", markup=False)
        yield Input(
            self.search,
            placeholder="Search",
            id="search",
            disabled=not self.search,
        )
        yield Footer()

    def on_mount(self):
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
        """The first and last day of the view."""
        if self.view == "agenda":
            return self.day, self.day + (AGENDA_DAYS - 1) * ONE_DAY
        if self.view == "week":
            monday = self.day - ONE_DAY * self.day.weekday()
            return monday, monday + 6 * ONE_DAY
        if self.view == "month":
            days = views.month_days(self.day)
            return days[0], days[-1]
        return self.day, self.day

    @property
    def choices(self):
        """The events that up and down, or tab, go through."""
        if self.view == "agenda":
            return self.shown
        return views.of_day(self.shown, self.day)

    @property
    def current(self):
        for event in self.choices:
            if event.key == self.selected:
                return event
        return None

    def show_events(self):
        at = now()
        if at.date() != self.today:
            # Past midnight, today is another day
            if self.day == self.today:
                self.day = at.date()
            self.today = at.date()
        self.shown = select(
            self.events,
            *self.days,
            self.calendars,
            self.ignore,
            self.search,
        )
        if not self.current:
            self.selected = self.preferred(at)

        agenda = self.view == "agenda"
        self.query_one("#events").set_class(not agenda, "hidden")
        self.query_one("#calendar").set_class(agenda, "hidden")
        if not self.query_one("#search").has_focus:
            self.query_one("#events" if agenda else "#hours").focus()
        if agenda:
            self.show_agenda(at)
        else:
            self.show_grid(at)
        self.query_one("#day").update(Text(self.heading(), "bold"))
        self.show_next(at)
        self.show_detail()

    def preferred(self, at):
        """The event that matters now, or else the first one."""
        choices = self.choices
        for event in choices:
            if not event.whole_day and not event.ended(at):
                return event.key
        return choices[0].key if choices else None

    def heading(self):
        first, last = self.days
        if self.view == "month":
            return f"{self.day:%B %Y}"
        if self.view == "day":
            return day_name(self.day, self.today)
        dates = f"{first:%d.%m.} - {last:%d.%m.%Y}"
        if self.view == "week":
            return f"Week {first.isocalendar()[1]}, {dates}"
        return dates

    def show_agenda(self, at):
        first = self.day
        # The event of each option, None for the name of a day
        self.entries = []
        options = []
        day = None
        for event in self.shown:
            starts = max(event.start.date(), first)
            if starts != day:
                day = starts
                self.entries.append(None)
                name = Text(day_name(day, self.today), "bold magenta")
                options.append(Option(name, disabled=True))
            self.entries.append(event)
            options.append(Option(self.line(event, at)))
        if not self.shown:
            text = "No events" if self.loaded else "Loading"
            options.append(Option(text, disabled=True))

        widget = self.query_one("#events")
        with self.prevent(OptionList.OptionHighlighted):
            widget.clear_options()
            widget.add_options(options)
            self.highlight()

    def highlight(self):
        for index, event in enumerate(self.entries):
            if event and event.key == self.selected:
                self.query_one("#events").highlighted = index

    def show_grid(self, at):
        head, grid = self.query_one("#head"), self.query_one("#grid")
        hours = self.query_one("#hours")
        area = self.query_one("#calendar").content_size
        if not area.width or not area.height:
            # Not laid out yet, on_resize comes next
            self.call_after_refresh(self.redraw)
            return
        background = Color.parse(
            self.theme_variables.get("background", "#121212")
        )
        if self.view == "month":
            view = views.month_grid(
                self.shown,
                self.day,
                area.width - 1,
                area.height - 1,
                at,
                self.current,
                background,
            )
        else:
            first, last = self.days
            view = views.time_grid(
                self.shown,
                [first + ONE_DAY * i for i in range((last - first).days + 1)],
                area.width - 1,
                at,
                self.day,
                self.current,
                background,
            )
        head.draw(view.head, view.head_hits)
        grid.draw(view.body, view.hits)
        if self.view != self.drawn:
            # Nobody needs to see the night first
            self.drawn = self.view
            start = 0 if self.view == "month" else MORNING
            self.call_after_refresh(
                hours.scroll_to, y=start, animate=False, immediate=True
            )
        self.call_after_refresh(self.scroll_to, hours, view.focus)

    @staticmethod
    def scroll_to(hours, focus):
        top, bottom = focus
        height = hours.size.height
        position = hours.scroll_offset.y
        if top < position or bottom > position + height:
            middle = (top + bottom - height) // 2
            # The start matters more if it does not fit
            hours.scroll_to(y=max(0, min(middle, top)), animate=False)

    def redraw(self):
        if self.view != "agenda" and self.query_one("#calendar").size.width:
            self.show_grid(now())

    def on_resize(self):
        self.call_after_refresh(self.redraw)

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

    def on_option_list_option_highlighted(self, message):
        event = self.entries[message.option_index]
        if event:
            self.selected = event.key
            self.show_detail()

    def on_drawing_picked(self, message):
        hit = message.hit
        self.day = hit.day
        self.selected = hit.event.key if hit.event else None
        self.show_events()

    def on_input_changed(self, event):
        self.search = event.value
        self.show_events()

    def on_input_submitted(self, _):
        self.leave_search()

    def leave_search(self):
        self.set_focus(None)
        self.show_events()

    def action_cursor(self, step):
        if self.view == "month":
            self.go(self.day + 7 * step * ONE_DAY)
        else:
            self.action_next_event(step)

    def action_next_event(self, step):
        """Select the next event of the view, or of the day in a grid."""
        choices = self.choices
        if not choices:
            return
        index = choices.index(self.current) + step
        if self.view == "month":
            # There is no other key for the events of a day
            index %= len(choices)
        if 0 <= index < len(choices):
            self.selected = choices[index].key
            if self.view == "agenda":
                self.highlight()
                self.show_detail()
            else:
                self.show_events()

    def go(self, day):
        self.day = day
        self.show_events()

    def action_move(self, step):
        self.go(self.day + step * ONE_DAY)

    def action_page(self, step):
        """To the next day, week or month, whatever the view shows."""
        if self.view == "month":
            first = self.day.replace(day=1)
            first = (first + (31 if step > 0 else -1) * ONE_DAY).replace(day=1)
            last = (first + 31 * ONE_DAY).replace(day=1) - ONE_DAY
            self.go(first.replace(day=min(self.day.day, last.day)))
        else:
            self.go(
                self.day + step * ONE_DAY * (1 if self.view == "day" else 7)
            )

    def action_today(self):
        self.selected = None
        self.go(now().date())

    def action_view(self, view):
        event = self.current
        if self.view == "agenda" and event:
            self.day = max(event.start.date(), self.day)
        self.view = view
        self.show_events()

    def action_open_day(self):
        if self.view != "agenda":
            self.action_view("day")

    def action_search(self):
        widget = self.query_one("#search")
        widget.disabled = False
        widget.add_class("open")
        widget.focus()

    def action_close_search(self):
        widget = self.query_one("#search")
        widget.value = ""
        widget.remove_class("open")
        widget.disabled = True
        self.leave_search()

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
