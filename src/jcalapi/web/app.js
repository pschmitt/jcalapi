"use strict";

const COLORS = ["#1f7a8c", "#c2571a", "#6a5acd", "#2e8b57", "#b03a6b", "#8a7a16", "#3b6fc4", "#8c5a3c"];
const $ = (id) => document.getElementById(id);
const locale = navigator.language;
const fmt = (options) => new Intl.DateTimeFormat(locale, options);
const clock = fmt({ hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const dayMonth = fmt({ day: "numeric", month: "long" });
const fullDate = fmt({ weekday: "long", day: "numeric", month: "long" });

let events = [];
let offset = 0; // weeks from the current one
let hidden = new Set(readHidden());

function readHidden() {
  try {
    return JSON.parse(localStorage.getItem("hidden") || "[]");
  } catch {
    return [];
  }
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function addDays(date, days) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
}

function monday() {
  const now = new Date();
  return addDays(now, -((now.getDay() + 6) % 7) + offset * 7);
}

function color(calendar) {
  const names = [...new Set(events.map((e) => e.calendar))].sort();
  return COLORS[names.indexOf(calendar) % COLORS.length];
}

function parse(raw) {
  const seen = new Set();
  return raw
    .map((e) => ({ ...e, calendar: e.calendar || e.backend, from: new Date(e.start), to: new Date(e.end) }))
    .filter((e) => {
      const key = [e.calendar, e.uid, e.start].join("|");
      if (isNaN(e.from) || isNaN(e.to) || seen.has(key)) return false;
      return seen.add(key);
    })
    .sort((a, b) => a.from - b.from || b.to - a.to);
}

const visible = () => events.filter((e) => !hidden.has(e.calendar));
const cancelled = (e) => /cancel/i.test(e.status || "");
const allDay = (e) => e.whole_day || e.to - e.from >= 24 * 36e5;
const times = (e) => (e.whole_day ? "All day" : `${clock.format(e.from)} to ${clock.format(e.to)}`);

function eventButton(e) {
  const button = el("button", "event");
  button.type = "button";
  button.style.setProperty("--cal", color(e.calendar));
  button.classList.toggle("past", e.to < new Date());
  button.classList.toggle("off", cancelled(e));
  button.append(el("b", "", e.summary || "Untitled"));
  if (!allDay(e)) button.append(el("span", "", times(e)));
  button.addEventListener("click", () => showDetails(e));
  return button;
}

// Events that overlap share the width of the day.
function place(list, track, day, firstHour) {
  let group = [];
  let groupEnd = 0;
  const flush = () => {
    const columns = [];
    for (const item of group) {
      let c = columns.findIndex((end) => end <= item.top);
      if (c < 0) c = columns.length;
      columns[c] = item.bottom;
      item.column = c;
    }
    for (const item of group) {
      const { style } = item.node;
      style.top = `calc(var(--hour) * ${item.top - firstHour})`;
      style.height = `calc(var(--hour) * ${item.bottom - item.top})`;
      style.left = `${(100 / columns.length) * item.column}%`;
      style.width = `${100 / columns.length}%`;
    }
    group = [];
  };
  for (const e of list) {
    const [top, end] = hoursOn(e, day);
    const bottom = Math.min(24, Math.max(end, top + 0.5));
    if (group.length && top >= groupEnd) flush();
    groupEnd = group.length ? Math.max(groupEnd, bottom) : bottom;
    const node = eventButton(e);
    group.push({ node, top, bottom });
    track.append(node);
  }
  flush();
}

function hoursOn(e, day) {
  const at = (d) => d.getHours() + d.getMinutes() / 60;
  return [e.from < day ? 0 : at(e.from), e.to >= addDays(day, 1) ? 24 : at(e.to)];
}

function draw() {
  const start = monday();
  const now = new Date();
  const today = addDays(now, 0);
  const inDay = (e, day) => e.from < addDays(day, 1) && (e.to > day || +e.from === +day);
  const shown = visible();

  let days = [0, 1, 2, 3, 4, 5, 6].map((i) => addDays(start, i));
  const weekendUsed = days.slice(5).some((d) => +d === +today || shown.some((e) => inDay(e, d)));
  if (!weekendUsed) days = days.slice(0, 5);
  const last = days[days.length - 1];
  $("title").textContent = fmt({ day: "numeric", month: "long", year: "numeric" }).formatRange(start, last);

  const week = $("week");
  week.replaceChildren();
  week.style.setProperty("--days", days.length);

  if (!shown.some((e) => days.some((d) => inDay(e, d)))) {
    week.append(el("p", "empty", emptyText()));
    return;
  }

  const timed = (d) => shown.filter((e) => !allDay(e) && inDay(e, d));
  let first = 8;
  let until = 18;
  for (const d of days) {
    for (const e of timed(d)) {
      const [from, to] = hoursOn(e, d);
      first = Math.min(first, Math.floor(from));
      until = Math.max(until, Math.ceil(to));
    }
  }
  week.style.setProperty("--span", until - first);

  const hours = el("div", "hours");
  for (let h = first + 1; h < until; h++) {
    const label = el("span", "", clock.format(new Date(2000, 0, 1, h)));
    label.style.top = `calc(var(--hour) * ${h - first})`;
    hours.append(label);
  }

  const columns = days.map((d) => {
    const isToday = +d === +today;
    const name = el("div", "day-name");
    name.classList.toggle("is-today", isToday);
    name.append(el("b", "", d.getDate()), ` ${fmt({ weekday: "long" }).format(d)}`);
    if (isToday) name.setAttribute("aria-current", "date");

    const bar = el("div", "all-day");
    bar.append(...shown.filter((e) => allDay(e) && inDay(e, d)).map(eventButton));

    const track = el("div", "track");
    place(timed(d), track, d, first);
    const hour = now.getHours() + now.getMinutes() / 60;
    if (isToday && hour >= first && hour <= until) {
      const line = el("div", "now");
      line.style.top = `calc(var(--hour) * ${hour - first})`;
      track.append(line);
    }
    if (!isToday && !bar.childElementCount && !track.childElementCount) {
      for (const node of [name, bar, track]) node.classList.add("is-empty");
    }
    return { name, bar, track };
  });

  // One row at a time for the grid. Phones read it day by day.
  if (matchMedia("(max-width: 47rem)").matches) {
    for (const c of columns) week.append(c.name, c.bar, c.track);
  } else {
    week.append(el("div"), ...columns.map((c) => c.name));
    week.append(el("div", "corner"), ...columns.map((c) => c.bar));
    week.append(hours, ...columns.map((c) => c.track));
  }
}

function emptyText() {
  if (!events.length) return "No events loaded yet.";
  if (hidden.size) return "No events this week in the calendars you selected.";
  const lastDay = new Date(Math.max(...events.map((e) => e.from)));
  return `No events this week. Events are loaded up to ${dayMonth.format(lastDay)}.`;
}

function drawNext() {
  const now = new Date();
  const list = visible().filter((e) => !allDay(e) && !cancelled(e));
  const current = list.find((e) => e.from <= now && e.to > now);
  const next = list.find((e) => e.from > now);
  let text = "";
  if (current) {
    text = `Now: ${current.summary || "Untitled"}, until ${clock.format(current.to)}`;
  } else if (next) {
    const minutes = Math.ceil((next.from - now) / 6e4);
    const sameDay = next.from < addDays(now, 1);
    const when = minutes < 60 ? `in ${minutes} min` : `${sameDay ? "at" : fullDate.format(next.from) + ","} ${clock.format(next.from)}`;
    text = `Next: ${next.summary || "Untitled"}, ${when}`;
  }
  $("next").textContent = text;
}

function drawCalendars() {
  const names = [...new Set(events.map((e) => e.calendar))].sort();
  $("calendars").replaceChildren(
    ...names.map((name) => {
      const button = el("button", "", name);
      button.type = "button";
      button.style.setProperty("--cal", color(name));
      button.setAttribute("aria-pressed", String(!hidden.has(name)));
      button.addEventListener("click", () => {
        if (!hidden.delete(name)) hidden.add(name);
        localStorage.setItem("hidden", JSON.stringify([...hidden]));
        button.setAttribute("aria-pressed", String(!hidden.has(name)));
        draw();
        drawNext();
      });
      return button;
    }),
  );
}

function plain(html) {
  const text = String(html || "").replace(/<br\s*\/?>|<\/(p|div|li)>/gi, "\n");
  return new DOMParser().parseFromString(text, "text/html").body.textContent.trim();
}

function webLink(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch {
    return null;
  }
}

function showDetails(e) {
  const dialog = $("details");
  dialog.style.setProperty("--cal", color(e.calendar));
  dialog.querySelector("h2").textContent = e.summary || "Untitled";

  const organizer = e.organizer && typeof e.organizer === "object" ? e.organizer.name || e.organizer.email : e.organizer;
  const oneDay = e.to <= addDays(e.from, 1);
  const place = e.location && !webLink(e.location) ? e.location : null;
  const rows = [
    ["When", oneDay ? `${fullDate.format(e.from)}, ${times(e).toLowerCase()}` : `${fullDate.format(e.from)} to ${fullDate.format(e.to)}`],
    ["Where", place],
    ["Organizer", organizer],
    ["Calendar", e.calendar],
    ["Status", cancelled(e) ? "Cancelled" : null],
  ].filter(([, value]) => value);
  dialog.querySelector("dl").replaceChildren(...rows.flatMap(([k, v]) => [el("dt", "", k), el("dd", "", v)]));
  dialog.querySelector(".description").textContent = plain(e.description || e.body);

  const actions = dialog.querySelector(".actions");
  actions.replaceChildren();
  const links = [
    ["Join meeting", webLink(e.conference_url) || webLink(e.location)],
    ["Open in Google Calendar", webLink(e.extra && e.extra.link)],
  ];
  for (const [label, href] of links) {
    if (!href) continue;
    const a = el("a", "", label);
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    actions.append(a);
  }
  const close = el("button", "", "Close");
  close.type = "button";
  close.addEventListener("click", () => dialog.close());
  actions.append(close);
  dialog.showModal();
}

function drawGoogle(status) {
  const text = {
    sign_in_required: "Google Calendar needs you to sign in. Its events are missing or out of date.",
    error: "Google Calendar could not be updated. jcalapi tries again every five minutes.",
  };
  const result = new URLSearchParams(location.search).get("google");
  const failed = result && result !== "ok";
  $("google").hidden = !(status.state in text) && !failed;
  $("google-text").textContent = failed
    ? result === "denied"
      ? "You cancelled the Google sign-in. Nothing was changed."
      : "The Google sign-in did not complete. Please try again."
    : text[status.state] || "";
  $("google-login").hidden = !status.can_sign_in || (status.state === "error" && !failed);
  if (!status.can_sign_in && status.state === "sign_in_required") {
    $("google-text").textContent += " No Google OAuth client is set up for the sign-in, see the README.";
  }
}

async function get(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}

async function load() {
  try {
    const [raw, status] = await Promise.all([get("/events"), get("/auth/google/status")]);
    events = parse(raw);
    drawGoogle(status);
    drawCalendars();
    $("status").textContent = `Updated at ${clock.format(new Date())}`;
  } catch (error) {
    console.error(error);
    $("status").textContent = "jcalapi does not answer. Trying again in a minute.";
  }
  draw();
  drawNext();
}

function go(weeks) {
  offset = weeks;
  draw();
}

$("prev").addEventListener("click", () => go(offset - 1));
$("today").addEventListener("click", () => go(0));
$("following").addEventListener("click", () => go(offset + 1));
$("details").addEventListener("click", (e) => e.target === $("details") && $("details").close());
matchMedia("(max-width: 47rem)").addEventListener("change", draw);
load();
setInterval(() => $("details").open || load(), 6e4);
