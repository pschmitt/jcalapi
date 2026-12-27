"use strict";

const EXAMPLES = [
  { title: "What is on today", text: "Events of today that have not ended yet.", path: "/today" },
  { title: "What is happening right now", text: "Events that have started and not ended yet.", path: "/now" },
  { title: "Another day", text: "Use tomorrow, yesterday, monday or a number of days such as +3 or -1.", path: "/agenda/+3" },
  { title: "Leave calendars out", text: "Works with today, tomorrow, now and agenda. Repeat it for more calendars.", path: "/today", ignore: true },
  { title: "Everything that is loaded", text: "Add /google, /exchange or /confluence to get only that one.", path: "/events" },
  { title: "When each calendar was updated", text: "Also says how many events each one has.", path: "/meta" },
  { title: "Update all calendars now", text: "This one is a POST request and takes a few seconds.", path: "/reload", method: "POST" },
  { title: "Today as a plain list", text: "Combine it with jq for scripts and status bars.", path: "/today", pipe: ` | jq -r 'sort_by(.start)[] | "\\(.start[11:16]) \\(.summary)"'`, list: true },
];

let secret = false; // whether jcalapi asks for a password

function command(example, path) {
  return `curl -s ${secret ? '-u ":$JCALAPI_SECRET" ' : ""}${example.method ? `-X ${example.method} ` : ""}'${location.origin}${path}'`;
}

function copyButton(text) {
  const button = label(el("button", "copy-button"), "copy", "Copy");
  button.type = "button";
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text);
      label(button, "done", "Copied");
    } catch {
      label(button, "close", "Select and copy");
    }
    setTimeout(() => label(button, "copy", "Copy"), 2000);
  });
  return button;
}

function addressRow(title, address) {
  const row = el("div", "snippet");
  row.append(el("pre", "", address), copyButton(address));
  const section = el("section", "feed");
  section.append(el("h3", "", title), row);
  return section;
}

function drawFeeds(feeds) {
  const names = feeds.map((f) => f.name);
  $("feeds").replaceChildren(
    ...feeds.map((feed) => {
      const twice = names.filter((n) => n === feed.name).length > 1;
      return addressRow(feed.name ? feed.name + (twice ? ` (${feed.backend})` : "") : "All calendars", location.origin + feed.path);
    }),
  );
}

const MAX_EVENTS = 10;
const wide = matchMedia("(min-width: 75rem)");
let answered = null; // the section whose answer is shown

// Next to the commands if there is room, otherwise below the one that ran
function placeAnswer() {
  if (wide.matches || !answered) $("side").append($("answer"));
  else answered.append($("answer"));
  $("side").hidden = !wide.matches;
}

// Wraps every match in a span. kindOf returns [class, text], the rest of the
// match stays plain.
function highlight(text, token, kindOf) {
  const pre = el("pre", "code");
  let end = 0;
  for (const match of text.matchAll(token)) {
    const [kind, part] = kindOf(match);
    pre.append(text.slice(end, match.index), el("span", kind, part), match[0].slice(part.length));
    end = match.index + match[0].length;
  }
  pre.append(text.slice(end));
  return pre;
}

function coloredJson(json) {
  const token = /("(?:\\.|[^"\\])*")(\s*:)?|\b(?:true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g;
  return highlight(json, token, ([text, string, colon]) => [colon ? "key" : string ? "string" : text === "null" ? "null" : "number", string || text]);
}

function coloredCommand(command) {
  const token = /'[^']*'|"[^"]*"|(?<=^|\| )\w+|-\w+|\b[A-Z]+\b/g;
  return highlight(command, token, ([text]) => [/^['"]/.test(text) ? "string" : text[0] === "-" ? "number" : /^[A-Z]+$/.test(text) ? "number" : "key", text]);
}

function summary(data) {
  if (!Array.isArray(data)) return "";
  const count = `${data.length} ${data.length === 1 ? "event" : "events"}`;
  return data.length > MAX_EVENTS ? `${count}, showing the first ${MAX_EVENTS}.` : `${count}.`;
}

function jsonAnswer(data) {
  const shown = Array.isArray(data) ? data.slice(0, MAX_EVENTS) : data;
  return coloredJson(JSON.stringify(shown, null, 2));
}

function listAnswer(data) {
  const lines = [...data].sort((a, b) => (a.start < b.start ? -1 : 1)).map((e) => `${e.start.slice(11, 16)} ${e.summary}`);
  return el("pre", "", lines.join("\n") || "(no output)");
}

function tryButton(example, path, section) {
  const button = label(el("button"), "play", "Try it");
  button.type = "button";
  button.addEventListener("click", async () => {
    button.disabled = true;
    label(button, "spinner", "Try it");
    let content;
    try {
      const data = await get(path, example.method);
      const text = summary(data);
      content = [...(text ? [el("p", "", text)] : []), example.list ? listAnswer(data) : jsonAnswer(data)];
    } catch (error) {
      content = [el("p", "", `The request failed (${error.message}).`)];
    }
    answered = section;
    $("answer").replaceChildren(el("h2", "", example.title), ...content);
    placeAnswer();
    button.disabled = false;
    label(button, "play", "Try it");
  });
  return button;
}

function draw(calendars) {
  const ignored = calendars[0] || "Holidays";
  $("examples").replaceChildren(
    ...EXAMPLES.map((example) => {
      const path = example.ignore ? `${example.path}?ignore_calendars=${encodeURIComponent(ignored).replaceAll("'", "%27")}` : example.path;
      const text = command(example, path) + (example.pipe || "");
      const section = el("section", "setting");
      const row = el("div", "snippet");
      row.append(coloredCommand(text), copyButton(text), tryButton(example, path, section));
      section.append(el("h2", "", example.title), el("p", "", example.text), row);
      return section;
    }),
  );
}

wide.addEventListener("change", placeAnswer);
placeAnswer();
draw([]);
drawFeeds([{ path: "/calendar.ics" }]);
$("caldav").replaceChildren(addressRow("CalDAV", `${location.origin}/dav/`));
Promise.all([get("/events"), get("/settings.json")])
  .then(([events, settings]) => {
    drawFeeds(settings.feeds);
    secret = settings.general.some((o) => o.name === "JCALAPI_SECRET" && o.set);
    if (secret) $("login").textContent = "Every address answers with JSON and asks for the password. The commands take it from JCALAPI_SECRET in your terminal.";
    if (!answered) draw([...new Set(events.map((e) => e.calendar).filter(Boolean))].sort());
  })
  .catch(console.error);
label($("reference"), "open", "Open the reference");
