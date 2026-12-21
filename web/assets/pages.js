import {
  icon,
  $,
  $$,
  state,
  tool,
  esc,
  note,
  api,
  button,
  field,
  area,
  select,
  check,
  submit,
  bindForm,
  rawForm,
  requireLogin,
  comeback,
  page,
  navigate,
  date,
  money,
} from "./ui.js";
import {
  uploadPanel,
  bindUpload,
  chainOps,
  options,
  collect,
} from "./workspace.js";
const panel = (body) => `<div class="panel">${body}</div>`;
const form = (id, body, label) =>
  `<form id="${id}" class="stack">${body}${submit(label)}</form>`;
const p = (text) => `<p class="muted">${esc(text)}</p>`;
const empty = (text) => `<p class="muted">${esc(text)}</p>`;
const link = (s, url) => `<a class="link" href="${url}">${esc(s)}</a>`;
const safeNext = () => encodeURIComponent(comeback());
const passwordAttrs = "required minlength=12 autocomplete=new-password";
function validateNewPassword(data) {
  const length = Array.from(data.password).length;
  if (length < 12 || length > 256) throw Error("Use 12 to 256 characters for your password.");
  if (data.password !== data.confirm) throw Error("Passwords must match.");
}
async function authentication(path) {
  const sign = path === "/signup",
    signin = path === "/login",
    forgot = path === "/forgot",
    reset = path === "/reset",
    verify = path === "/verify";
  const title = sign
    ? "Create your free account"
    : signin
      ? "Log in"
      : forgot
        ? "Recover your account"
        : reset
          ? "Reset your password"
          : "Verify your email";
  const token = new URLSearchParams(location.hash.slice(1)).get("token") || "";
  const body =
    (sign
      ? field(
          "name",
          "Full name",
          "text",
          "",
          "required maxlength=100 autocomplete=name",
        )
      : "") +
    (sign || signin || forgot
      ? field(
          "email",
          "Email address",
          "email",
          "",
          "required autocomplete=email",
        )
      : "") +
    (sign || signin || reset
      ? field(
          "password",
          signin ? "Password" : "New password",
          "password",
          "",
          signin
            ? "required autocomplete=current-password"
            : passwordAttrs,
        )
      : "") +
    (sign || reset
      ? field(
          "confirm",
          "Confirm password",
          "password",
          "",
          passwordAttrs,
        )
      : "") +
    (forgot
      ? area(
          "reason",
          "Reason for recovery",
          "",
          "required minlength=3 maxlength=500",
        )
      : "");
  page(
    title,
    sign
      ? "Use a password of 12 to 256 characters. Verify your email to start using the Free plan."
      : verify
        ? "Confirm the verification link sent to your email."
        : "",
    panel(
      form(
        "auth",
        body,
        sign
          ? "Sign up"
          : signin
            ? "Log in"
            : forgot
              ? "Send reset email"
              : reset
                ? "Reset password"
                : "Verify email",
      ) +
        `<div class="actions">${signin ? link("Create account", "/signup?next=" + safeNext()) + " " + link("Forgot password?", "/forgot") + ' <button class="link" type="button" id="resend-verification">Resend verification email</button>' : link("Log in", "/login?next=" + safeNext())}</div>`,
    ),
    true,
  );
  bindForm("#auth", async (data, f) => {
    if (reset || verify) data.token = token;
    if (sign || reset) validateNewPassword(data);
    const result = await api(
      "/auth/" + (sign ? "signup" : signin ? "login" : path.slice(1)),
      "POST",
      data,
    );
    if (signin) {
      state.session = await api("/session");
      navigate(comeback(), true);
    } else {
      $(".status", f).textContent = result.message;
      if (reset || verify) history.replaceState({}, "", path);
    }
  });
  if (signin) $("#resend-verification").onclick = async (event) => {
    const f = $("#auth");
    if (!f.reportValidity()) return;
    const control = event.currentTarget;
    control.disabled = true;
    try {
      const result = await api("/auth/resend-verification", "POST", rawForm(f));
      $(".status", f).textContent = result.message;
    } catch (error) {
      $(".status", f).textContent = error.message;
    } finally {
      control.disabled = false;
    }
  };
}
async function pricing() {
  page(
    "Choose your plan",
    "Use the Free tools or upgrade for document AI, batch processing and workflows.",
    '<div id="plans" class="plans" aria-live="polite">Loading current prices…</div>',
  );
  const data = await api("/plans");
  $("#plans").innerHTML = data.plans
    .map(
      (plan) =>
        `<article class="plan"><span class="chip ${plan.id === "free" ? "blue" : "purple"}">${icon(plan.id === "free" ? "layers" : "crown", 26)}</span><h2>${esc(plan.name)}</h2><div>${plan.discount ? `<del>${money(plan.base)}</del> · Save ${money(plan.discount)}` : ""}</div><div class="price">${money(plan.payable)}</div><p>${esc(plan.description)}</p><ul><li>${plan.id === "free" ? "14 standard PDF tools" : "All 44 tools and features"}</li><li>${plan.limits.mb} MB per file · ${plan.limits.pages} pages per job</li><li>${plan.limits.daily} jobs per day · Up to ${plan.limits.files} files per job</li><li>${plan.id === "free" ? data.trials + " successful workflow trials" : "Document AI, OCR and batch processing"}</li></ul>${plan.id === "free" ? button("Get Started Free", "/get-started", "primary") : plan.enabled ? button("Select " + plan.name, "/checkout?plan=" + plan.id, "primary") : "Plan unavailable"}</article>`,
    )
    .join("");
}
async function checkout() {
  if (!requireLogin()) return;
  const all = await api("/plans"),
    selected = new URLSearchParams(location.search).get("plan") || "monthly";
  const plan = all.plans.find((v) => v.id === selected && v.id !== "free");
  if (!plan) throw Error("Choose a valid Premium plan.");
  page(
    "Manual UPI checkout",
    plan.name,
    panel(
      `<h2>${money(plan.payable)}</h2><p>Base price ${money(plan.base)} · Discount ${money(plan.discount)}</p><p>${esc(plan.description)}</p>${all.checkout && plan.enabled ? form("buy", "", "Create payment order") : p("Checkout opens once MRHStudio confirms the live QR code and plan prices.")}`,
    ),
    true,
  );
  bindForm("#buy", async () => {
    const order = await api("/orders", "POST", { plan: selected });
    navigate("/payment-status/" + order.id);
  });
}
async function orderPage(id) {
  if (!requireLogin()) return;
  const o = await api("/orders/" + id);
  page(
    "Payment status",
    o.status,
    panel(
      `<h2>Premium ${esc(o.plan)}</h2><p>Order ${esc(id)}</p><p>${money(o.base)} − ${money(o.discount)} discount</p><div class="price">${money(o.payable)}</div><p>${esc(o.recipient)} · ${esc(o.upi_id)}</p>${o.reason ? p(o.reason) : ""}${o.status === "Awaiting Payment" ? `<img src="/api/orders/${id}/qr" width="210" height="210" alt="UPI payment QR"><p>Pay the exact amount, then submit the bank reference and confirmation before ${esc(date(o.expires))}.</p>${form("proof", field("utr", "UTR / transaction reference", "text", "", "required minlength=8 maxlength=35") + field("screenshot", "Confirmation screenshot · up to 5 MB", "file", "", "required accept=image/png,image/jpeg,image/webp"), "Submit for verification")}` : ""}${["Approved", "Refunded"].includes(o.status) ? button("Download receipt", "/api/orders/" + id + "/receipt") : ""}<div class="actions">${button("Dashboard", "/dashboard")}</div>`,
    ),
    true,
  );
  bindForm("#proof", async (_, f) => {
    await api("/orders/" + id + "/proof", "POST", new FormData(f));
    await orderPage(id);
  });
}
async function dashboard() {
  if (!requireLogin()) return;
  const data = await api("/dashboard"),
    s = state.session;
  page(
    "Your dashboard",
    s.user.name + " · " + s.user.email,
    panel(
      `<h2>${esc(s.plan)} plan</h2><p>${Math.max(0, s.limits.daily - data.today)} of ${s.limits.daily} jobs remaining today · Up to ${s.limits.files} files per job · ${s.trials} workflow trials remaining</p>${s.user.expires ? p("Activated " + date(s.user.activated) + " · Expires " + date(s.user.expires)) : ""}<div class="actions">${button("Upgrade or renew", "/premium", "primary") + button("Workflows", "/workflows") + button("Account settings", "/account") + button("Support tickets", "/help")}<button class="link" id="logout">Log out</button></div>`,
    ) +
      panel(
        "<h2>Payment history</h2>" +
          (data.orders
            .map(
              (o) =>
                `<div class="row">${link("Premium " + o.plan, "/payment-status/" + o._id)}<span>${esc(o.status)} · ${money(o.payable)}</span></div>`,
            )
            .join("") || empty("No payment orders yet.")),
      ) +
      panel(
        "<h2>Processing &amp; workflow history</h2>" +
          (data.jobs
            .map(
              (j) =>
                `<div class="row">${link(tool(j.tool)?.name || j.tool, "/job/" + j._id)} ${esc(j.state)} · ${esc(date(j.created))}</div>`,
            )
            .join("") || empty("Your processed jobs will appear here.")),
      ) +
      panel(
        "<h2>Saved workflows</h2>" +
          (data.workflows
            .map(
              (w) => `<p>${link(w.name, "/workflows/builder?id=" + w._id)}</p>`,
            )
            .join("") || empty("No saved workflows.")),
      ),
  );
  $("#logout").onclick = async () => {
    await api("/auth/logout", "POST");
    state.files = [];
    state.session = await api("/session");
    navigate("/");
  };
}
async function account() {
  if (!requireLogin()) return;
  page(
    "Account settings",
    state.session.user.email,
    panel(
      form(
        "profile",
        field("name", "Full name", "text", state.session.user.name, "required"),
        "Save profile",
      ),
    ) +
      panel(
        "<h2>Change password</h2>" +
          form(
            "password",
            field("current", "Current password", "password", "", "required") +
              field(
                "password",
                "New password",
                "password",
                "",
                passwordAttrs,
              ) +
              field(
                "confirm",
                "Confirm new password",
                "password",
                "",
                passwordAttrs,
              ),
            "Change password",
          ),
      ) +
      panel(
        "<h2>Delete account</h2>" +
          form(
            "delete-account",
            field(
              "password",
              "Confirm your password",
              "password",
              "",
              "required",
            ) + check("confirm", "I confirm permanent account deletion.", true),
            "Delete account",
          ),
      ),
    true,
  );
  bindForm("#profile", async (data, f) => {
    await api("/account/profile", "POST", data);
    state.session = await api("/session");
    $(".status", f).textContent = "Profile saved.";
  });
  for (const [id, endpoint] of [
    ["password", "password"],
    ["delete-account", "delete"],
  ])
    bindForm("#" + id, async (data) => {
      if (id === "delete-account") delete data.confirm;
      else validateNewPassword(data);
      await api("/account/" + endpoint, "POST", data);
      state.files = [];
      state.session = await api("/session");
      navigate("/login");
    });
}
async function help() {
  if (!requireLogin()) return;
  const items = await api("/tickets");
  page(
    "Help & support",
    "Ask in English or Hindi, or send MRHStudio a ticket.",
    panel(
      "<h2>AI helpline</h2>" +
        form(
          "chat",
          area("question", "Your question", "", "required maxlength=2000") +
            check(
              "consent",
              "Send my question to NVIDIA for an AI response.",
              true,
            ),
          "Ask helpline",
        ) +
        '<div id="chat-answer"></div>',
    ) +
      panel(
        "<h2>Open a support ticket</h2>" +
          form(
            "ticket",
            select("category", "Category", [
              "PDF tools",
              "Account",
              "Payments",
              "Other",
            ]) +
              select("priority", "Priority", ["Normal", "High", "Low"]) +
              area(
                "description",
                "Describe the problem",
                "",
                "required minlength=5 maxlength=4500",
              ) +
              check(
                "include_chat",
                "Include my recent helpline conversation.",
              ) +
              field(
                "image",
                "Optional private image attachment",
                "file",
                "",
                "accept=image/png,image/jpeg,image/webp",
              ),
            "Create ticket",
          ),
      ) +
      panel(
        "<h2>Your tickets</h2>" +
          (items
            .map(
              (ticket) =>
                `<details class="node"><summary>${esc(ticket.category)} · ${esc(ticket.status)} · ${esc(ticket._id.slice(-8))}</summary><p>${esc(ticket.description)}</p>${ticket.has_attachment ? link("View attachment", "/api/tickets/" + ticket._id + "/attachment") : ""}${ticket.replies.map((r) => `<p><b>${esc(r.by)}</b> ${esc(r.text)}</p>`).join("")}${form("reply-" + ticket._id, area("text", "Reply or reopen", "", "required"), "Send reply")}</details>`,
            )
            .join("") || empty("No support tickets yet.")),
      ),
  );
  bindForm("#chat", async (data) => {
    const result = await api("/help/chat", "POST", {
      question: data.question,
      consent: !!data.consent,
    });
    $("#chat-answer").innerHTML =
      `<p>${esc(result.answer)}</p><a class="link" href="#ticket">Open a ticket for this issue</a>`;
  });
  bindForm("#ticket", async (data, f) => {
    const file = data.image;
    delete data.image;
    data.include_chat = !!data.include_chat;
    const r = await api("/tickets", "POST", data);
    if (file?.size) {
      const fd = new FormData();
      fd.set("image", file);
      try {
        await api("/tickets/" + r.id + "/attachment", "POST", fd);
      } catch (e) {
        note("Ticket created. " + e.message);
      }
    }
    await help();
  });
  items.forEach((t) =>
    bindForm("#reply-" + t._id, async (data) => {
      await api("/tickets/" + t._id + "/reply", "POST", data);
      await help();
    }),
  );
}
async function workflows(builder) {
  if (!requireLogin()) return;
  const list = await api("/workflows");
  if (!builder) {
    page(
      "Saved workflows",
      state.session.trials + " successful trial executions remaining.",
      button("Create workflow", "/workflows/builder", "primary") +
        panel(
          list
            .map(
              (w) =>
                `<div class="row"><div><b>${esc(w.name)}</b><p>${w.nodes.map((n) => esc(tool(n.tool).name)).join(" → ")}</p></div><div class="actions">${button("Edit or run", "/workflows/builder?id=" + w._id, "small")}<button class="btn small" data-duplicate="${w._id}">Duplicate</button><button class="btn small" data-delete="${w._id}">Delete</button></div></div>`,
            )
            .join("") || empty("Create a workflow to connect PDF operations."),
        ),
    );
    $$("[data-duplicate]").forEach(
      (b) =>
        (b.onclick = async () => {
          const w = list.find((v) => v._id === b.dataset.duplicate);
          await api("/workflows", "POST", {
            name: (w.name + " copy").slice(0, 100),
            nodes: w.nodes,
          });
          await workflows(false);
        }),
    );
    $$("[data-delete]").forEach(
      (b) =>
        (b.onclick = async () => {
          if (confirm("Delete this saved workflow?")) {
            await api("/workflows/" + b.dataset.delete, "DELETE");
            await workflows(false);
          }
        }),
    );
    return;
  }
  const id = new URLSearchParams(location.search).get("id"),
    saved = list.find((w) => w._id === id);
  let nodes = (
    saved?.nodes || [
      { tool: "merge-pdf", options: {} },
      { tool: "compress-pdf", options: { level: "medium" } },
    ]
  ).map((n) => ({ ...n, raw: JSON.stringify(n.options || {}, null, 2) }));
  page(
    "Workflow builder",
    "Connect up to 10 operations. Drag nodes or use the arrow buttons to set their order.",
    panel(
      field(
        "name",
        "Workflow name",
        "text",
        saved?.name || "My PDF workflow",
        'id="wf-name" maxlength=100',
      ) +
        '<div id="nodes"></div><div class="actions"><button class="btn" id="add">Add operation</button><button class="btn primary" id="save">Save workflow</button>' +
        button("Saved workflows", "/workflows", "small") +
        "</div>",
    ) +
      panel(
        "<h2>Run workflow</h2>" +
          uploadPanel(tool("automated-workflows")) +
          form(
            "operation",
            field(
              "password",
              "Password for a Protect node (optional)",
              "password",
              "",
              "autocomplete=off",
            ),
            "Run workflow",
          ) +
          '<div id="job-state"></div>',
      ),
  );
  function read() {
    return nodes.map((n) => {
      let opts;
      try {
        opts = JSON.parse(n.raw);
      } catch {
        throw Error("Invalid settings for " + tool(n.tool).name);
      }
      return { tool: n.tool, options: opts };
    });
  }
  function move(from, to) {
    if (to < 0 || to >= nodes.length) return;
    nodes.splice(to, 0, nodes.splice(from, 1)[0]);
    draw();
  }
  function draw() {
    $("#nodes").innerHTML = nodes
      .map(
        (n, i) =>
          `<section class="node" draggable="true" data-index="${i}">${select("tool", "Step " + (i + 1), chainOps, n.tool)}<form class="node-config stack"></form><div class="actions"><button data-up>? Move up</button><button data-down>? Move down</button><button data-remove>Remove</button></div></section>`,
      )
      .join("");
    let dragged = -1;
    $$(".node").forEach((el, i) => {
      const node = nodes[i],
        config = $(".node-config", el),
        settings = JSON.parse(node.raw);
      config.innerHTML =
        node.tool === "protect-pdf"
          ? "<p>The document password is entered when the workflow runs.</p>"
          : options(tool(node.tool));
      for (const input of config.elements) {
        if (!(input.name in settings)) continue;
        const value = settings[input.name];
        if (input.type === "radio") input.checked = input.value === value;
        else if (input.type === "checkbox") input.checked = !!value;
        else
          input.value =
            typeof value === "object" ? JSON.stringify(value) : value;
      }
      const sync = () => {
        node.raw = JSON.stringify(collect(rawForm(config)));
      };
      config.oninput = sync;
      config.onchange = sync;
      config.onsubmit = (e) => e.preventDefault();
      sync();
      $("select", el).onchange = (e) => {
        node.tool = e.target.value;
        node.raw = "{}";
        draw();
      };
      $("[data-up]", el).onclick = () => move(i, i - 1);
      $("[data-down]", el).onclick = () => move(i, i + 1);
      $("[data-remove]", el).onclick = () => {
        nodes.splice(i, 1);
        draw();
      };
      el.ondragstart = () => (dragged = i);
      el.ondragover = (e) => e.preventDefault();
      el.ondrop = (e) => {
        e.preventDefault();
        if (dragged >= 0) move(dragged, i);
      };
    });
  }
  draw();
  $("#add").onclick = () => {
    if (nodes.length >= 10) return note("Maximum 10 steps.");
    nodes.push({ tool: "page-numbers", raw: "{}" });
    draw();
  };
  $("#save").onclick = async () => {
    try {
      const result = await api(
        "/workflows" + (saved ? "/" + id : ""),
        saved ? "PUT" : "POST",
        { name: $("#wf-name").value, nodes: read() },
      );
      note("Workflow saved.");
      navigate("/workflows/builder?id=" + result.id, true);
    } catch (e) {
      note(e.message);
    }
  };
  bindUpload(tool("automated-workflows"), (d) => ({
    nodes: read(),
    password: d.password,
  }));
}
const policies = {
  "/privacy": [
    "Privacy Policy",
    "MRHStudio stores account, payment and support records on the configured VPS. PDF jobs use private storage. External AI processing requires your consent.",
  ],
  "/terms": [
    "Terms of Service",
    "Use tools with documents you have permission to process. Processing limits depend on your plan.",
  ],
  "/refund-policy": [
    "Refund Policy",
    "Open a payment support ticket with the order ID for a refund request. MRHStudio reviews requests manually.",
  ],
  "/cookies": [
    "Cookie Policy",
    "An HTTP-only cookie maintains your session. Your browser stores your theme preference.",
  ],
  "/cancellation": [
    "Subscription Cancellation",
    "Manual UPI purchases pay for one fixed period. Future renewals require another payment.",
  ],
  "/retention": [
    "File Retention",
    "Job downloads expire according to the configured plan retention. Payment records and support attachments are handled separately.",
  ],
  "/contact": [
    "Contact and Support",
    "Sign in to create a private support ticket or view replies from MRHStudio.",
  ],
};
export async function render(path) {
  if (["/login", "/signup", "/forgot", "/reset", "/verify"].includes(path))
    return authentication(path);
  if (path === "/get-started")
    return page(
      "Get started free",
      "Choose a tool now or create an account for higher limits and workflow trials.",
      panel(
        `<div class="actions">${button("Create free account", "/signup", "primary") + button("Browse free tools", "/tools?category=All%20Tools")}</div>`,
      ),
      true,
    );
  if (path === "/premium") return pricing();
  if (path === "/checkout") return checkout();
  if (path.startsWith("/payment-status/"))
    return orderPage(path.split("/").pop());
  if (path === "/dashboard") return dashboard();
  if (path === "/account") return account();
  if (path === "/help") return help();
  if (path === "/workflows" || path === "/workflows/builder")
    return workflows(path.endsWith("builder"));
  if (path.startsWith("/job/")) {
    const id = path.split("/").pop(),
      j = await api("/jobs/" + id);
    return page(
      tool(j.tool).name,
      j.state,
      panel(
        p(j.message || "Job " + id) +
          (j.state === "done" && new Date(j.expires) > new Date()
            ? button(
                "Download result",
                "/api/jobs/" + id + "/download",
                "primary",
              )
            : button("Refresh status", "/job/" + id)),
      ),
      true,
    );
  }
  if (policies[path]) {
    const [title, body] = policies[path];
    page(
      title,
      "MRHStudio",
      panel(
        p(body) +
          (path === "/contact"
            ? button("Open support", "/help", "primary")
            : ""),
      ),
      true,
    );
    try {
      const result = await api("/policy" + path);
      if (result.content)
        $(".panel").prepend(
          Object.assign(document.createElement("p"), {
            textContent: result.content,
          }),
        );
    } catch {}
    return;
  }
  page(
    "Page not found",
    "Choose a tool to continue.",
    button("Browse tools", "/tools"),
  );
}
