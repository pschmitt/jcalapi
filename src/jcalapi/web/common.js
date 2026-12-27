"use strict";

const $ = (id) => document.getElementById(id);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

const ICONS = {
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  done: "m5 12.5 4.5 4.5L19 7.5",
  play: "M7 4.5v15l12-7.5z",
  open: "M14 4h6v6M20 4l-9 9M18 14v6H4V6h6",
  video: "M3 6h12v12H3zM15 10.5l6-3.5v10l-6-3.5",
  close: "M6 6l12 12M18 6 6 18",
  login: "M14 4h6v16h-6M4 12h11M11 8l4 4-4 4",
  spinner: "M12 3a9 9 0 1 0 9 9",
};

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", `icon ${name}`);
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

// Sets the icon and the text of a button or link
function label(node, name, text) {
  node.replaceChildren(icon(name), text);
  return node;
}

async function get(path, method = "GET") {
  const response = await fetch(location.origin + path, { method });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}
