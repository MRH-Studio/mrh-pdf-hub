import { $, esc, icon, submit } from "./ui.js";

export const groups = {
  Dashboard: [
    [
      "Overview",
      "home",
      "Platform activity, payments and infrastructure at a glance.",
    ],
  ],
  "Users & Access": [
    [
      "User Management",
      "user",
      "Review accounts, manage access and adjust subscriptions.",
    ],
    [
      "Subscriptions",
      "layers",
      "Track subscription periods, billing cycles and expiration dates.",
    ],
    [
      "Workflow Trials",
      "workflow",
      "Review trial allowances and reset completed workflow usage.",
    ],
    [
      "Account Recovery & Security",
      "shield",
      "Inspect recovery requests and account security events.",
    ],
  ],
  "Billing & Payments": [
    [
      "Pricing & Plans",
      "crown",
      "Configure premium plans, discounts and UPI payments.",
    ],
    [
      "Payments & Refunds",
      "database",
      "Verify bank transactions and review payment decisions.",
    ],
  ],
  "Tools & AI": [
    [
      "Tools Management",
      "repair",
      "Manage tool availability, processing limits and timeouts.",
    ],
    [
      "AI Management",
      "spark",
      "Configure NVIDIA inference, usage limits and support knowledge.",
    ],
    [
      "AI Usage",
      "bolt",
      "Review recorded inference requests, token usage and estimated costs.",
    ],
  ],
  Infrastructure: [
    [
      "Server Monitoring",
      "devices",
      "Inspect resource usage, processing queues and worker heartbeats.",
    ],
    [
      "Guest Usage",
      "grid",
      "Inspect guest processing jobs, file sizes and outcomes.",
    ],
    [
      "SMTP Delivery",
      "chat",
      "Track outgoing mail, delivery attempts and retry schedules.",
    ],
  ],
  "Support & Security": [
    [
      "Support & Helpline",
      "chat",
      "Read conversations and respond to support tickets.",
    ],
    [
      "Security Logs",
      "shield",
      "Inspect administrative actions and account security events.",
    ],
  ],
  Configuration: [
    [
      "Website Settings",
      "lines",
      "Manage usage limits, queue weights and public policy content.",
    ],
    [
      "Announcements",
      "chat",
      "Edit and preview the announcement displayed on the homepage.",
    ],
    [
      "Maintenance Mode",
      "repair",
      "Manage public availability and the maintenance message.",
    ],
    [
      "Admin Settings",
      "lock",
      "Configure monitoring retention and the usage reset timezone.",
    ],
  ],
};
export const sections = Object.values(groups).flat();
export const sectionUrl = (name) =>
  "/admin?section=" + encodeURIComponent(name);
export const titleCase = (value) =>
  String(value)
    .replaceAll("_", " ")
    .replace(/^./, (c) => c.toUpperCase());
export const panel = (title, glyph, content) =>
  '<section class="card"><h2>' +
  icon(glyph, 18) +
  esc(title) +
  "</h2>" +
  content +
  "</section>";
export const form = (id, contents, label) =>
  '<form class="stack" id="' + id + '">' + contents + submit(label) + "</form>";
export function metrics(values) {
  return (
    '<div class="metric-grid">' +
    values
      .map(
        ([label, value, glyph]) =>
          '<div class="metric"><span class="tile-icon">' +
          icon(glyph || "layers", 22) +
          "</span><div><small>" +
          esc(label) +
          "</small><strong>" +
          esc(value) +
          "</strong></div></div>",
      )
      .join("") +
    "</div>"
  );
}
export const empty = (title, description) =>
  '<div class="empty">' +
  icon("archive", 32) +
  "<strong>" +
  esc(title) +
  "</strong><small>" +
  esc(description) +
  "</small></div>";
export function badge(value) {
  const str = String(value ?? "Unknown");
  const tone =
    /^(active|enabled|approved|verified|done|sent|resolved|online)$/i.test(str)
      ? "good"
      : /^(failed|blocked|rejected|stale)$/i.test(str)
        ? "bad"
        : /pending|queued|under review|waiting|expired/i.test(str)
          ? "warn"
          : "info";
  return '<span class="badge ' + tone + '">' + esc(titleCase(str)) + "</span>";
}
export function confirmAction(title, message, action) {
  const dialog = $("#confirm");
  dialog.innerHTML =
    '<form method="dialog" class="stack"><h2 id="confirm-title">' +
    esc(title) +
    "</h2><p>" +
    esc(message) +
    '</p><div class="actions"><button value="cancel" autofocus>Cancel</button><button class="primary" value="yes">' +
    esc(action) +
    "</button></div></form>";
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((resolve) =>
    dialog.addEventListener(
      "close",
      () => resolve(dialog.returnValue === "yes"),
      { once: true },
    ),
  );
}
export const loading =
  '<div class="skeleton" role="status" aria-label="Loading administration data"><i></i><i></i><i></i></div>';
export function report(root, error, retry) {
  root.innerHTML =
    '<div class="empty" role="alert">' +
    icon("cloud", 28) +
    "<strong>Unable to load this view</strong><p>" +
    esc(error.message) +
    "</p><button>Try again</button></div>";
  $("button", root).onclick = retry;
}
export function table(headings, rows) {
  return (
    '<div class="table-scroll" tabindex="0" aria-label="Scrollable records"><table><thead><tr>' +
    headings.map((h) => '<th scope="col">' + esc(h) + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (row) =>
          "<tr>" +
          row.map((cell) => "<td>" + cell + "</td>").join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
}
