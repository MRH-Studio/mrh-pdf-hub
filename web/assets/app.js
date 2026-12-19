import {
  icon,
  $,
  $$,
  state,
  esc,
  note,
  api,
  tool,
  chip,
  toolCard,
  toolUrl,
  button,
  navigate,
  page,
} from "./ui.js";
import { uploadPanel, workPanel, bindUpload } from "./workspace.js";
const paths = {
  "/": "Home",
  "/tools": "All Tools",
  "/convert": "Convert",
  "/edit": "Edit",
  "/compress": "Compress",
  "/merge-split": "Merge & Split",
  "/ai-tools": "AI Tools",
};
const navIcons = [
  "home",
  "grid",
  "convert",
  "pencil",
  "layers",
  "copy",
  "spark",
];
const categories = [
  "Organize",
  "Convert",
  "Edit",
  "Compress",
  "Security",
  "OCR",
  "AI Tools",
  "More",
];
const categoryIcons = [
  "layers",
  "convert",
  "pencil",
  "compress",
  "shield",
  "scan",
  "spark",
  "grid",
];
const colors = [
  "blue",
  "orange",
  "pink",
  "green",
  "purple",
  "blue",
  "purple",
  "blue",
];
const menus = {
  "/tools": "mega",
  "/convert": "Convert",
  "/edit": "Edit",
  "/ai-tools": "AI Tools",
};
let menu = "",
  generation = 0,
  filter = "All Tools";
const tiny = (key) => icon(key, 14);
function links(mobile = false) {
  return Object.entries(paths)
    .map(
      ([url, label], i) =>
        `<a href="${url}" class="nav-link ${location.pathname === url ? "active" : ""}">${icon(navIcons[i], 16)}${label}</a>${menus[url] ? `<button class="menu-trigger" aria-label="Open ${label} menu" aria-expanded="false" data-menu="${menus[url]}">${tiny("down")}</button>` : ""}`,
    )
    .map((s, i) => `<span class="nav-unit">${s}</span>`)
    .join("");
}
function header() {
  $("#header").innerHTML =
    `<div class="topbar"><a class="brand" href="/" aria-label="MRH PDF Hub home"><img src="/assets/brand.png" alt="MRH PDF Hub" width="216" height="62"></a><nav class="navlist" aria-label="Main navigation">${links()}</nav><div class="top-actions"><label class="searchbox">${icon("search", 18)}<input id="search" type="search" placeholder="Search tools…" aria-label="Search tools" autocomplete="off"></label><button class="icon-btn" id="theme" aria-label="Switch color theme">${icon(document.body.classList.contains("dark") ? "moon" : "sun")}</button>${state.session?.user ? button(icon("user", 16) + " " + esc(state.session.user.name.split(" ")[0]) + " · " + esc(state.session.plan), "/dashboard", "small") : button("Log In", "/login", "small login-nav") + button("Sign Up", "/signup", "primary small")}<button class="icon-btn mobile-menu" data-menu="mobile" aria-label="Open navigation">${icon("menu")}</button></div><div id="pop" hidden></div></div>`;
  $("#theme").onclick = () => {
    document.body.classList.toggle("dark");
    localStorage.setItem(
      "mrh-theme",
      document.body.classList.contains("dark") ? "dark" : "light",
    );
    header();
  };
  $("#header").onclick = (e) => {
    const b = e.target.closest("[data-menu]");
    if (b) showMenu(menu === b.dataset.menu ? "" : b.dataset.menu, b);
  };
  for (const n of $$(".nav-unit", $("#header"))) {
    const b = $("button", n);
    if (b) {
      n.onmouseenter = () => {
        if (matchMedia("(hover:hover) and (min-width:961px)").matches)
          showMenu(b.dataset.menu, b);
      };
    }
  }
  $("#search").oninput = (e) => search(e.target.value);
  $("#search").onfocus = (e) => {
    if (e.target.value) search(e.target.value);
  };
  $("#search").onkeydown = (e) => {
    if (e.key === "Enter") {
      const a = $(".result");
      if (a) a.click();
    } else if (e.key === "ArrowDown") $(".result")?.focus();
  };
}
function closeMenu() {
  menu = "";
  const p = $("#pop");
  if (p) {
    p.hidden = true;
    p.innerHTML = "";
  }
  $$("[data-menu]").forEach((b) => b.setAttribute("aria-expanded", "false"));
}
function menuItems(group, descriptions) {
  return state.tools
    .filter((t) => t.category === group)
    .map(
      (t) =>
        `<a class="menu-item ${t.color}" href="${toolUrl(t)}">${descriptions ? chip(t) : icon(t.icon, 16)}<span><b>${esc(t.name)}</b>${descriptions ? `<small>${esc(t.description)}</small>` : ""}</span></a>`,
    )
    .join("");
}
function showMenu(name, b) {
  closeMenu();
  if (!name) return;
  menu = name;
  const p = $("#pop");
  p.hidden = false;
  b?.setAttribute("aria-expanded", "true");
  p.style.right = "";
  p.style.left = "";
  if (name === "mobile") {
    p.className = "popover mobile-panel";
    p.innerHTML = links(true);
    return;
  }
  if (name === "mega") {
    p.className = "popover mega";
    p.innerHTML = categories
      .map(
        (g, i) =>
          `<section class="menu-group ${colors[i]}"><a class="menu-head" href="/tools?category=${encodeURIComponent(g)}">${icon(categoryIcons[i], 23)}${g}</a>${menuItems(g, false)}</section>`,
      )
      .join("");
    return;
  }
  p.className = "popover flyout";
  if (b && innerWidth > 960) {
    p.style.left =
      Math.min(
        innerWidth - 335,
        Math.max(10, b.getBoundingClientRect().left - 125),
      ) + "px";
    p.style.right = "auto";
  }
  p.innerHTML = `<h3>${icon(name === "AI Tools" ? "spark" : "grid", 19)} ${name}${name.endsWith("Tools") ? "" : " Tools"}</h3>${menuItems(name, name === "AI Tools")}<a class="btn primary" href="/tools?category=${encodeURIComponent(name)}">Explore all ${esc(name)} tools ${tiny("arrow")}</a>`;
}
function search(q) {
  if (!q.trim()) return closeMenu();
  closeMenu();
  menu = "search";
  const p = $("#pop");
  p.className = "popover flyout";
  p.style.left = "";
  p.style.right = "3%";
  p.hidden = false;
  const hits = state.tools
    .filter((t) =>
      (t.name + " " + t.description)
        .toLowerCase()
        .includes(q.trim().toLowerCase()),
    )
    .slice(0, 10);
  p.innerHTML =
    hits
      .map(
        (t) =>
          `<a class="result" href="${toolUrl(t)}">${esc(t.name)} <small>${t.category}</small></a>`,
      )
      .join("") || '<p class="muted">No matching tools.</p>';
}
function footer() {
  const legal = [
    ["Privacy", "privacy"],
    ["Terms", "terms"],
    ["Refunds", "refund-policy"],
    ["Cancellation", "cancellation"],
    ["Cookies", "cookies"],
    ["File retention", "retention"],
    ["Contact", "contact"],
  ];
  $("#footer").innerHTML =
    `<div class="foot"><span><strong>MRH PDF Hub</strong> · A product of MRHStudio</span><nav aria-label="Footer">${legal.map(([n, p]) => `<a href="/${p}">${n}</a>`).join("")}</nav></div><a class="help-btn" href="/help">${icon("chat", 16)} Help</a>`;
}
const benefits = [
  [
    "shield",
    "Secure & Private",
    "Private file access and automatic document expiry.",
  ],
  [
    "bolt",
    "Fast Processing",
    "Queue your PDF tasks and follow their progress.",
  ],
  [
    "devices",
    "Works Everywhere",
    "Use your desktop, tablet or mobile browser.",
  ],
  [
    "infinity",
    "All-in-One Solution",
    "44 tools and features for work, study and daily needs.",
  ],
];
function hero(chosen) {
  return `<section class="hero"><div class="hero-inner"><div class="hero-copy"><span class="badge">${icon("bolt", 15)} All-in-One PDF Toolkit</span><h1>MRH <em>PDF</em> <i>Hub</i></h1><h2>All Your PDF Tools. One Hub.</h2><p>Merge, split, compress, convert, edit and more — powerful, fast and secure PDF tools in one place.</p><div class="ctas">${button(icon("rocket", 18) + " Get Started Free " + tiny("arrow"), "/get-started", "white")}${button('<span class="gold">' + icon("crown", 19) + "</span> Upgrade to Premium", "/premium", "ghost")}</div><div class="ticks">${["Free Tools", "No Platform Watermark", "Secure & Private"].map((s) => `<span>${icon("check", 18).replace('class="icon"', 'class="icon tick"')}${s}</span>`).join("")}</div></div><div class="art-wrap"><img class="art" src="/assets/toolkit.png" alt="" width="425" height="310"></div><div>${chosen ? workPanel(chosen) : uploadPanel()}</div></div></section>`;
}
const quick = () =>
  `<div class="quick-grid">${["merge-pdf", "split-pdf", "compress-pdf", "convert", "edit-pdf"].map((s) => (s === "convert" ? toolCard({ slug: "convert", name: "Convert PDF", description: "Convert PDFs to and from Office and image files.", icon: "convert", color: "orange" }, "quick").replace("/tools/convert", "/convert") : toolCard(tool(s), "quick"))).join("")}</div>`;
function grid(title, items, compact, filters) {
  const compactSlugs = [
    "merge-pdf",
    "split-pdf",
    "compress-pdf",
    "pdf-to-word",
    "pdf-to-excel",
    "pdf-to-powerpoint",
    "jpg-to-pdf",
    "edit-pdf",
    "rotate-pdf",
    "add-watermark",
    "page-numbers",
    "protect-pdf",
  ];
  return `<section id="directory"><div class="section-title"><h2>${icon("grid", 24)} ${esc(title)}</h2><a href="/tools" class="link">View All Tools ${tiny("arrow")}</a></div>${filters ? `<div class="filters">${["All Tools", ...categories].map((c) => `<button class="filter ${filter === c ? "on" : ""}" data-filter="${c}">${c}</button>`).join("")}</div>` : ""}${
    compact
      ? `<div class="tiles">${compactSlugs
          .map((s) => tool(s))
          .map(
            (t) =>
              `<a class="tile ${t.color}" href="${toolUrl(t)}">${icon(t.icon, 29)}${t.name}</a>`,
          )
          .join(
            "",
          )}<a class="tile purple" href="/tools">${icon("grid", 28)}More Tools</a></div>`
      : `<div class="cards">${items.map((t) => toolCard(t)).join("")}</div>`
  }</section>`;
}
function home(path) {
  const category = {
    "/convert": "Convert",
    "/edit": "Edit",
    "/ai-tools": "AI Tools",
    "/merge-split": "Organize",
  }[path];
  const chosen =
    path === "/compress"
      ? tool("compress-pdf")
      : path.startsWith("/tools/")
        ? tool(path.slice(7))
        : null;
  if (chosen?.slug === "automated-workflows")
    return navigate("/workflows/builder", true);
  if (path.startsWith("/tools/") && !chosen)
    return page(
      "Tool not found",
      "Browse the directory to select a PDF tool.",
      button("All tools", "/tools"),
    );
  const full = path === "/tools";
  filter = new URLSearchParams(location.search).get("category") || "All Tools";
  const items = state.tools.filter((t) =>
    category
      ? t.category === category
      : !full || filter === "All Tools" || t.category === filter,
  );
  const name = chosen?.name || paths[path] || "Home";
  document.title = name + " · MRH PDF Hub";
  $("#main").innerHTML =
    (state.session?.announcement
      ? `<div class="strip">${esc(state.session.announcement)}</div>`
      : "") +
    hero(chosen) +
    `<div class="wrap">${full ? "" : quick()}${grid(category ? (category === "AI Tools" ? "AI PDF Tools" : category + " PDF Tools") : "All PDF Tools", items, !full && !category, full)}<div class="benefits">${benefits.map(([k, n, d]) => `<div class="benefit">${icon(k, 35)}<div><b>${n}</b><small>${d}</small></div></div>`).join("")}</div><section class="premium-banner"><span class="gold">${icon("crown", 37)}</span><div><h2>Unlock More with MRH PDF Hub Premium</h2><p>Get higher file limits, batch processing, AI tools and an ad-free experience.</p></div>${button("Upgrade to Premium " + tiny("arrow"), "/premium", "white")}</section></div>`;
  bindUpload(chosen);
  $$("[data-filter]").forEach(
    (b) =>
      (b.onclick = () => {
        history.replaceState(
          {},
          "",
          "/tools?category=" + encodeURIComponent(b.dataset.filter),
        );
        home("/tools");
      }),
  );
}
async function route() {
  const gen = ++generation;
  closeMenu();
  header();
  footer();
  const path = location.pathname.replace(/\/$/, "") || "/";
  if (path.startsWith("/admin")) {
    const admin = await import("./admin.js");
    if (gen === generation) await admin.render();
    return;
  }
  if (state.session?.maintenance && path !== "/login") {
    page("Scheduled maintenance", state.session.maintenance_message, "");
    return;
  }
  if (path in paths || path.startsWith("/tools/")) home(path);
  else {
    const mod = await import("./pages.js");
    if (gen === generation) await mod.render(path);
  }
}
window.addEventListener("mrh-route", () => {
  scrollTo(0, 0);
  route().catch((e) =>
    page("Service unavailable", e.message, button("Return home", "/")),
  );
});
window.addEventListener("popstate", () =>
  window.dispatchEvent(new Event("mrh-route")),
);
document.addEventListener("click", (e) => {
  if (!(e.target instanceof Element)) return;
  const a = e.target.closest("a");
  if (!e.target.closest("#header")) closeMenu();
  if (
    !a?.hasAttribute("href") ||
    e.defaultPrevented ||
    e.button !== 0 ||
    e.ctrlKey ||
    e.metaKey ||
    e.shiftKey ||
    a.hasAttribute("download") ||
    a.target ||
    a.origin !== location.origin ||
    a.pathname.startsWith("/api/") ||
    a.getAttribute("href").startsWith("#")
  )
    return;
  e.preventDefault();
  navigate(a.pathname + a.search + a.hash);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeMenu();
});
document.addEventListener("focusin", (e) => {
  if (!(e.target instanceof Element)) return;
  if (!e.target.closest("#header")) closeMenu();
});
$("#header").addEventListener("mouseleave", () => {
  if (menu !== "search") closeMenu();
});
try {
  document.body.classList.toggle(
    "dark",
    localStorage.getItem("mrh-theme") === "dark",
  );
} catch {}
state.tools = await (await fetch("/catalog.json")).json();
try {
  state.session = await api("/session");
} catch {}
await route().catch((e) =>
  page("Service unavailable", e.message, button("Return home", "/")),
);
