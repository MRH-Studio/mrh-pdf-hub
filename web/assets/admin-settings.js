import {
  $,
  $$,
  api,
  esc,
  icon,
  field,
  select,
  check,
  area,
  bindForm,
  note,
  money,
} from "./ui.js";
import {
  panel,
  form,
  badge,
  table,
  metrics,
  confirmAction,
  titleCase,
  sectionUrl,
} from "./admin-common.js";

import { wallMinute, scheduleInstant } from "./time.js";

const periodNames = ["monthly", "yearly"],
  tiers = ["guest", "free", "premium"];
const policyNames = [
  "privacy",
  "terms",
  "refund-policy",
  "cookies",
  "cancellation",
  "retention",
  "contact",
];
const numeric = (name, label, v, min, max) =>
  field(
    name,
    label,
    "number",
    v,
    'required step=1 min="' + min + '" max="' + max + '"',
  );
const cols = (...panels) =>
  '<div class="cols two">' + panels.join("") + "</div>";
const statusLine = (label, value) =>
  '<div class="kv"><span>' +
  esc(label) +
  "</span><b>" +
  esc(value) +
  "</b></div>";
function plans(cfg) {
  return cols(
    ...periodNames.map((p) => {
      const v = cfg[p],
        d = v.discount;
      return panel(
        titleCase(p) + " premium",
        "layers",
        '<div class="stack">' +
          check(p + "-enabled", "Enable plan") +
          field(
            p + "-price",
            "Base price (INR)",
            "number",
            v.paise / 100,
            "required min=0.01 max=100000 step=0.01",
          ) +
          field(
            p + "-description",
            "Plan description",
            "text",
            v.description,
            "maxlength=240",
          ) +
          '<div class="rule"></div>' +
          check(p + "-discount", "Apply discount") +
          '<div class="fields">' +
          select(p + "-kind", "Discount unit", ["percent", "paise"], d.kind) +
          numeric(p + "-value", "Discount value", d.value, 0, 10000000) +
          "</div>" +
          field(
            p + "-start",
            "Starts (" + cfg.application_timezone + ")",
            "datetime-local",
            wallMinute(d.start, cfg.application_timezone),
          ) +
          field(
            p + "-end",
            "Ends (" + cfg.application_timezone + ")",
            "datetime-local",
            wallMinute(d.end, cfg.application_timezone),
          ) +
          '<div class="preview-line"><small>Current price preview</small><strong id="' +
          p +
          '-preview"></strong></div></div>',
      );
    }),
  );
}
const limitNames = {
  daily: "Daily operations",
  mb: "Per-file limit (MB)",
  pages: "Pages per file",
  concurrent: "Concurrent jobs",
  minutes: "File retention (minutes)",
  files: "Files per operation",
  aggregate_mb: "Aggregate size (MB)",
  storage_mb: "Storage quota (MB)",
  ai: "Daily AI requests",
  batch: "Batch size",
};
function limits(cfg) {
  return (
    panel(
      "Usage limits",
      "layers",
      table(
        ["Limit", ...tiers.map(titleCase)],
        Object.keys(cfg.guest).map((k) => [
          esc(limitNames[k] || titleCase(k)),
          ...tiers.map(
            (t) =>
              '<input class="limit" aria-label="' +
              esc(t + " " + (limitNames[k] || k)) +
              '" name="' +
              t +
              "-" +
              esc(k) +
              '" type="number" min="0" required value="' +
              Number(cfg[t][k]) +
              '">',
          ),
        ]),
      ),
    ) +
    cols(
      panel(
        "Queue & workflow",
        "workflow",
        '<div class="stack">' +
          numeric(
            "trials",
            "Default successful workflow trials",
            cfg.trials,
            0,
            50,
          ) +
          tiers
            .map((t) =>
              numeric(
                t + "-weight",
                titleCase(t) + " queue weight",
                cfg.queue_weights[t],
                1,
                8,
              ),
            )
            .join("") +
          "</div>",
      ),
      panel(
        "Policy pages",
        "file",
        '<div id="policies"></div><button type="button" id="add-policy">' +
          icon("pencil", 15) +
          " Add policy</button>",
      ),
    )
  );
}
function ai(cfg, hasKey) {
  return (
    cols(
      panel(
        "Provider configuration",
        "spark",
        '<div class="stack">' +
          statusLine("Provider", "NVIDIA") +
          check("ai_enabled", "Enable NVIDIA inference") +
          field("ai_model", "Model ID", "text", cfg.ai_model, "maxlength=160") +
          numeric(
            "ai_tokens",
            "Response token limit",
            cfg.ai_tokens,
            128,
            8192,
          ) +
          "</div>",
      ),
      panel(
        "Usage limits",
        "layers",
        '<div class="stack">' +
          numeric(
            "ai_global_daily",
            "Global daily requests",
            cfg.ai_global_daily,
            1,
            10000,
          ) +
          numeric(
            "ai_global_monthly",
            "Global monthly requests",
            cfg.ai_global_monthly,
            1,
            500000,
          ) +
          numeric(
            "support_daily",
            "Daily support chats per user",
            cfg.support_daily,
            0,
            100,
          ) +
          "</div>",
      ),
      panel(
        "Cost estimation",
        "database",
        '<div class="stack">' +
          ["input", "output"]
            .map((side) =>
              field(
                "ai_" + side + "_paise_per_million",
                titleCase(side) + " cost (paise per million tokens)",
                "number",
                cfg["ai_" + side + "_paise_per_million"] ?? "",
                "min=0 max=10000000 step=1",
              ),
            )
            .join("") +
          "</div>",
      ),
      panel(
        "Support knowledge base",
        "chat",
        area(
          "faq",
          "English and Hindi knowledge",
          cfg.faq,
          "maxlength=12000 rows=6",
        ),
      ),
    ) +
    '<p class="muted">Provider credential ' +
    (hasKey ? "configured" : "awaiting configuration") +
    "</p>"
  );
}
function preview(cfg, maintenance) {
  const name = maintenance ? "maintenance_message" : "announcement";
  return cols(
    panel(
      maintenance ? "Maintenance settings" : "Announcement editor",
      maintenance ? "repair" : "pencil",
      '<div class="stack">' +
        check(
          maintenance ? "maintenance" : "announcement_active",
          maintenance
            ? "Enable public maintenance mode"
            : "Display announcement on the homepage",
        ) +
        area(
          name,
          maintenance ? "Public maintenance message" : "Homepage announcement",
          cfg[name],
          "maxlength=300 rows=5",
        ) +
        '<small id="char-count"></small></div>',
    ),
    panel(
      maintenance ? "Maintenance page preview" : "Homepage preview",
      "devices",
      '<div class="page-preview"><div class="preview-bar"><i></i><i></i><i></i><span>MRH PDF Hub</span></div><div class="preview-content">' +
        icon(maintenance ? "repair" : "form", 28) +
        "<b>" +
        (maintenance ? "Scheduled maintenance" : "MRH PDF Hub") +
        '</b><p id="preview-text"></p><span id="preview-state"></span></div></div>',
    ),
  );
}
function qrForm(cfg, qr, revision) {
  return cols(
    panel(
      "Payment details",
      "database",
      form(
        "payment-settings",
        field("upi_id", "UPI ID", "text", cfg.upi_id, "maxlength=150") +
          field(
            "recipient",
            "Payment recipient name",
            "text",
            cfg.recipient,
            "maxlength=150",
          ) +
          check(
            "checkout_confirmed",
            "I verified the current QR, recipient and prices for new orders.",
          ),
        "Save payment settings",
      ),
    ),
    panel(
      "Payment QR image",
      "scan",
      '<div id="saved-qr">' +
        (qr
          ? '<img class="qr" src="/api/admin/payment-qr?v=' +
            Number(revision) +
            '" alt="Configured payment QR">'
          : '<div class="qr-empty">' +
            icon("scan", 36) +
            "<strong>No payment QR uploaded</strong></div>") +
        "</div>" +
        form(
          "qr",
          '<div class="upload-box">' +
            field(
              "image",
              qr ? "Replace payment QR" : "Choose payment QR",
              "file",
              "",
              "required accept=image/png,image/jpeg,image/webp",
            ) +
            '<small>PNG, JPEG or WebP · up to 5 MB</small></div><div id="selected-qr"></div>',
          "Save QR image",
        ),
    ),
  );
}
export async function show(root, section, _key) {
  let {
    settings: cfg,
    revision,
    qr_configured: qr,
    nvidia_key_configured: hasKey,
  } = await api("/admin/settings");
  if (!root.isConnected) return;
  const pricing = section === "Pricing & Plans",
    maintenance = section === "Maintenance Mode",
    announcement = section === "Announcements";
  const tabs = pricing
    ? '<div class="tabs"><button type="button" data-pane="plans" aria-pressed="true">' +
      icon("layers", 16) +
      ' Plan configuration</button><button type="button" data-pane="payment" aria-pressed="false">' +
      icon("scan", 16) +
      " UPI payment & QR</button></div>"
    : "";
  let contents = "";
  if (pricing)
    contents =
      metrics([
        ["Premium plans", periodNames.length, "layers"],
        [
          "Enabled plans",
          periodNames.filter((p) => cfg[p].enabled).length,
          "check",
        ],
        ["Payment QR", qr ? "Configured" : "Awaiting upload", "scan"],
      ]) + plans(cfg);
  else if (maintenance || announcement) contents = preview(cfg, maintenance);
  else if (section === "AI Management") contents = ai(cfg, hasKey);
  else if (section === "Admin Settings")
    contents = cols(
      panel(
        "Retention and timezone",
        "lock",
        '<div class="stack">' +
          numeric(
            "audit_days",
            "Security audit retention (days)",
            cfg.audit_days,
            7,
            730,
          ) +
          numeric(
            "guest_log_days",
            "Guest monitoring retention (days)",
            cfg.guest_log_days,
            1,
            90,
          ) +
          field("application_timezone", "Application timezone (IANA)", "text", cfg.application_timezone, "required") +
          field(
            "reset_timezone",
            "Usage reset timezone",
            "text",
            cfg.reset_timezone,
            "required",
          ) +
          "</div>",
      ),
      panel(
        "Active configuration",
        "list",
        statusLine("Audit retention", cfg.audit_days + " days") +
          statusLine("Guest monitoring", cfg.guest_log_days + " days") +
          statusLine("Application timezone", cfg.application_timezone) +
          statusLine("Reset timezone", cfg.reset_timezone) +
          '<a href="' +
          sectionUrl("Security Logs") +
          '">View security logs</a>',
      ),
    );
  else contents = limits(cfg);
  root.innerHTML =
    tabs +
    '<div id="plans">' +
    form("settings", contents, pricing ? "Save plans" : "Save settings") +
    "</div>" +
    (pricing
      ? '<div id="payment" hidden>' + qrForm(cfg, qr, revision) + "</div>"
      : "") +
    (section === "AI Management"
      ? panel(
          "Provider credential",
          "lock",
          badge(hasKey ? "Configured" : "Unconfigured") +
            form(
              "provider-key",
              field(
                "key",
                hasKey ? "Replace NVIDIA API key" : "NVIDIA API key",
                "password",
                "",
                "required minlength=8 maxlength=4096 autocomplete=new-password",
              ),
              "Save provider credential",
            ),
        )
      : "");
  for (const name of [
    "maintenance",
    "announcement_active",
    "ai_enabled",
    "checkout_confirmed",
  ]) {
    const el = $('[name="' + name + '"]', root);
    if (el) el.checked = cfg[name];
  }
  if (pricing) {
    for (const btn of $$("[data-pane]", root))
      btn.onclick = () => {
        for (const tab of $$("[data-pane]", root)) {
          const active = tab === btn;
          tab.setAttribute("aria-pressed", String(active));
          $("#" + tab.dataset.pane, root).hidden = !active;
        }
      };
    for (const p of periodNames) {
      const f = $("#settings", root).elements;
      f[p + "-enabled"].checked = cfg[p].enabled;
      f[p + "-discount"].checked = cfg[p].discount.enabled;
      let timer;
      const update = () => {
        clearTimeout(timer);
        if (!f[p + "-price"].isConnected) return;
        const base = Math.round(Number(f[p + "-price"].value) * 100),
          discount = Number(f[p + "-value"].value);
        let current;
        try {
          const start = scheduleInstant(f[p + "-start"].value, cfg.application_timezone, cfg[p].discount.start);
          const end = scheduleInstant(f[p + "-end"].value, cfg.application_timezone, cfg[p].discount.end);
          if (start && end && Date.parse(start) >= Date.parse(end)) throw Error("End must follow start.");
          const now = Date.now();
          current = f[p + "-discount"].checked && (!start || Date.parse(start) <= now) && (!end || now < Date.parse(end));
          const boundary = [start, end].map(t => Date.parse(t)).find(t => t > now);
          if (boundary && f[p + "-discount"].checked)
            timer = setTimeout(update, Math.min(boundary - now, 2147483647));
        } catch (error) {
          $("#" + p + "-preview", root).textContent = error.message;
          return;
        }
        $("#" + p + "-preview", root).textContent = money(
          base -
            (current
              ? f[p + "-kind"].value === "percent"
                ? Math.floor((base * discount) / 100)
                : discount
              : 0),
        );
      };
      $("#settings", root).addEventListener("input", update);
      update();
    }
    const f = $("#qr", root),
      input = f.elements.image;
    const saveButton = $("button[type=submit]", f);
    saveButton.disabled = true;
    input.onchange = async () => {
      const file = input.files[0],
        box = $("#selected-qr", root);
      box.replaceChildren();
      saveButton.disabled = true;
      input.setCustomValidity("");
      if (!file) return;
      if (
        !["image/png", "image/webp", "image/jpeg"].includes(file.type) ||
        file.size > 5000000 ||
        !file.size
      ) {
        input.setCustomValidity("Choose a PNG, JPEG or WebP image up to 5 MB.");
        input.reportValidity();
        return;
      }
      const img = new Image();
      img.className = "qr";
      img.alt = "Selected QR image preview";
      const url = URL.createObjectURL(file);
      img.src = url;
      try {
        await img.decode();
        if (file !== input.files[0]) return;
        box.textContent = "Selected image";
        box.append(img);
        saveButton.disabled = false;
      } catch {
        if (file === input.files[0]) {
          input.setCustomValidity("This image could not be read.");
          input.reportValidity();
        }
      } finally {
        URL.revokeObjectURL(url);
      }
    };
    bindForm("#qr", async (d, f) => {
      if (
        !(await confirmAction(
          qr ? "Replace payment QR?" : "Save payment QR?",
          "Review and confirm the payment settings after uploading to enable checkout.",
          "Save QR image",
        ))
      )
        return;
      const response = await api("/admin/payment-qr", "POST", new FormData(f), {
        "If-Match": String(revision),
      });
      qr = true;
      revision = response.revision;
      cfg.checkout_confirmed = false;
      $("#payment-settings", root).elements.checkout_confirmed.checked = false;
      $("#saved-qr", root).innerHTML =
        '<img class="qr" src="/api/admin/payment-qr?v=' +
        Number(revision) +
        '" alt="Configured payment QR">';
      $("#selected-qr", root).replaceChildren();
      f.reset();
      note(response.message);
      const status = $(".metric:last-child strong", root);
      if (status) status.textContent = "Configured";
    });
  }
  if (maintenance || announcement) {
    const f = $("#settings", root),
      input = f.elements[maintenance ? "maintenance_message" : "announcement"],
      toggle = f.elements[maintenance ? "maintenance" : "announcement_active"];
    const update = () => {
      $("#preview-text", root).textContent =
        input.value || "No message entered";
      $("#char-count", root).textContent = input.value.length + " / 300";
      $("#preview-state", root).innerHTML = badge(
        toggle.checked && (maintenance || input.value) ? "Enabled" : "Disabled",
      );
    };
    f.addEventListener("input", update);
    update();
  }
  if (section === "Website Settings") {
    const add = (slug = "", text = "") => {
      const row = document.createElement("details");
      row.className = "policy";
      row.open = !slug;
      row.innerHTML =
        "<summary>" +
        esc(slug || "New policy") +
        '</summary><div class="stack">' +
        field("slug", "Page slug", "text", slug, "required") +
        area("content", "Policy content", text, "rows=4") +
        '<button type="button">Remove policy</button></div>';
      $("button", row).onclick = async () => {
        if (
          await confirmAction(
            "Remove policy override?",
            "Saving settings will remove this policy text.",
            "Remove",
          )
        )
          row.remove();
      };
      $("#policies", root).append(row);
    };
    for (const slug of new Set([...policyNames, ...Object.keys(cfg.policies)]))
      add(slug, cfg.policies[slug] || "");
    $("#add-policy", root).onclick = () => add();
  }
  async function saveSettings(next) {
    await api("/admin/settings", "PUT", next, { "If-Match": String(revision) });
    revision++;
    cfg = next;
    document.body.dataset.timezone = next.application_timezone;
    note("Saved. New requests use the updated settings.");
  }
  bindForm("#payment-settings", async (d) => {
    if (
      !(await confirmAction(
        "Save payment destination?",
        "New orders will use the saved UPI details and checkout confirmation.",
        "Save payment settings",
      ))
    )
      return;
    await saveSettings({
      ...cfg,
      upi_id: d.upi_id.trim(),
      recipient: d.recipient.trim(),
      checkout_confirmed: !!d.checkout_confirmed,
    });
  });
  bindForm("#provider-key", async (d, f) => {
    if (
      !(await confirmAction(
        "Save provider credential?",
        "Inference will use the new NVIDIA credential.",
        "Save credential",
      ))
    )
      return;
    await api("/admin/nvidia-credential", "PUT", { key: d.key });
    f.reset();
    note("Provider credential saved.");
    await show(root, section, _key);
  });
  bindForm("#settings", async (d, f) => {
    const next = structuredClone(cfg);
    for (const k of Object.keys(cfg)) {
      if (typeof cfg[k] === "boolean" && f.elements[k]) next[k] = !!d[k];
      else if (k in d && typeof cfg[k] === "string") next[k] = d[k];
      else if (k in d && (typeof cfg[k] === "number" || cfg[k] === null))
        next[k] = d[k] === "" ? null : Number(d[k]);
    }
    if (pricing) {
      for (const p of periodNames)
        next[p] = {
          enabled: !!d[p + "-enabled"],
          paise: Math.round(Number(d[p + "-price"]) * 100),
          description: d[p + "-description"],
          discount: {
            enabled: !!d[p + "-discount"],
            kind: d[p + "-kind"],
            value: Number(d[p + "-value"]),
            start: scheduleInstant(d[p + "-start"], cfg.application_timezone, cfg[p].discount.start),
            end: scheduleInstant(d[p + "-end"], cfg.application_timezone, cfg[p].discount.end),
          },
        };
      if (
        !(await confirmAction(
          "Save plan pricing?",
          "New orders will use the updated plan prices and discounts.",
          "Save plans",
        ))
      )
        return;
    }
    if (section === "Website Settings") {
      for (const t of tiers) {
        next.queue_weights[t] = Number(d[t + "-weight"]);
        for (const k in cfg[t]) next[t][k] = Number(d[t + "-" + k]);
      }
      const policies = new Map();
      for (const row of $$(".policy", root)) {
        const slug = $("[name=slug]", row).value.trim(),
          content = $("[name=content]", row).value;
        if (!slug || policies.has(slug))
          throw Error("Each policy needs a unique page slug.");
        policies.set(slug, content);
      }
      next.policies = Object.fromEntries(
        [...policies].filter(([slug, text]) => text || slug in cfg.policies),
      );
    }
    if (
      maintenance &&
      next.maintenance !== cfg.maintenance &&
      !(await confirmAction(
        next.maintenance
          ? "Enable maintenance mode?"
          : "Restore public access?",
        next.maintenance
          ? "Public users will see the maintenance message."
          : "Public users will regain access.",
        "Confirm change",
      ))
    )
      return;
    await saveSettings(next);
    if (pricing) {
      const count = $(".metric:nth-child(2) strong", root);
      count.textContent = String(periodNames.filter((p) => next[p].enabled).length);
    } else await show(root, section, _key);
  });
}
