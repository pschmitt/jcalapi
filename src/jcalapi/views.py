"""Draws the calendar views of jcal tui as lines of text.

Every view also returns its hits: which cells belong to which event or day,
for the mouse.
"""

import datetime
import unicodedata
from dataclasses import dataclass, field

from rich.cells import cell_len
from rich.color import Color as RichColor
from rich.style import Style
from rich.text import Text
from textual.color import Color

from jcalapi.client import ONE_DAY

GUTTER = 6
ROW_MINUTES = 30
ROWS = 24 * 60 // ROW_MINUTES
DEFAULT_COLOR = "#4986e7"


@dataclass(frozen=True)
class Hit:
    y: int
    left: int
    right: int
    day: datetime.date
    event: object = None


@dataclass
class View:
    head: list = field(default_factory=list)
    head_hits: list = field(default_factory=list)
    body: list = field(default_factory=list)
    hits: list = field(default_factory=list)
    # The first and last line that should be visible
    focus: tuple = (0, 0)


class Canvas:
    """Cells to write text on, where some characters are two cells wide."""

    def __init__(self, width, height):
        self.width = width
        self.rows = [[(" ", None)] * width for _ in range(height)]

    def fill(self, y, left, right, style, char=" "):
        for x in range(max(0, left), min(right, self.width)):
            self.rows[y][x] = (char, style)

    def write(self, y, left, right, text, style=None):
        """Write as much of the text as fits before right."""
        right = min(right, self.width)
        x = left
        text = unicodedata.normalize("NFC", text)
        if cell_len(text) > right - left:
            cut = ""
            for char in text:
                if cell_len(cut + char) > right - left - 1:
                    break
                cut += char
            text = cut + "…" if right > left else ""
        for char in text:
            width = cell_len(char)
            # Joined emoji and variants differ between terminals, leave
            # them out to keep the columns straight
            if not width or x + width > right:
                continue
            self.rows[y][x] = (char, style)
            for more in range(1, width):
                self.rows[y][x + more] = ("", style)
            x += width
        return x

    def lines(self):
        res = []
        for row in self.rows:
            line = Text(no_wrap=True, end="")
            part, last = "", None
            for char, style in row:
                if style != last:
                    line.append(part, last)
                    part, last = "", style
                part += char
            line.append(part, last)
            res.append(line)
        return res


def rich_color(color):
    return RichColor.from_rgb(*color.rgb)


def block_style(event, at, selected, background):
    """A block in the color of the calendar, paler once it is over."""
    color = Color.parse(event.color or DEFAULT_COLOR)
    if not selected:
        faded = event.ended(at) or event.cancelled
        color = background.blend(color, 0.3 if faded else 0.6)
    text = color.get_contrast_text(1)
    return Style(
        color=rich_color(text),
        bgcolor=rich_color(color),
        bold=selected,
        underline=selected,
        strike=event.cancelled,
    )


def in_header(event):
    """Events that are not drawn between the hours."""
    return event.whole_day or event.end - event.start >= ONE_DAY


def of_day(events, day):
    return [x for x in events if x.on(day)]


def rows_of(event, day):
    """The first row, and the one after the last, on this day."""

    def minutes(value):
        # By the clock, so that it matches the hours on the left
        return (value.date() - day).days * 24 * 60 + (
            value.hour * 60 + value.minute
        )

    first = max(0, minutes(event.start) // ROW_MINUTES)
    last = min(ROWS, -(-minutes(event.end) // ROW_MINUTES))
    first = min(first, ROWS - 1)
    return first, max(last, first + 1)


def lanes(events, day):
    """Put events that overlap next to each other: (event, lane, lanes)."""
    res = []
    group, ends = [], []

    def close():
        res.extend((x, lane, len(ends)) for x, lane in group)

    for event in sorted(events, key=lambda x: (x.start, -x.end.timestamp())):
        first, last = rows_of(event, day)
        if ends and first >= max(ends):
            close()
            group, ends = [], []
        for lane, end in enumerate(ends):
            if end <= first:
                ends[lane] = last
                break
        else:
            lane = len(ends)
            ends.append(last)
        group.append((event, lane))
    close()
    return res


def columns(width, count, gutter):
    """Left and right of each column, together as wide as the view."""
    space = max(width - gutter, count)
    return [
        (gutter + space * i // count, gutter + space * (i + 1) // count)
        for i in range(count)
    ]


def day_style(day, today, selected):
    if day == today:
        return Style(color="red", bold=True, reverse=day == selected)
    return Style(bold=day == selected, reverse=day == selected)


def time_grid(events, days, width, at, selected, current, background):
    """Days next to each other, with the hours from top to bottom."""
    view = View()
    cols = columns(width, len(days), GUTTER)
    today = at.date()
    line = Style(dim=True)

    # Whole days, as bars above the hours
    bars = [
        x for x in events if in_header(x) and any(x.on(day) for day in days)
    ]
    taken = []
    placed = []
    for event in sorted(
        bars, key=lambda x: (x.start.date(), -x.end.timestamp())
    ):
        on = [i for i, day in enumerate(days) if event.on(day)]
        for lane, end in enumerate(taken):
            if end < on[0]:
                taken[lane] = on[-1]
                break
        else:
            lane = len(taken)
            taken.append(on[-1])
        placed.append((event, lane, on[0], on[-1]))
    shown = min(len(taken), 4)

    head = Canvas(width, 1 + shown)
    for day, (left, right) in zip(days, cols):
        form = "%A, %d.%m.%Y" if len(days) == 1 else "%a %d."
        name = f" {day.strftime(form)} "
        start = left + max(0, right - left - cell_len(name)) // 2
        head.write(0, start, right, name, day_style(day, today, selected))
        view.head_hits.append(Hit(0, left, right, day))
    for event, lane, first, last in placed:
        if lane >= shown:
            continue
        left, right = cols[first][0] + 1, cols[last][1]
        style = block_style(event, at, event == current, background)
        head.fill(1 + lane, left, right, style)
        head.write(1 + lane, left + 1, right, event.summary, style)
        view.head_hits += [
            Hit(1 + lane, *cols[i], days[i], event)
            for i in range(first, last + 1)
        ]
    if len(taken) > shown:
        head.write(shown, 0, GUTTER, f"+{len(taken) - shown}", line)
    view.head = head.lines()

    body = Canvas(width, ROWS)
    for y in range(ROWS):
        full = y % (60 // ROW_MINUTES) == 0
        if full:
            body.write(y, 0, GUTTER, f"{y * ROW_MINUTES // 60:02}:00", line)
        for left, right in cols:
            if full:
                body.fill(y, left, right, line, "┈")
            body.write(y, left, right, "│", line)
    # Below the events, which come next
    row_now = (at.hour * 60 + at.minute) // ROW_MINUTES
    red = Style(color="red", bold=True)
    for day, (left, right) in zip(days, cols):
        if day == today:
            body.fill(row_now, 0, GUTTER, None)
            body.write(row_now, 0, GUTTER, f"{at:%H:%M}", red)
            body.fill(row_now, left + 1, right, red, "─")

    for day, (left, right) in zip(days, cols):
        view.hits += [Hit(y, left, right, day) for y in range(ROWS)]
        timed = [x for x in of_day(events, day) if not in_header(x)]
        for event, lane, count in lanes(timed, day):
            space = right - left - 1
            start = left + 1 + space * lane // count
            end = left + 1 + space * (lane + 1) // count
            if count > 1 and lane + 1 < count and end - start > 2:
                end -= 1
            first, last = rows_of(event, day)
            style = block_style(event, at, event == current, background)
            for y in range(first, last):
                body.fill(y, start, end, style)
                view.hits.append(Hit(y, start, end, day, event))
            times = f"{event.start:%H:%M} - {event.end:%H:%M}"
            inner = start + 1 if end - start > 6 else start
            if last - first == 1:
                text = event.summary
                if end - start > 40:
                    text = f"{times}  {text}"
                body.write(first, inner, end, text, style)
            else:
                body.write(first, inner, end, event.summary, style)
                if end - start >= 15:
                    body.write(first + 1, inner, end, times, style)
                if last - first > 2 and event.location != event.join_url:
                    body.write(first + 2, inner, end, event.location, style)
            if event == current and day == selected:
                view.focus = (first, last)
    view.body = body.lines()
    if view.focus == (0, 0):
        # The working day, or now
        view.focus = (row_now, row_now + 1) if today in days else (16, 36)
    return view


def month_days(day):
    """The weeks of a month, from Monday to Sunday."""
    first = day.replace(day=1)
    last = (first + 31 * ONE_DAY).replace(day=1) - ONE_DAY
    start = first - ONE_DAY * first.weekday()
    end = last + ONE_DAY * (6 - last.weekday())
    return [start + ONE_DAY * i for i in range((end - start).days + 1)]


def month_grid(events, day, width, height, at, current, background):
    """A month, with as many events in each day as fit."""
    view = View()
    gutter = 3
    cols = columns(width, 7, gutter)
    days = month_days(day)
    weeks = len(days) // 7
    rows = max(2, height // weeks)
    dim = Style(dim=True)
    today = at.date()

    head = Canvas(width, 1)
    for i, (left, right) in enumerate(cols):
        head.write(0, left + 1, right, f"{days[i]:%a}", Style(bold=True))
    view.head = head.lines()

    body = Canvas(width, rows * weeks)
    for number, cell in enumerate(days):
        week, weekday = divmod(number, 7)
        top = week * rows
        left, right = cols[weekday]
        if weekday == 0:
            body.write(top, 0, gutter, f"{cell.isocalendar()[1]:2}", dim)
        body.fill(top, left, right, dim, "─")
        for y in range(top + 1, top + rows):
            body.write(y, left, right, "│", dim)
        view.hits += [
            Hit(y, left, right, cell) for y in range(top, top + rows)
        ]
        style = day_style(cell, today, day)
        if cell.month != day.month and cell != today:
            style = dim
        body.write(top, left + 1, right, f" {cell.day} ", style)

        todays = of_day(events, cell)
        space = rows - 1
        if len(todays) > space:
            space -= 1
            more = f"+{len(todays) - space} more"
            body.write(top + rows - 1, left + 2, right, more, dim)
        for y, event in enumerate(todays[:space], top + 1):
            chosen = event == current and cell == day
            if in_header(event) or chosen:
                style = block_style(event, at, chosen, background)
                body.fill(y, left + 1, right, style)
                x = left + 2
            else:
                style = Style(
                    dim=event.ended(at) or event.cancelled,
                    strike=event.cancelled,
                )
                x = body.write(
                    y,
                    left + 1,
                    right,
                    "●",
                    Style(color=event.color or DEFAULT_COLOR),
                )
            text = event.summary
            if right - left >= 18 and not in_header(event):
                text = f"{event.start:%H:%M} {text}"
            body.write(y, x, right, text, style)
            view.hits.append(Hit(y, left, right, cell, event))
        if cell == day:
            view.focus = (top, top + rows)
    view.body = body.lines()
    return view


def hit_at(hits, x, y):
    # Events come after the days they are drawn on
    for hit in reversed(hits):
        if hit.y == y and hit.left <= x < hit.right:
            return hit
    return None
