import {
  $,
  $$,
  api,
  esc,
  icon,
  date,
  money,
  field,
  select,
  area,
  check,
  bindForm,
  note,
} from "./ui.js";
import {
  metrics,
  table,
  empty,
  badge,
  panel,
  form,
  confirmAction,
  titleCase,
  sectionUrl,
  loading,
  report,
} from "./admin-common.js";

const views = {
  "User Management": [
    "users",
    "Accounts",
    ["name", "email", "verified", "account", "plan", "created"],
    ["Active", "Blocked"],
  ],
  "Workflow Trials": [
    "users",
    "Workflow trial usage",
    ["name", "email", "used", "held", "allowance", "remaining", "account"],
    ["Active", "Blocked"],
  ],
  Subscriptions: [
    "subscriptions",
    "Subscription periods",
    ["owner", "plan", "start", "end", "period"],
    ["Active", "Scheduled", "Expired"],
  ],
  "Account Recovery & Security": [
    "recovery",
    "Recovery and security events",
    ["action", "actor", "at"],
    [
      "Recovery requested",
      "Recovery completed",
      "Authenticated password change",
    ],
  ],
  "Payments & Refunds": [
    "payments",
    "Transactions",
    ["_id", "owner", "plan", "payable", "utr", "status", "created"],
    [
      "Awaiting Payment",
      "Pending Verification",
      "Under Review",
      "Approved",
      "Rejected",
      "Refunded",
      "Expired",
    ],
  ],
  "Tools Management": [
    "tools",
    "Tool directory",
    ["name", "enabled", "timeout", "mb", "pages", "ai", "tokens"],
    ["Enabled", "Disabled"],
  ],
  "AI Usage": [
    "ai",
    "Inference history",
    [
      "tool",
      "model",
      "input_tokens",
      "output_tokens",
      "estimated_paise",
      "created",
    ],
    [],
  ],
  "Guest Usage": [
    "guest",
    "Guest processing activity",
    ["tool", "state", "input_bytes", "output_bytes", "created"],
    ["queued", "running", "done", "failed", "uploading"],
  ],
  "SMTP Delivery": [
    "smtp",
    "Delivery records",
    ["to", "subject", "state", "attempts", "created", "next"],
    ["queued", "sending", "sent", "failed"],
  ],
  "Support & Helpline": [
    "tickets",
    "Support tickets",
    ["category", "owner", "priority", "status", "created"],
    ["Open", "In Progress", "Waiting for User", "Resolved", "Closed"],
  ],
  "Security Logs": [
    "audit",
    "Audit events",
    ["action", "actor", "at", "_id"],
    [],
  ],
};
const labels = {
  _id: "Reference",
  name: "Name",
  period: "Period status",
  account: "Account",
  used: "Trials used",
  held: "In flight",
  allowance: "Trial limit",
  remaining: "Remaining",
  at: "Event time",
  to: "Recipient",
  mb: "File limit (MB)",
  ai: "AI daily limit",
  tokens: "Token cap",
  timeout: "Timeout (s)",
  next: "Next attempt",
  payable: "Expected amount",
  utr: "Submitted UTR",
  upi_id: "UPI ID",
  start: "Starts",
  end: "Expires",
  estimated_paise: "Estimated cost",
  bank_utr: "Bank UTR",
  trials_held: "Trials in flight",
};
const label = (k) => labels[k] || titleCase(k);
const dates = new Set([
  "at",
  "created",
  "activated",
  "expires",
  "start",
  "end",
  "approved",
  "next",
  "submitted",
  "sent",
  "period_start",
  "period_end",
  "updated",
]);
function value(k, v) {
  if (v == null || v === "") return '<span class="muted">—</span>';
  if (dates.has(k) && typeof v === "string" && /^\d{4}-/.test(v))
    return esc(date(v));
  if (
    ["base", "discount", "payable", "estimated_paise"].includes(k) &&
    typeof v === "number"
  )
    return esc(money(v));
  if (k.endsWith("_bytes") && typeof v === "number")
    return esc(new Intl.NumberFormat().format(v) + " B");
  if (["status", "state", "account", "period", "plan", "priority"].includes(k))
    return badge(v);
  if (k === "verified") return badge(v ? "Verified" : "Unverified");
  if (k === "enabled") return badge(v ? "Enabled" : "Disabled");
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return esc(v);
}
function facts(obj) {
  if (Array.isArray(obj))
    return obj.length
      ? '<ol class="detail-list">' +
          obj
            .map(
              (v) =>
                "<li>" +
                (v && typeof v === "object" ? facts(v) : esc(v)) +
                "</li>",
            )
            .join("") +
          "</ol>"
      : "<small>None recorded</small>";
  const entries = Object.entries(obj);
  if (!entries.length) return "<small>None recorded</small>";
  return (
    '<dl class="facts">' +
    entries
      .map(
        ([k, v]) =>
          "<div><dt>" +
          esc(label(k)) +
          "</dt><dd>" +
          (v && typeof v === "object" ? facts(v) : value(k, v)) +
          "</dd></div>",
      )
      .join("") +
    "</dl>"
  );
}
function cell(row, k, defaultTrials) {
  const allowance = row.trial_limit ?? defaultTrials,
    used = row.trials_used ?? 0,
    held = row.trials_held ?? 0;
  if (k === "plan" && "email" in row)
    return badge(
      Date.parse(row.expires) > Date.now() ? row.plan || "free" : "free",
    );
  const computed = {
    account: row.blocked ? "Blocked" : "Active",
    allowance,
    used,
    held,
    remaining: Math.max(0, allowance - used - held),
    period:
      Date.parse(row.end) <= Date.now()
        ? "Expired"
        : Date.parse(row.start) > Date.now()
          ? "Scheduled"
          : "Active",
  };
  if (k === "next" && !["queued", "sending"].includes(row.state)) return "—";
  return value(k, k in computed ? computed[k] : row[k]);
}
function actions(kind, section, o) {
  if (kind === "tools")
    return form(
      "record-action",
      select(
        "enabled",
        "Availability",
        ["Enabled", "Disabled"],
        o.enabled ? "Enabled" : "Disabled",
      ) +
        '<div class="fields">' +
        [
          ["timeout", "Timeout (seconds)", 10, 900],
          ["mb", "Per-file limit (MB)", 1, 200],
          ["pages", "Page limit", 1, 2000],
          ["ai", "Daily AI limit", 1, 500],
          ["tokens", "Response token cap", 128, 8192],
        ]
          .map(([k, l, min, max]) =>
            field(
              String(k),
              String(l),
              "number",
              o[k],
              "min=" +
                min +
                " max=" +
                max +
                (k === "timeout" ? " required" : ""),
            ),
          )
          .join("") +
        "</div>",
      "Save tool settings",
    );
  if (kind === "users") {
    const trial = section === "Workflow Trials";
    return form(
      "record-action",
      select(
        "action",
        "Account action",
        trial
          ? ["reset_trials"]
          : [
              o.blocked ? "unblock" : "block",
              "grant",
              "extend",
              "revoke",
              "reset_trials",
            ],
      ) +
        '<div id="grant-fields" class="fields" hidden>' +
        select("plan", "Plan", ["monthly", "yearly"]) +
        field(
          "days",
          "Duration (days)",
          "number",
          30,
          "required min=1 max=730",
        ) +
        "</div>" +
        area(
          "reason",
          "Administrative reason",
          "",
          "required minlength=3 maxlength=500",
        ),
      trial ? "Reset workflow trials" : "Apply account change",
    );
  }
  if (
    kind === "payments" &&
    ["Pending Verification", "Under Review", "Approved"].includes(o.status)
  ) {
    return form(
      "record-action",
      select(
        "action",
        "Decision",
        o.status === "Approved" ? ["refund"] : ["review", "approve", "reject"],
      ) +
        '<div id="bank-fields">' +
        field(
          "bank_utr",
          "Received bank transaction reference",
          "text",
          "",
          "maxlength=50",
        ) +
        field(
          "bank_recipient",
          "Received payment UPI ID",
          "text",
          "",
          "maxlength=150",
        ) +
        field(
          "amount",
          "Received amount (INR)",
          "number",
          "",
          "min=0 step=0.01",
        ) +
        "</div>" +
        check(
          "bank_verified",
          o.status === "Approved"
            ? "I verified that the bank refund was completed."
            : "I verified the received amount, bank reference and recipient against the bank transaction.",
        ) +
        area(
          "reason",
          "Review notes",
          "",
          "required minlength=3 maxlength=1000",
        ),
      "Record decision",
    );
  }
  if (kind === "tickets")
    return form(
      "record-action",
      '<div class="fields">' +
        select(
          "status",
          "Ticket status",
          views["Support & Helpline"][3],
          o.status,
        ) +
        select("priority", "Priority", ["Low", "Normal", "High"], o.priority) +
        "</div>" +
        area("text", "Reply to customer", "", "required maxlength=3000"),
      "Send reply",
    );
  return "";
}
async function save(kind, o, data) {
  const id = encodeURIComponent(o._id);
  if (kind === "tools") {
    const next = {
      enabled: data.enabled === "Enabled",
      timeout: Number(data.timeout),
    };
    for (const k of ["mb", "pages", "ai", "tokens"])
      next[k] = data[k] ? Number(data[k]) : null;
    if (
      o.enabled &&
      !next.enabled &&
      !(await confirmAction(
        "Disable tool?",
        o._id + " will be unavailable for new requests.",
        "Disable tool",
      ))
    )
      return false;
    await api("/admin/tools/" + id, "PUT", next);
  } else if (kind === "users") {
    const action = titleCase(data.action);
    if (
      !(await confirmAction(
        action + "?",
        action + " for " + (o.email || id) + ". Reason: " + data.reason,
        action,
      ))
    )
      return false;
    await api("/admin/users/" + id, "POST", {
      ...data,
      days: Number(data.days || 30),
    });
  } else if (kind === "payments") {
    if (
      !(await confirmAction(
        titleCase(data.action) + " payment?",
        o._id + " · " + money(o.payable) + " · " + data.reason,
        "Confirm " + data.action,
      ))
    )
      return false;
    const { amount, ...review } = data;
    await api("/admin/orders/" + id + "/review", "POST", {
      ...review,
      bank_amount_paise: Math.round(Number(amount || 0) * 100),
      bank_verified: !!data.bank_verified,
    });
  } else if (kind === "tickets")
    await api("/admin/tickets/" + id + "/reply", "POST", data);
  return true;
}
function augment(kind, o) {
  const id = encodeURIComponent(o._id);
  if (kind === "payments" && (o.utr || o.submitted))
    return panel(
      "Private payment screenshot",
      "image",
      '<a href="/api/admin/orders/' +
        id +
        '/proof" target="_blank" rel="noopener"><img class="proof" alt="Submitted payment screenshot" src="/api/admin/orders/' +
        id +
        '/proof"></a>',
    );
  if (kind === "tickets") {
    const message = (by, text, at) =>
      '<article class="message"><strong>' +
      esc(by) +
      "</strong><small>" +
      esc(date(at)) +
      "</small><p>" +
      esc(text) +
      "</p></article>";
    return panel(
      "Conversation",
      "chat",
      message("Customer", o.description, o.created) +
        (o.replies || [])
          .map((r) => message(r.by === "You" ? "Customer" : r.by, r.text, r.at))
          .join("") +
        (o.has_attachment
          ? '<a target="_blank" rel="noopener" href="/api/admin/tickets/' +
            id +
            '/attachment">View private attachment</a>'
          : ""),
    );
  }
  return "";
}
export async function show(root, section, glyph) {
  const [kind, title, columns, choices] = views[section];
  const query = new URLSearchParams({
    page: "1",
    size: "15",
    q: history.state?.query || "",
    status: "",
  });
  const endpoint = "/admin/records/" + kind;
  let serial = 0,
    summary = {},
    quota;
  async function fetchPage(recount = true) {
    const current = ++serial;
    query.set("summary", String(recount));
    root.innerHTML = loading;
    try {
      const response = await api(endpoint + "?" + query);
      if (!root.isConnected || current !== serial) return;
      if (response.summary) summary = response.summary;
      if (response.quota) quota = response.quota;
      const { items, page, total, default_trials } = response,
        size = Number(query.get("size"));
      query.set("page", String(page));
      const cards = Object.entries(summary)
        .filter(([k]) => !k.endsWith(" reported"))
        .map(([k, v]) => [
          k === "Records" ? title : k === "done" ? "Completed" : titleCase(k),
          k + " reported" in summary && !summary[k + " reported"] && total
            ? "Unreported"
            : v,
          glyph,
        ]);
      if (section === "Workflow Trials")
        cards.push(["Default trial limit", default_trials, "workflow"]);
      if (quota)
        for (const period of ["daily", "monthly"])
          cards.push([
            titleCase(period) + " quota usage",
            quota[period].join(" / "),
            "bolt",
          ]);
      const tools =
        kind === "payments"
          ? '<a class="btn" href="/api/admin/payments.csv">Export CSV</a>'
          : section === "Workflow Trials"
            ? '<a class="btn" href="' +
              sectionUrl("Website Settings") +
              '">Configure trials</a>'
            : "";
      const status = choices.length
        ? select(
            "status",
            "Status",
            ["All", ...choices],
            query.get("status") || "All",
          )
        : field(
            "status",
            kind === "ai" ? "Exact model" : "Exact event",
            "text",
            query.get("status"),
          );
      const rows = items.map((o, i) => [
        ...columns.map((k) => cell(o, k, default_trials)),
        '<button class="row-action" data-row="' +
          i +
          '" aria-label="View details for ' +
          esc(o.name || o._id) +
          '">Details ' +
          icon("next", 13) +
          "</button>",
      ]);
      root.innerHTML =
        metrics(cards) +
        '<section class="card record-card"><div class="card-title"><h2>' +
        icon(glyph, 18) +
        esc(title) +
        "</h2>" +
        tools +
        "</div>" +
        '<form class="filter" id="filter">' +
        field(
          "q",
          "Search records",
          "search",
          query.get("q"),
          'placeholder="Reference or keyword" maxlength=100',
        ) +
        status +
        '<button class="primary">Search</button></form>' +
        (rows.length
          ? table([...columns.map(label), "Action"], rows)
          : empty(
              query.get("q") || query.get("status")
                ? "No matching records"
                : "No " + title.toLowerCase() + " yet",
              query.get("q") || query.get("status")
                ? "Change the search or status filter."
                : "Records will appear here as activity is recorded.",
            )) +
        '<div class="pager"><small>' +
        esc(
          total
            ? (page - 1) * size +
                1 +
                "–" +
                Math.min(page * size, total) +
                " of " +
                total
            : "0 records",
        ) +
        '</small><label>Rows <select name="size">' +
        [10, 15, 25, 50]
          .map(
            (n) =>
              "<option " +
              (n === size ? "selected" : "") +
              ">" +
              n +
              "</option>",
          )
          .join("") +
        '</select></label><button id="prev" ' +
        (page <= 1 ? "disabled" : "") +
        '>Previous</button><button id="next" ' +
        (page * size >= total ? "disabled" : "") +
        ">Next</button></div></section>";
      $("#filter", root).onsubmit = (e) => {
        e.preventDefault();
        const f = e.currentTarget.elements;
        query.set("q", f.q.value.trim());
        query.set(
          "status",
          f.status.value === "All" ? "" : f.status.value.trim(),
        );
        query.set("page", "1");
        fetchPage();
      };
      $("[name=size]", root).onchange = (e) => {
        query.set("size", e.target.value);
        query.set("page", "1");
        fetchPage(false);
      };
      for (const [selector, delta] of [
        ["#prev", -1],
        ["#next", 1],
      ])
        $(selector, root).onclick = () => {
          query.set("page", String(page + Number(delta)));
          fetchPage(false);
        };
      for (const b of $$("[data-row]", root))
        b.onclick = () => open(items[Number(b.dataset.row)]);
    } catch (e) {
      if (root.isConnected && current === serial)
        report(root, e, () => fetchPage());
    }
  }
  async function open(item) {
    const dialog = $("#drawer");
    dialog.innerHTML =
      '<div class="dialog-head"><h2 id="drawer-title">' +
      icon(glyph, 20) +
      esc(item.name || titleCase(kind) + " details") +
      '</h2><button aria-label="Close details">×</button></div><div class="detail-body">' +
      loading +
      "</div>";
    $("button", dialog).onclick = () => dialog.close();
    dialog.showModal();
    const detail = $(".detail-body", dialog);
    try {
      const [o] = await api(
        endpoint + "?identifier=" + encodeURIComponent(item._id),
      );
      if (!detail.isConnected || !dialog.open || !root.isConnected) return;
      if (!o) throw Error("This record is no longer available.");
      const data = { ...o };
      if (kind === "tickets") {
        delete data.description;
        delete data.replies;
      }
      const editor = actions(kind, section, o);
      detail.innerHTML =
        augment(kind, o) +
        panel("Record details", "list", facts(data)) +
        (editor
          ? panel(
              kind === "tickets"
                ? "Reply"
                : kind === "payments"
                  ? "Payment review"
                  : "Administration",
              glyph,
              editor,
            )
          : "");
      const selectAction = $("[name=action]", detail);
      if (selectAction) {
        for (const option of selectAction.options) {
          const action = option.value;
          option.textContent = titleCase(action);
          option.value = action;
        }
        const sync = () => {
          const grants = $("#grant-fields", detail);
          if (grants)
            grants.hidden = !["grant", "extend"].includes(selectAction.value);
          if (kind === "payments") {
            const approval = selectAction.value === "approve";
            for (const k of ["amount", "bank_utr", "bank_recipient"])
              $("[name=" + k + "]", detail).required = approval;
            $("[name=bank_verified]", detail).required =
              approval || selectAction.value === "refund";
          }
        };
        sync();
        selectAction.onchange = sync;
      }
      bindForm("#record-action", async (d) => {
        if (await save(kind, o, d)) {
          dialog.close();
          note("Change saved.");
          await fetchPage();
        }
      });
    } catch (e) {
      report(detail, e, () => {
        dialog.close();
        open(item);
      });
    }
  }
  await fetchPage();
}
