import { $, $$, esc, icon, api, note } from "./ui.js";
import {
  groups,
  sections,
  sectionUrl,
  loading,
  report,
} from "./admin-common.js";

const rail = $("#rail"),
  menu = $("#mobile-nav"),
  small = matchMedia("(max-width: 760px)");
function pref(name) {
  try {
    return localStorage.getItem("mrh-admin-" + name);
  } catch {
    return null;
  }
}
function persist(name, value) {
  try {
    localStorage.setItem("mrh-admin-" + name, value);
  } catch {}
}
document.body.dataset.theme = pref("theme") === "dark" ? "dark" : "light";
document.body.classList.toggle("compact", pref("rail") === "compact");
const navigation = document.createElement("div");
navigation.className = "nav-inner";
navigation.innerHTML =
  '<div class="brand-row"><div class="brand">' +
  icon("form", 32) +
  '<span><strong>MRH PDF Hub</strong><small>Administration by MRHStudio</small></span></div><button id="close-nav" aria-label="Close navigation">×</button></div><nav>' +
  Object.entries(groups)
    .map(
      ([group, entries]) =>
        '<div class="nav-group"><h2>' +
        esc(group) +
        "</h2>" +
        entries
          .map(
            ([name, key]) =>
              '<button data-section="' +
              esc(name) +
              '" title="' +
              esc(name) +
              '" aria-label="' +
              esc(name) +
              '">' +
              icon(key, 17) +
              "<span>" +
              esc(name) +
              "</span></button>",
          )
          .join("") +
        "</div>",
    )
    .join("") +
  "</nav>";
rail.append(navigation);
menu.addEventListener("close", () => {
  rail.append(navigation);
  updateNav();
});
$("#close-nav").onclick = () => menu.close();
small.addEventListener("change", () => {
  if (menu.open) menu.close();
  updateNav();
});
function updateNav() {
  $("#nav-switch").setAttribute(
    "aria-expanded",
    String(
      small.matches ? menu.open : !document.body.classList.contains("compact"),
    ),
  );
}
function go(name, query = "") {
  history.pushState({ query }, "", sectionUrl(name));
  render();
}
for (const el of $$("[data-section]"))
  el.onclick = () => go(el.dataset.section);
const admin = document.body.dataset.administrator || "";
$("#toolbar").innerHTML =
  '<button class="icon-btn" id="nav-switch" aria-label="Toggle sidebar">' +
  icon("menu") +
  '</button><div class="crumb"><a aria-label="Administration overview" href="/admin">' +
  icon("home", 16) +
  '</a><span>Administration</span><i>/</i><b id="crumb-page"></b></div><div class="tools"><button id="find" aria-label="Search administration">' +
  icon("search", 16) +
  '<span>Search administration</span><kbd>Ctrl K</kbd></button><button id="theme" class="icon-btn" aria-label="Change theme"></button><details id="profile"><summary aria-label="Administrator profile"><span class="avatar">' +
  icon("user", 17) +
  "</span><b>Administrator</b>" +
  icon("down", 14) +
  '</summary><div class="profile-menu"><strong>' +
  esc(admin) +
  '</strong><small>Super administrator</small><button id="logout">Sign out</button></div></details></div>';
$("#nav-switch").onclick = () => {
  if (small.matches) {
    menu.append(navigation);
    menu.showModal();
  } else {
    document.body.classList.toggle("compact");
    persist(
      "rail",
      document.body.classList.contains("compact") ? "compact" : "full",
    );
  }
  updateNav();
};
$("#nav-switch").insertAdjacentHTML(
  "afterend",
  '<div class="mobile-brand">' +
    icon("form", 24) +
    "<span><strong>MRH PDF Hub</strong><small>Administration by MRHStudio</small></span></div>",
);
function themeButton() {
  const dark = document.body.dataset.theme === "dark";
  $("#theme").innerHTML = icon(dark ? "sun" : "moon", 19);
  $("#theme").setAttribute(
    "aria-label",
    "Switch to " + (dark ? "light" : "dark") + " theme",
  );
}
themeButton();
$("#theme").onclick = () => {
  const value = document.body.dataset.theme === "dark" ? "light" : "dark";
  document.body.dataset.theme = value;
  persist("theme", value);
  themeButton();
};
$("#logout").onclick = async () => {
  try {
    await api("/auth/logout", "POST");
    location.replace("/admin");
  } catch (e) {
    note(e.message);
  }
};
document.addEventListener("click", (e) => {
  if (e.target instanceof Element && !e.target.closest("#profile"))
    $("#profile").open = false;
});
const finder = $("#finder");
finder.innerHTML =
  '<div class="dialog-head"><h2 id="finder-title">Search administration</h2><button aria-label="Close search">×</button></div><input type="search" aria-label="Search sections or records" placeholder="Search users, payments, tools or sections" maxlength="100"><div class="finder-results"></div>';
$("button", finder).onclick = () => finder.close();
function results() {
  const query = $("input", finder).value.trim().toLowerCase();
  const matches = sections
    .filter(([s]) => s.toLowerCase().includes(query))
    .map(
      ([s, k]) =>
        '<button data-target="' +
        esc(s) +
        '">' +
        icon(k, 18) +
        esc(s) +
        icon("next", 15) +
        "</button>",
    )
    .join("");
  const lookups = query
    ? [
        "User Management",
        "Payments & Refunds",
        "Tools Management",
        "Support & Helpline",
      ]
        .map(
          (name) =>
            '<button data-search data-target="' +
            esc(name) +
            '">' +
            icon("search", 16) +
            "Search " +
            esc(name) +
            icon("next", 15) +
            "</button>",
        )
        .join("")
    : "";
  $(".finder-results", finder).innerHTML = matches + lookups;
}
$("input", finder).oninput = results;
finder.onclick = (e) => {
  const item = e.target.closest("[data-target]");
  if (item)
    go(
      item.dataset.target,
      item.hasAttribute("data-search")
        ? $("input", finder).value.trim().slice(0, 100)
        : "",
    );
};
$("#find").onclick = () => {
  finder.showModal();
  $("input", finder).value = "";
  results();
  $("input", finder).focus();
};
document.addEventListener("keydown", (e) => {
  if (
    (e.ctrlKey || e.metaKey) &&
    e.key.toLowerCase() === "k" &&
    !$("dialog[open]")
  ) {
    e.preventDefault();
    $("#find").click();
  }
});
let renderId = 0;
async function render() {
  const id = ++renderId;
  for (const d of $$("dialog[open]"))
    if (d instanceof HTMLDialogElement) d.close();
  const search = new URLSearchParams(location.search);
  const [name, key, desc] =
    sections.find(([s]) => s === search.get("section")) || sections[0];
  document.title = name + " · MRH PDF Hub Administration";
  $("#crumb-page").textContent = name;
  for (const el of $$("[data-section]")) {
    if (el.dataset.section === name) el.setAttribute("aria-current", "page");
    else el.removeAttribute("aria-current");
  }
  $("#main").innerHTML =
    '<div class="page-heading"><div><h1>' +
    esc(name) +
    "</h1><p>" +
    esc(desc) +
    '</p></div><button id="refresh" aria-label="Refresh current page">' +
    icon("rotate", 16) +
    '<span>Refresh</span></button></div><div id="admin-body">' +
    loading +
    "</div>";
  $("#refresh").onclick = render;
  const root = $("#admin-body");
  updateNav();
  window.scrollTo(0, 0);
  try {
    const mod = ["Overview", "Server Monitoring"].includes(name)
      ? await import("./admin-overview.js")
      : [
            "Pricing & Plans",
            "AI Management",
            "Website Settings",
            "Announcements",
            "Maintenance Mode",
            "Admin Settings",
          ].includes(name)
        ? await import("./admin-settings.js")
        : await import("./admin-records.js");
    if (id === renderId) await mod.show(root, name, key);
  } catch (e) {
    if (id === renderId) report(root, e, render);
  }
}
window.addEventListener("popstate", render);
render();
