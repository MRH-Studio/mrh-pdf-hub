import { api, esc, icon, date, money, applicationZone } from "./ui.js";
import { wallMinute } from "./time.js";
import {
  metrics,
  panel,
  table,
  empty,
  badge,
  sectionUrl,
} from "./admin-common.js";

const link = (name, text) =>
  '<a href="' +
  sectionUrl(name) +
  '">' +
  esc(text) +
  " " +
  icon("next", 13) +
  "</a>";
function trend(points, currency) {
  if (!points.length) return empty("No recorded activity", "Last 30 days");
  const latest = new Date(wallMinute(new Date(), applicationZone()).slice(0, 10) + "T00:00Z"),
    values = new Map(points.map((p) => [p._id, Number(p.value)]));
  const days = Array.from({ length: 30 }, (_, i) => {
    const at = new Date(latest);
    at.setUTCDate(at.getUTCDate() - 29 + i);
    const key = at.toISOString().slice(0, 10);
    return { key, value: values.get(key) || 0 };
  });
  const max = Math.max(1, ...days.map((p) => p.value));
  const x = (i) => 4 + i * 10,
    y = (n) => 88 - (78 * n) / max;
  const label = (p) => p.key + " · " + (currency ? money(p.value) : p.value);
  const marks = currency
    ? '<polyline fill="none" stroke="currentColor" stroke-width="2.5" points="' +
      days.map((p, i) => x(i) + "," + y(p.value)).join(" ") +
      '"/>' +
      days
        .map(
          (p, i) =>
            '<circle cx="' +
            x(i) +
            '" cy="' +
            y(p.value) +
            '" r="2"><title>' +
            label(p) +
            "</title></circle>",
        )
        .join("")
    : days
        .map(
          (p, i) =>
            '<rect x="' +
            x(i) +
            '" y="' +
            y(p.value) +
            '" width="6" height="' +
            (88 - y(p.value)) +
            '"><title>' +
            label(p) +
            "</title></rect>",
        )
        .join("");
  return (
    '<div class="chart-top"><small>Last 30 days · ' + esc(applicationZone()) + '</small><strong>' +
    esc(currency ? money(max) : max) +
    '</strong></div><svg class="chart" viewBox="0 0 300 92" role="img" aria-label="' +
    (currency ? "Verified revenue" : "New users") +
    ' over the last 30 days"><path class="gridline" d="M0 10h300 M0 36h300 M0 62h300 M0 88h300"/>' +
    marks +
    '</svg><div class="chart-axis"><span>' +
    days[0].key.slice(5) +
    "</span><span>" +
    days[29].key.slice(5) +
    '</span></div><details class="chart-values"><summary>Daily values</summary>' +
    table(
      ["Date", currency ? "Revenue" : "New users"],
      days.map((p) => [p.key, currency ? money(p.value) : String(p.value)]),
    ) +
    "</details>"
  );
}
function distribution(m) {
  const free = m["Free users"],
    monthly = m["Monthly subscribers"],
    yearly = m["Yearly subscribers"],
    total = free + monthly + yearly;
  const stop = total ? (100 * free) / total : 0,
    next = total ? (100 * (free + monthly)) / total : 0;
  const fill = total
    ? "conic-gradient(var(--sky) 0 " +
      stop +
      "%, var(--blue) " +
      stop +
      "% " +
      next +
      "%, var(--violet) " +
      next +
      "% 100%)"
    : "var(--border)";
  return (
    '<div class="dist"><div class="ring" style="background:' +
    fill +
    '"><div><strong>' +
    total +
    '</strong><small>Users</small></div></div><ul class="legend">' +
    [
      ["Free", free],
      ["Monthly", monthly],
      ["Yearly", yearly],
    ]
      .map(([name, n]) => "<li><i></i>" + name + "<b>" + n + "</b></li>")
      .join("") +
    "</ul></div>"
  );
}
function meter(label, n) {
  return (
    '<div class="meter"><span>' +
    esc(label) +
    '</span><progress max="100" value="' +
    Number(n) +
    '"></progress><b>' +
    esc(n) +
    "%</b></div>"
  );
}
const line = (key, value) =>
  '<div class="kv"><span>' +
  esc(key) +
  "</span><b>" +
  esc(value) +
  "</b></div>";
function processing(values) {
  return (
    '<div class="process">' +
    values
      .map(
        ([label, value, glyph]) =>
          "<div>" +
          icon(glyph, 20) +
          "<div><small>" +
          esc(label) +
          "</small><strong>" +
          esc(value) +
          "</strong></div></div>",
      )
      .join("") +
    "</div>"
  );
}
export async function show(root, name, _key) {
  if (name === "Server Monitoring") {
    const d = await api("/admin/overview?view=infrastructure");
    const gb = (n) =>
      (n / 1e9).toLocaleString(undefined, { maximumFractionDigits: 1 }) + " GB";
    root.innerHTML =
      metrics([
        ["CPU usage", d.cpu + "%", "devices"],
        ["RAM usage", d.ram + "%", "layers"],
        ["Disk free", gb(d.disk_free), "database"],
        ["Running jobs", d.jobs.running, "workflow"],
      ]) +
      '<div class="cols two">' +
      panel(
        "System resources",
        "devices",
        meter("CPU usage", d.cpu) +
          meter("RAM usage", d.ram) +
          line("Physical memory", gb(d.ram_total)) +
          line("Disk capacity", gb(d.disk_total)) +
          line("Sampled", date(d.sampled)),
      ) +
      panel(
        "Job processing",
        "workflow",
        processing([
          ["Queued", d.jobs.queued, "layers"],
          ["Running", d.jobs.running, "bolt"],
          ["Completed", d.jobs.done, "check"],
          ["Failed", d.jobs.failed, "repair"],
        ]),
      ) +
      "</div>" +
      panel(
        "Worker status",
        "database",
        d.workers.length
          ? table(
              ["Worker", "Host", "Slots", "Last heartbeat", "Heartbeat"],
              d.workers.map((w) => [
                esc(w._id),
                esc(w.host),
                esc(w.slots),
                esc(date(w.seen)),
                badge(
                  Date.parse(d.sampled) - Date.parse(w.seen) <= 90000
                    ? "Online"
                    : "Stale",
                ),
              ]),
            )
          : empty(
              "No worker heartbeat",
              "Workers appear after reporting to the database.",
            ),
      );
    return;
  }
  const d = await api("/admin/overview"),
    m = d.metrics;
  root.innerHTML =
    metrics([
      ["Total users", m["Total users"], "user"],
      ["Free users", m["Free users"], "user"],
      ["Premium users", m["Premium users"], "crown"],
      [
        "Verified revenue",
        money(100 * m["Verified revenue (INR)"]),
        "database",
      ],
    ]) +
    panel(
      "Processing activity",
      "workflow",
      processing([
        ["Completed", m["Completed jobs"], "check"],
        ["Failed", m["Failed jobs"], "repair"],
        ["Enabled tools", m["Enabled tools"], "grid"],
        ["Workflow runs", m["Workflow runs"], "workflow"],
        ["Queued", m["Queued jobs"], "layers"],
      ]),
    ) +
    '<div class="cols three">' +
    panel("User growth", "user", trend(d.growth, false)) +
    panel("Verified revenue", "database", trend(d.revenue, true)) +
    panel("Subscription distribution", "layers", distribution(m)) +
    panel(
      "Payment summary",
      "database",
      line("Pending verification", m["Pending payments"]) +
        line("Approved", m["Approved payments"]) +
        link("Payments & Refunds", "Review payments"),
    ) +
    panel(
      "Infrastructure",
      "devices",
      meter("CPU", m["CPU (%)"]) +
        meter("RAM", m["RAM (%)"]) +
        line("Free disk", m["Disk free (GB)"] + " GB"),
    ) +
    panel(
      "Worker heartbeat",
      "bolt",
      '<div class="heartbeat">' +
        icon("devices", 22) +
        "<b>" +
        esc(d.worker?.seen ? date(d.worker.seen) : "Awaiting heartbeat") +
        "</b></div>" +
        link("Server Monitoring", "Server monitoring"),
    ) +
    "</div>" +
    '<div class="cols two">' +
    panel(
      "Recent users",
      "user",
      d.recent_users.length
        ? table(
            ["Name", "Joined"],
            d.recent_users.map((u) => [esc(u.name), esc(date(u.created))]),
          )
        : empty("No users yet", "New accounts will appear here."),
    ) +
    panel(
      "Recent payments",
      "database",
      d.recent_orders.length
        ? table(
            ["Status", "Amount", "Created"],
            d.recent_orders.map((o) => [
              badge(o.status),
              esc(money(o.payable)),
              esc(date(o.created)),
            ]),
          )
        : empty("No payments yet", "Submitted orders will appear here."),
    ) +
    "</div>";
}
