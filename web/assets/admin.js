import {
  icon,
  $,
  $$,
  state,
  esc,
  note,
  api,
  button,
  field,
  area,
  check,
  select,
  submit,
  bindForm,
  rawForm,
  date,
  money,
  pretty,
} from "./ui.js";
const sections = [
  "Overview",
  "User Management",
  "Subscriptions",
  "Pricing & Plans",
  "Tools Management",
  "Workflow Trials",
  "Payments & Refunds",
  "AI Management",
  "AI Usage",
  "Server Monitoring",
  "Guest Usage",
  "Account Recovery & Security",
  "Support & Helpline",
  "Security Logs",
  "SMTP Delivery",
  "Website Settings",
  "Announcements",
  "Maintenance Mode",
  "Admin Settings",
];
const kinds = {
  "AI Usage": "ai",
  "User Management": "users",
  Subscriptions: "subscriptions",
  "Tools Management": "tools",
  "Workflow Trials": "users",
  "Payments & Refunds": "payments",
  "Guest Usage": "guest",
  "Account Recovery & Security": "recovery",
  "Support & Helpline": "tickets",
  "Security Logs": "audit",
  "SMTP Delivery": "smtp",
};
const body = () => $("#admin-body");
const fieldset = (id, contents, label) =>
  `<form id="${id}" class="stack">${contents}${submit(label)}</form>`;
function chart(title, points, amount = false) {
  const max = Math.max(1, ...points.map((p) => p.value));
  return `<div class="panel"><h2>${title}</h2>${points.map((p) => `<div class="row"><span>${esc(p._id)}</span><meter min="0" max="${max}" value="${p.value}"></meter><b>${amount ? money(p.value) : p.value}</b></div>`).join("") || "No activity in the last 30 days."}</div>`;
}
async function overview() {
  const data = await api("/admin/overview");
  body().innerHTML = `<div class="metric-grid">${Object.entries(data.metrics)
    .map(([k, v]) => `<div class="metric">${esc(k)}<b>${esc(v)}</b></div>`)
    .join(
      "",
    )}</div><p class="muted">Worker heartbeat · ${esc(date(data.worker?.seen))}</p>${chart("User growth", data.growth)}${chart("Verified revenue", data.revenue, true)}`;
  const counts=data.metrics;
  body().insertAdjacentHTML("beforeend",chart("Subscription distribution",["Free users","Monthly subscribers","Yearly subscribers"].map(k=>({_id:k,value:counts[k]})))+
    '<section class="panel"><h2>Recent users</h2>'+data.recent_users.map(u=>'<p>'+esc(u.name)+' ? '+esc(date(u.created))+'</p>').join("")+'</section>'+
    '<section class="panel"><h2>Recent payments</h2>'+data.recent_orders.map(o=>'<p>'+esc(o.status)+' ? '+money(o.payable)+' ? '+esc(date(o.created))+'</p>').join("")+'</section>');

}
async function settings(section) {
  const { settings: cfg, qr_configured: qr, nvidia_key_configured: hasKey, revision } = await api("/admin/settings");
  let parts = "";
  if (section === "Pricing & Plans") {
    for (const period of ["monthly", "yearly"]) {
      const v = cfg[period],
        d = v.discount;
      parts += `<section class="panel"><h2>Premium ${period}</h2><div class="fields">${field(period + "-price", "Base price (INR)", "number", v.paise / 100, "required min=0.01 step=0.01")}${field(period + "-description", "Plan description", "text", v.description, "required")}</div>${check(period + "-enabled", "Enable this plan")}${check(period + "-discount", "Discount Mode")}<div class="fields">${select(period + "-kind", "Discount unit", ["percent", "paise"], d.kind)}${field(period + "-value", "Discount value", "number", d.value, "min=0 step=1")}</div><div class="fields">${field(period + "-start", "Starts (UTC, optional)", "datetime-local", d.start?.slice(0, 16) || "")}${field(period + "-end", "Ends (UTC, optional)", "datetime-local", d.end?.slice(0, 16) || "")}</div></section>`;
    }
    parts +=
      field("upi_id", "UPI ID", "text", cfg.upi_id) +
      field("recipient", "Recipient name", "text", cfg.recipient) +
      check(
        "checkout_confirmed",
        "I confirm the actual QR, recipient and current prices for new orders.",
      ) +
      `<p>Current payment QR: ${qr ? "configured" : "awaiting upload"}</p>${qr?'<img src="/api/admin/payment-qr" width="170" height="170" alt="Configured UPI QR code">':""}`;
  } else if (section === "AI Management") {
    parts =
      check("ai_enabled", "Enable NVIDIA inference after owner authorization") +
      field("ai_model", "NVIDIA model ID", "text", cfg.ai_model) +
      field("ai_tokens", "Response token limit", "number", cfg.ai_tokens) +
      field(
        "ai_global_daily",
        "Global daily requests",
        "number",
        cfg.ai_global_daily,
      ) +
      field(
        "ai_global_monthly",
        "Monthly NVIDIA requests",
        "number",
        cfg.ai_global_monthly,
      ) +
      field(
        "ai_input_paise_per_million",
        "Optional input cost (paise per million tokens)",
        "number",
        cfg.ai_input_paise_per_million,
      ) +
      field(
        "ai_output_paise_per_million",
        "Optional output cost (paise per million tokens)",
        "number",
        cfg.ai_output_paise_per_million,
      ) +
      field(
        "support_daily",
        "Daily support chats per user",
        "number",
        cfg.support_daily,
      ) +
      area("faq", "Helpline knowledge base (English and Hindi)", cfg.faq);
  } else if (section === "Maintenance Mode")
    parts =
      check("maintenance", "Enable public maintenance mode") +
      field(
        "maintenance_message",
        "Public message",
        "text",
        cfg.maintenance_message,
      );
  else if (section === "Announcements")
    parts = area("announcement", "Homepage announcement", cfg.announcement);
  else if (section === "Admin Settings") {
    parts =
      field(
        "audit_days",
        "Security audit retention (days)",
        "number",
        cfg.audit_days,
      ) +
      field(
        "guest_log_days",
        "Guest monitoring retention (days)",
        "number",
        cfg.guest_log_days,
      ) +
      field(
        "reset_timezone",
        "Usage reset timezone",
        "text",
        cfg.reset_timezone,
      );
  } else {
    parts = field(
      "trials",
      "Default successful workflow trials",
      "number",
      cfg.trials,
      "min=0 max=50",
    );
    for (const tier of ["guest", "free", "premium"]) {
      parts += field(tier + "-weight", tier + " queue weight", "number", cfg.queue_weights[tier], "required min=1 max=8");
      parts += `<details class="node"><summary>${tier} limits</summary><div class="fields">${Object.entries(
        cfg[tier],
      )
        .map(([k, v]) =>
          field(
            tier + "-" + k,
            k.replaceAll("_", " "),
            "number",
            v,
            "min=0 required",
          ),
        )
        .join("")}</div></details>`;
    }
    parts += area(
      "policies",
      "Policy page content by slug (JSON)",
      JSON.stringify(cfg.policies, null, 2),
    );
  }
  body().innerHTML =
    fieldset("settings", parts, "Save settings") +
    (section === "Pricing & Plans"
      ? fieldset(
          "qr",
          field(
            "image",
            "Upload or replace the payment QR",
            "file",
            "",
            "required accept=image/png,image/jpeg,image/webp",
          ),
          "Save QR image",
        )
      : "");
  if (section === "Pricing & Plans") {
    for (const p of ["monthly", "yearly"]) {
      $('[name="' + p + '-enabled"]').checked = cfg[p].enabled;
      $('[name="' + p + '-discount"]').checked = cfg[p].discount.enabled;
    }
    $("[name=checkout_confirmed]").checked = cfg.checkout_confirmed;
  }
  if (section === "AI Management") {
    body().insertAdjacentHTML("beforeend", fieldset("provider-key",
      field("key", hasKey ? "Replace configured NVIDIA key" : "NVIDIA API key", "password", "", "required minlength=8 maxlength=4096 autocomplete=off"),
      "Save provider credential"));
    bindForm("#provider-key", async (data, form) => {
      await api("/admin/nvidia-credential", "PUT", {key: data.key});
      form.reset();
      note("NVIDIA key saved.");
      await settings(section);
    });
  }
  for (const name of ["maintenance", "ai_enabled"])
    if ($('[name="' + name + '"]'))
      $('[name="' + name + '"]').checked = cfg[name];
  bindForm("#settings", async (d, f) => {
    const next = structuredClone(cfg);
    if (section === "Pricing & Plans") {
      for (const p of ["monthly", "yearly"]) {
        next[p] = {
          paise: Math.round(Number(d[p + "-price"]) * 100),
          description: d[p + "-description"],
          enabled: !!d[p + "-enabled"],
          discount: {
            enabled: !!d[p + "-discount"],
            kind: d[p + "-kind"],
            value: +d[p + "-value"],
            start: d[p + "-start"] ? d[p + "-start"] + "Z" : null,
            end: d[p + "-end"] ? d[p + "-end"] + "Z" : null,
          },
        };
      }
      next.checkout_confirmed = !!d.checkout_confirmed;
    }
    for (const k of Object.keys(cfg)) {
      if (typeof cfg[k] === "number" && k in d) next[k] = +d[k];
      if (typeof cfg[k] === "string" && k in d) next[k] = d[k];
      if (typeof cfg[k] === "boolean" && f.elements[k]) next[k] = !!d[k];
    }
    for (const t of ["guest", "free", "premium"]) {
      if (t + "-weight" in d) next.queue_weights[t] = Number(d[t + "-weight"]);
    }
    for (const t of ["guest", "free", "premium"])
      for (const k in next[t])
        if (t + "-" + k in d) next[t][k] = +d[t + "-" + k];
    for (const k of [
      "ai_input_paise_per_million",
      "ai_output_paise_per_million",
    ])
      if (k in d) next[k] = d[k] === "" ? null : Number(d[k]);
    if ("policies" in d) next.policies = JSON.parse(d.policies);
    await api("/admin/settings", "PUT", next, {"If-Match": String(revision)});
    note("Saved. New requests use the updated settings.");
    await settings(section);
  });
  bindForm("#qr", async (d, f) => {
    await api("/admin/payment-qr", "POST", new FormData(f));
    note("Payment QR saved.");
    await settings(section);
  });
}
async function records(section, q = "") {
  const kind = kinds[section],
    items = await api("/admin/records/" + kind + "?q=" + encodeURIComponent(q));
  body().innerHTML = `<form class="actions" id="filter"><input class="control" aria-label="Search records" name="q" value="${esc(q)}" placeholder="Search by ID, email, status or reference"><button class="btn small">Search</button></form>${kind === "payments" ? button("Export transactions", "/api/admin/payments.csv", "small") : ""}${section === "Workflow Trials" ? button("Configure default trials", "/admin?section=Website%20Settings", "small") : ""}<div id="records"></div>`;
  $("#filter").onsubmit = (e) => {
    e.preventDefault();
    records(section, String(new FormData(e.target).get("q") ?? "")).catch((e) =>
      note(e.message),
    );
  };
  $("#records").innerHTML =
    items
      .map((o, i) => {
        let actions = "";
        if (kind === "tools")
          actions = fieldset(
            "f" + i,
            select(
              "enabled",
              "Availability",
              ["Enabled", "Disabled"],
              o.enabled ? "Enabled" : "Disabled",
            ) +
              field("timeout", "Timeout (seconds)", "number", o.timeout) +
              field("mb", "Optional per-file limit (MB)", "number", o.mb) +
              field("pages", "Optional page limit", "number", o.pages) +
              field("ai", "Optional daily AI limit", "number", o.ai) +
              field(
                "tokens",
                "Optional response token cap",
                "number",
                o.tokens,
              ),
            "Save tool",
          );
        if (kind === "users")
          actions = fieldset(
            "f" + i,
            select(
              "action",
              "Action",
              section === "Workflow Trials"
                ? ["reset_trials"]
                : [
                    "block",
                    "unblock",
                    "grant",
                    "extend",
                    "revoke",
                    "reset_trials",
                  ],
            ) +
              select("plan", "Plan", ["monthly", "yearly"]) +
              field(
                "days",
                "Grant or extension (days)",
                "number",
                30,
                "min=1 max=730",
              ) +
              field("reason", "Reason", "text", "", "required minlength=3"),
            "Apply change",
          );
        if (
          kind === "payments" &&
          ["Pending Verification", "Under Review", "Approved"].includes(
            o.status,
          )
        )
          actions =
            button(
              "View private screenshot",
              "/api/admin/orders/" + o._id + "/proof",
              "small",
            ) +
            fieldset(
              "f" + i,
              select(
                "action",
                "Decision",
                o.status === "Approved"
                  ? ["refund"]
                  : ["review", "approve", "reject"],
              ) +
                field("bank_utr", "Received bank UTR") +
                field("bank_recipient", "Received payment UPI ID") +
                field(
                  "amount",
                  "Received amount (INR)",
                  "number",
                  "",
                  "min=0 step=0.01",
                ) +
                check(
                  "bank_verified",
                  "I verified the actual bank transaction, including a completed bank refund where applicable.",
                ) +
                area(
                  "reason",
                  "Review note or rejection reason",
                  "",
                  "required minlength=3",
                ),
              "Record decision",
            );
        if (kind === "tickets")
          actions =
            (o.has_attachment
              ? button(
                  "Private attachment",
                  "/api/admin/tickets/" + o._id + "/attachment",
                )
              : "") +
            fieldset(
              "f" + i,
              select(
                "status",
                "Status",
                [
                  "Open",
                  "In Progress",
                  "Waiting for User",
                  "Resolved",
                  "Closed",
                ],
                o.status,
              ) +
                select(
                  "priority",
                  "Priority",
                  ["Low", "Normal", "High"],
                  o.priority,
                ) +
                area("text", "Reply", "", "required"),
              "Update ticket",
            );
        return `<details class="node"><summary>${esc(o.name || o.email || o.category || o.subject || o.action || o._id)} ${o.status ? "· " + esc(o.status) : ""}</summary><pre>${pretty(o)}</pre>${actions}</details>`;
      })
      .join("") || '<p class="muted">No records found.</p>';
  items.forEach((o, i) =>
    bindForm("#f" + i, async (d) => {
      if (kind === "tools")
        await api("/admin/tools/" + o._id, "PUT", {
          enabled: d.enabled === "Enabled",
          timeout: +d.timeout,
          mb: +d.mb || null,
          pages: +d.pages || null,
          ai: +d.ai || null,
          tokens: +d.tokens || null,
        });
      if (kind === "users")
        await api("/admin/users/" + o._id, "POST", { ...d, days: +d.days });
      if (kind === "payments") {
        const { amount, ...rest } = d;
        await api("/admin/orders/" + o._id + "/review", "POST", {
          ...rest,
          bank_verified: !!d.bank_verified,
          bank_amount_paise: Math.round(+amount * 100),
        });
      }
      if (kind === "tickets")
        await api("/admin/tickets/" + o._id + "/reply", "POST", d);
      note("Change saved.");
      await records(section, q);
    }),
  );
}
export async function render() {
  const section =
    new URLSearchParams(location.search).get("section") || "Overview";
  $("#footer").innerHTML = "";
  $("#header").innerHTML =
    '<div class="topbar"><img width="145" src="/assets/brand.png" alt="MRH PDF Hub"><strong>Administration</strong><button id="admin-logout" class="btn small">Logout</button></div>';
  $("#admin-logout").onclick = async () => {
    await api("/auth/logout", "POST");
    location.replace("/admin");
  };
  $("#main").innerHTML =
    `<div class="page admin-grid"><aside>${sections.map((s) => `<button class="nav-link ${s === section ? "active" : ""}" data-section="${esc(s)}">${esc(s)}</button>`).join("")}</aside><div><h1>${esc(section)}</h1><section class="panel" id="admin-body">Loading protected records…</section></div></div>`;
  $$("[data-section]").forEach(
    (b) =>
      (b.onclick = () => {
        history.pushState(
          {},
          "",
          "/admin?section=" + encodeURIComponent(b.dataset.section),
        );
        render();
      }),
  );
  try {
    if (kinds[section]) await records(section);
    else if (["Overview", "Server Monitoring"].includes(section))
      await overview();
    else await settings(section);
  } catch (e) {
    body().textContent = e.message;
  }
}
