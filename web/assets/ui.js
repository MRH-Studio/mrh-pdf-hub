import { icon } from "./icons.js";
export { icon };
export const $ = (s, root = /** @type {ParentNode} */ (document)) => root.querySelector(s);
/** @param {string} s @param {ParentNode} [root] */
export const $$ = (s, root = document) => [...root.querySelectorAll(s)].filter((el) => el instanceof HTMLElement);
/** @param {unknown} [value] */
export const esc = (value = "") =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
export const state = { tools: [], session: null, files: [] };
export const tool = (slug) => state.tools.find((t) => t.slug === slug);
export const button = (label, path, kind = "") =>
  `<a class="btn ${kind}" href="${path}">${label}</a>`;
export const money = (paise) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(paise / 100);
export const applicationZone = () => document.body.dataset.timezone || state.session?.application_timezone || "Asia/Kolkata";
export const date = (v) => (v ? new Date(v).toLocaleString(undefined, { timeZone: applicationZone(), timeZoneName: "short" }) : "—");
export const pretty = (v) => esc(JSON.stringify(v, null, 2));
let noticeTimer;
export function note(message) {
  const el = $("#notice");
  el.textContent = message;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => (el.textContent = ""), 4500);
}
export async function api(path, method = "GET", data, headers = {}) {
  const form = data instanceof FormData;
  const res = await fetch("/api" + path, {
    method,
    credentials: "same-origin",
    headers: {
      "X-MRH-Request": "1",
      ...headers,
      ...(!form && data !== undefined
        ? { "Content-Type": "application/json" }
        : {}),
    },
    body: data === undefined ? undefined : form ? data : JSON.stringify(data),
  });
  const body = await res
    .json()
    .catch(() => ({ detail: "Service unavailable. Please try again." }));
  if (!res.ok)
    throw Error(
      Array.isArray(body.detail)
        ? body.detail.map((v) => v.msg).join(". ")
        : body.detail || "Request failed.",
    );
  return body;
}
/** @param {string} name @param {string} label @param {string} [type] @param {string|number} [value] @param {string} [attrs] */
export const field = (name, label, type = "text", value = "", attrs = "") =>
  `<label class="field">${esc(label)}<input name="${name}" type="${type}" value="${esc(value)}" ${attrs}></label>`;
export const area = (name, label, value = "", attrs = "") =>
  `<label class="field">${esc(label)}<textarea name="${name}" ${attrs}>${esc(value)}</textarea></label>`;
export const select = (name, label, options, selected = "") =>
  `<label class="field">${esc(label)}<select name="${name}">${options.map((o) => `<option ${o === selected ? "selected" : ""}>${esc(o)}</option>`).join("")}</select></label>`;
export const check = (name, label, required = false) =>
  `<label class="checks"><input type="checkbox" name="${name}" ${required ? "required" : ""}>${esc(label)}</label>`;
export const rawForm = (f) => Object.fromEntries(new FormData(f));
export function bindForm(id, fn) {
  const f = $(id);
  if (!f) return;
  f.onsubmit = async (e) => {
    e.preventDefault();
    const sub = e.submitter;
    const msg = $(".status", f);
    if (msg) msg.textContent = "Working…";
    if (sub) sub.disabled = true;
    try {
      await fn(rawForm(f), f);
      if (msg && msg.textContent === "Working…") msg.textContent = "";
    } catch (err) {
      if (msg) {
        msg.textContent = err.message;
        msg.setAttribute("role", "alert");
      } else note(err.message);
    } finally {
      if (sub) sub.disabled = false;
    }
  };
}
export const submit = (label) =>
  `<div class="actions"><button class="btn primary" type="submit">${esc(label)} ${icon("arrow", 16)}</button></div><div class="status" aria-live="polite"></div>`;
export function page(title, lead, content, narrow = false) {
  $("#main").innerHTML =
    `<div class="page ${narrow ? "narrow" : ""}"><a class="back" href="/">← Home</a><h1>${esc(title)}</h1>${lead ? `<p class="muted">${esc(lead)}</p>` : ""}${content}</div>`;
  document.title = title + " · MRH PDF Hub";
}
export const chip = (t) =>
  `<span class="chip ${t.color}">${icon(t.icon, 32)}</span>`;
export const toolUrl = (t) =>
  t.slug === "automated-workflows" ? "/workflows/builder" : "/tools/" + t.slug;
export function toolCard(t, kind = "tool-card") {
  return `<a href="${toolUrl(t)}" class="${kind} ${t.color}">${chip(t)}<span><b>${esc(t.name)}</b><small>${esc(t.description)}</small></span>${icon("next", 15).replace('class="icon"', 'class="icon end"')}</a>`;
}
export function navigate(path, replace = false) {
  if (replace) history.replaceState({}, "", path);
  else history.pushState({}, "", path);
  window.dispatchEvent(new Event("mrh-route"));
}
export const requireLogin = () => {
  if (state.session?.user) return true;
  navigate(
    "/login?next=" + encodeURIComponent(location.pathname + location.search),
    true,
  );
  return false;
};
export function comeback() {
  const n = new URLSearchParams(location.search).get("next");
  return n && /^\/(?!\/)[a-z0-9/?=&%_-]*$/i.test(n) ? n : "/dashboard";
}
