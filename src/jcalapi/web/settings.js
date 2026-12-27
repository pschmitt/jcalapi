"use strict";

const STATE = {
  on: "On",
  off: "Off",
  attention: "Needs attention",
};
const LOGIN = {
  stored_login: "Uses a stored login, no sign-in needed",
  oauth_client: "Uses the sign-in from this web page",
  unreadable: "The credentials file cannot be read",
};

function ago(iso) {
  const minutes = Math.round((Date.now() - new Date(iso)) / 6e4);
  const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  if (minutes < 1) return "just now";
  if (minutes < 60) return relative.format(-minutes, "minute");
  if (minutes < 60 * 24) return relative.format(-Math.round(minutes / 60), "hour");
  if (minutes < 60 * 24 * 60) return relative.format(-Math.round(minutes / 1440), "day");
  return `in ${new Date(iso).toLocaleDateString(undefined, { month: "long", year: "numeric" })}`;
}

function table(options) {
  const node = el("table");
  const body = node.appendChild(el("tbody"));
  for (const o of options) {
    const row = body.appendChild(el("tr"));
    const head = row.appendChild(el("th", "", o.label));
    head.scope = "row";
    let text = o.value;
    if (o.secret) text = o.set ? "Set, hidden" : null;
    else if (o.value && !o.set) text = `${o.value} (default)`;
    const missing = o.required && !o.set;
    row.appendChild(el("td", missing ? "missing" : text ? "" : "unset", text || (missing ? "Missing" : "Not set")));
    row.appendChild(el("td")).append(el("code", "", o.name));
  }
  return node;
}

function backend(b, meta) {
  const failed = b.enabled && b.error;
  const state = failed ? "attention" : b.enabled ? "on" : "off";
  const section = el("section", `setting ${state}`);
  const head = section.appendChild(el("div", "setting-head"));
  head.append(el("h2", "", b.title), el("span", "state", STATE[state]));

  let text;
  if (!b.enabled) text = `To turn it on, set ${b.missing.join(", ")}.`;
  else if (failed) text = b.error === "SignInRequired" ? "Google needs you to sign in again." : `The last update failed (${b.error}). jcalapi keeps trying.`;
  else text = LOGIN[b.login] || "";
  if (b.enabled && meta) text += `${text ? ". " : ""}${meta.entries} events, updated ${ago(meta["last-update"])}`;
  if (text) section.append(el("p", "", text.replace(/\.?$/, ".").replace("..", ".")));

  if (b.id === "google" && b.enabled && b.can_sign_in) {
    const link = section.appendChild(label(el("a", "button"), "login", failed ? "Sign in with Google" : "Sign in with a different login"));
    link.href = "/auth/google/login";
  }
  const details = section.appendChild(el("details"));
  details.open = b.enabled;
  details.append(el("summary", "", "Settings"), table(b.options));
  return section;
}

async function load() {
  try {
    const [settings, meta] = await Promise.all([get("/settings.json"), get("/meta")]);
    const general = el("section", "setting");
    general.append(el("h2", "", "General"), el("p", "", `Calendars are updated every ${settings.refresh_minutes} minutes.`), table(settings.general));
    $("settings").replaceChildren(...settings.backends.map((b) => backend(b, meta[b.id])));
    $("general").replaceChildren(general);
  } catch (error) {
    console.error(error);
    $("settings").replaceChildren(el("p", "", "jcalapi does not answer. Reload the page to try again."));
  }
}

load();
