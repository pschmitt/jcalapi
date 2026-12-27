"use strict";

const EXAMPLES = [
  { title: "What is on today", text: "Events that have not ended yet.", path: "/today" },
  { title: "What is happening right now", path: "/now" },
  { title: "Another day", text: "Use tomorrow, yesterday, monday or a number of days such as +3 or -1.", path: "/agenda/+3" },
  { title: "Leave calendars out", text: "Works with today, tomorrow, now and agenda. Repeat it for more calendars.", path: "/today", ignore: true },
  { title: "Everything that is loaded", text: "Add /google, /exchange or /confluence to get only that one.", path: "/events" },
  { title: "When each calendar was updated", path: "/meta" },
  { title: "Update all calendars now", text: "This one is a POST request and takes a few seconds.", path: "/reload", method: "POST" },
];

function command(example, path) {
  return `curl -s ${example.method ? `-X ${example.method} ` : ""}'${location.origin}${path}'`;
}

function copyButton(text) {
  const button = el("button", "", "Copy");
  button.type = "button";
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text);
      button.textContent = "Copied";
    } catch {
      button.textContent = "Select and copy";
    }
    setTimeout(() => (button.textContent = "Copy"), 2000);
  });
  return button;
}

function snippet(text) {
  const row = el("div", "snippet");
  row.append(el("pre", "", text), copyButton(text));
  return row;
}

function shorten(data) {
  const text = Array.isArray(data) ? JSON.stringify(data.slice(0, 2), null, 2) : JSON.stringify(data, null, 2);
  return text.length > 4000 ? `${text.slice(0, 4000)}\n…` : text;
}

function tryButton(path, output) {
  const button = el("button", "", "Try it");
  button.type = "button";
  button.addEventListener("click", async () => {
    button.disabled = true;
    output.hidden = false;
    try {
      const data = await get(path);
      const count = Array.isArray(data) ? `${data.length} ${data.length === 1 ? "event" : "events"}${data.length > 2 ? ", showing the first 2" : ""}` : "Answer";
      output.replaceChildren(el("p", "", count), el("pre", "", shorten(data)));
    } catch (error) {
      output.replaceChildren(el("p", "", `The request failed (${error.message}).`));
    }
    button.disabled = false;
  });
  return button;
}

function draw(calendars) {
  const ignored = calendars[0] || "Holidays";
  $("examples").replaceChildren(
    ...EXAMPLES.map((example) => {
      const path = example.ignore ? `${example.path}?ignore_calendars=${encodeURIComponent(ignored).replaceAll("'", "%27")}` : example.path;
      const section = el("section", "setting");
      section.append(el("h2", "", example.title));
      if (example.text) section.append(el("p", "", example.text));
      const row = snippet(command(example, path));
      section.append(row);
      if (!example.method) {
        const output = el("div", "output");
        output.hidden = true;
        output.setAttribute("aria-live", "polite");
        row.append(tryButton(path, output));
        section.append(output);
      }
      return section;
    }),
  );
}

$("jq").append(snippet(`curl -s '${location.origin}/today' | jq -r 'sort_by(.start)[] | "\\(.start[11:16]) \\(.summary)"'`));
draw([]);
get("/events").then((events) => draw([...new Set(events.map((e) => e.calendar).filter(Boolean))].sort())).catch(console.error);
