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
  chip,
  field,
  area,
  select,
  check,
  submit,
  bindForm,
  navigate,
} from "./ui.js";
const imageTypes = ".jpg,.jpeg,.png,.webp";
function accepts(t) {
  return (
    {
      "word-to-pdf": ".docx",
      "excel-to-pdf": ".xlsx",
      "powerpoint-to-pdf": ".pptx",
      "html-to-pdf": ".html,.htm",
      "digital-signature": ".pdf,.p12,.pfx",
      "jpg-to-pdf": imageTypes,
      "scan-to-pdf": imageTypes,
      "add-watermark": ".pdf," + imageTypes,
      "edit-pdf": ".pdf," + imageTypes,
      "sign-pdf": ".pdf," + imageTypes,
    }[t?.slug] || ".pdf"
  );
}
const multiple = (t) =>
  !t ||
  [
    "merge-pdf",
    "jpg-to-pdf",
    "scan-to-pdf",
    "add-watermark",
    "edit-pdf",
    "sign-pdf",
    "digital-signature",
    "compare-pdf",
    "batch-processing",
    "automated-workflows",
  ].includes(t.slug);
export function uploadPanel(t) {
  return `<div class="upload-box"><div class="dropzone" id="drop">${icon("cloud", 62)}<h2>${t && accepts(t) !== ".pdf" ? "Upload Your Files" : "Upload Your PDF File"}</h2><p>Drag &amp; drop your ${t && accepts(t) !== ".pdf" ? "files" : "PDF"} here or click to browse</p><input id="picked" type="file" hidden accept="${accepts(t)}" ${multiple(t) ? "multiple" : ""}><button id="choose" type="button" class="btn primary choose">${icon("upload", 19)} Choose File</button><span class="cloud-label">or import from</span><div class="clouds" title="Cloud imports are disabled at launch. Choose a file from your device."><button type="button" disabled class="cloud-btn"><i class="drive-mark"></i>Google Drive</button><button type="button" disabled class="cloud-btn"><i class="drop-mark">◆◆</i>Dropbox</button></div></div><div id="picked-list"></div></div>`;
}
const chainOps = [
  "merge-pdf",
  "compress-pdf",
  "remove-pages",
  "extract-pages",
  "organize-pdf",
  "rotate-pdf",
  "add-watermark",
  "page-numbers",
  "protect-pdf",
  "crop-pdf",
  "repair-pdf",
];
export { chainOps };
export function options(t) {
  const s = t.slug;
  const pageRange = field(
    "pages",
    "Pages or ranges",
    "text",
    "",
    'placeholder="All pages, or 1,3-5"',
  );
  const txt = field(
    "text",
    s === "sign-pdf" ? "Signature name" : "Text",
    "text",
    "",
    "maxlength=1800",
  );
  const position = `<div class="fields">${field("x", "Left (pt)", "number", 36)}${field("y", "Bottom (pt)", "number", 48)}${field("size", "Font size (pt)", "number", 14, "min=6 max=120")}</div>`;
  if (s === "compress-pdf")
    return `<strong>Compression level</strong><div class="levels">${["Low", "Medium", "High", "Maximum"].map((l, i) => `<label><input type="radio" name="level" value="${l.toLowerCase()}" ${i === 1 ? "checked" : ""}><b>${l}</b><small>${["Best quality", "Balanced", "Smaller size", "Smallest size"][i]}</small></label>`).join("")}</div>${field("target_kb", "Target size in kB (optional)", "number", "", "min=1 placeholder=500")}<small class="hint" id="estimate">Estimated reduction depends on the images and streams in your PDF. The target is approximate.</small>`;
  if (
    ["split-pdf", "extract-pages", "remove-pages", "organize-pdf"].includes(s)
  )
    return pageRange;
  if (s === "rotate-pdf")
    return (
      pageRange + select("angle", "Rotation (clockwise)", ["90", "180", "270"])
    );
  if (s === "add-watermark" || s === "sign-pdf")
    return (
      txt +
      pageRange +
      "<details><summary>Position and size</summary>" +
      position +
      '</details><small class="hint">For an image overlay, choose the PDF first and the image second.</small>'
    );
  if (s === "page-numbers")
    return (
      field("format", "Page number format", "text", "{page} / {total}") +
      pageRange +
      field("start", "First number", "number", 1)
    );
  if (s === "edit-pdf")
    return (
      select("mode", "Edit operation", [
        "text",
        "image",
        "rectangle",
        "ellipse",
        "drawing",
        "annotation",
        "replace text",
      ]) +
      txt +
      pageRange +
      position +
      `<details><summary>Shape, drawing and replacement options</summary><div class="fields">${field("width", "Width (pt)", "number", 100)}${field("height", "Height (pt)", "number", 50)}</div>${area("points", "Drawing coordinates (JSON)", "[[36,48],[110,72]]")}${field("original", "Text to replace", "text")}</details><small class="hint">Coordinates use PDF points from the bottom left. For images, select the PDF first and the image second.</small>`
    );
  if (s === "crop-pdf")
    return (
      pageRange + field("margin", "Crop each edge (pt)", "number", 18, "min=0")
    );
  if (s === "protect-pdf" || s === "unlock-pdf")
    return (
      field(
        "password",
        "Document password",
        "password",
        "",
        "required autocomplete=off",
      ) +
      (s === "unlock-pdf"
        ? check("authorized", "I am authorized to unlock this PDF.", true)
        : "")
    );
  if (s === "digital-signature")
    return (
      select("mode", "Certificate operation", ["sign", "verify"]) +
      field(
        "password",
        "PKCS#12 passphrase",
        "password",
        "",
        "autocomplete=off",
      ) +
      '<small class="hint">For signing, select the PDF and then a PKCS#12 certificate. Verification reports integrity and certificate trust separately.</small>'
    );
  if (s === "pdf-forms")
    return select("mode","Form operation",["fill","create","flatten"])+area(
      "fields",
      "Form field names and values (JSON)",
      '{"Name":"Alex"}',
      "required",
    )+'<details><summary>New field placement</summary>'+field("page","Page","number",1,"min=1")+position+'</details>';
  if (s === "manual-pdf-redaction")
    return (
      area(
        "regions",
        "Redaction regions (JSON)",
        '[{"page":1,"rect":[0.1,0.1,0.4,0.08]}]',
        "required",
      ) +
      '<small class="hint">Use top-left x, y, width and height as fractions of the page. Output pages are flattened to permanently remove the original content.</small>' +
      check(
        "confirmed",
        "I reviewed each region and confirm permanent removal.",
        true,
      )
    );
  if (s === "batch-processing")
    return (
      select(
        "operation",
        "Apply to every PDF",
        chainOps.filter((v) => v !== "merge-pdf"),
      ) + area("options", "Operation settings (JSON)", "{}")
    );
  if (t.category === "OCR")
    return (
      select("language", "Recognition language", ["eng", "hin", "eng+hin"]) +
      select("psm", "Layout · 3 automatic, 4 column, 6 block, 11 sparse", [
        "3",
        "4",
        "6",
        "11",
      ])
    );
  if (s.startsWith("ai-"))
    return (
      (s === "ai-data-extraction"
        ? select("export", "Output format", ["json", "csv", "xlsx"])
        : "") +
      (s === "ai-pdf-translator"
        ? field("language", "Translate into", "text", "Hindi", "required")
        : area(
            "question",
            s === "ai-chat-with-pdf" ? "Question" : "Instructions (optional)",
            "",
            s === "ai-chat-with-pdf" ? "required" : "",
          )) +
      check(
        "consent",
        "I agree to send selected document text and my request to NVIDIA for processing.",
        true,
      ) +
      (s.includes("smart")
        ? '<small class="hint">Download and review suggestions before using Split PDF or Redact PDF.</small>'
        : "")
    );
  if (s === "html-to-pdf")
    return '<small class="hint">Converts local UTF-8 headings, paragraphs and lists. Remote assets and scripts are excluded.</small>';
  if (t.category === "Convert")
    return '<small class="hint">Layout may change during conversion. PDF to PPT preserves page appearance as slide images. Office imports use DOCX, XLSX and PPTX.</small>';
  return "";
}
export function workPanel(t) {
  return `<section class="tool-work"><div class="work-title">${chip(t)}<div><h2>${esc(t.name)}</h2><p>${esc(t.description)}</p></div></div>${uploadPanel(t)}<form id="operation" class="stack"><small class="hint">${accepts(t)}${state.session ? " · " + state.session.limits.mb + " MB per file" : ""}</small>${options(t)}${submit(t.name)}</form><div id="job-state" aria-live="polite"></div></section>`;
}
async function estimateCompression() {
  const label = $("#estimate"),
    file = state.files[0];
  if (!label || !file) return;
  const sample = new TextDecoder("latin1").decode(
    await file.slice(0, 600000).arrayBuffer(),
  );
  const lengths = [
    ...sample.matchAll(
      /<<[^<>]{0,1200}\/Filter\s*\/DCTDecode[^<>]{0,1200}>>|<<[^<>]{0,1200}\/DCTDecode[^<>]{0,1200}>>/g,
    ),
  ].map((m) => Number(m[0].match(/\/Length\s+(\d+)\s*(?:\/|>>)/)?.[1] || 0));
  const bytes = lengths.reduce((a, b) => a + b, 0);
  const level = $("input[name=level]:checked")?.value || "medium";
  const estimate = Math.round(
    Math.min(0.85, bytes / file.size) *
      { low: 0, medium: 0.18, high: 0.35, maximum: 0.5 }[level] *
      100,
  );
  label.textContent =
    estimate > 0
      ? "Rough estimated reduction: " +
        estimate +
        "% based on sampled JPEG streams. Actual savings may differ."
      : "Estimated reduction is unavailable for this file. Processing measures the actual result.";
}
function showFiles(t) {
  const el = $("#picked-list");
  if (!el) return;
  el.innerHTML = state.files.length
    ? `<ul class="files">${state.files.map((f, i) => `<li><span>${icon("file", 14)} ${esc(f.name)} · ${(f.size / 1000000).toFixed(2)} MB</span><button type="button" data-rm="${i}" aria-label="Remove ${esc(f.name)}">Remove</button></li>`).join("")}</ul><button class="link" type="button" id="replace">Replace files</button> ${!t ? '<button class="btn small primary" type="button" id="pick-tool">Choose a tool</button>' : ""}`
    : "";
  $$("[data-rm]", el).forEach(
    (b) =>
      (b.onclick = () => {
        state.files.splice(+b.dataset.rm, 1);
        showFiles(t);
      }),
  );
  if ($("#replace"))
    $("#replace").onclick = () => {
      $("#picked").dataset.replace = "1";
      $("#picked").click();
    };
  if ($("#pick-tool")) $("#pick-tool").onclick = pickTool;
  if (t?.slug === "compress-pdf") estimateCompression().catch(() => {});
}
function pickTool() {
  const dialog = $("#dialog");
  $("#dialog-body").innerHTML =
    `<h2>Choose a PDF tool</h2><p class="muted">${state.files.length} file(s) selected</p><div class="filters">${["merge-pdf", "split-pdf", "compress-pdf", "rotate-pdf", "extract-pages", "edit-pdf", "pdf-to-jpg", "add-watermark"].map((s) => button(tool(s).name, "/tools/" + s, "small")).join("")}${button("All tools", "/tools", "small")}</div>`;
  dialog.showModal();
  dialog
    .querySelectorAll("a")
    .forEach((a) => (a.onclick = () => dialog.close()));
}
export function collect(data) {
  for (const k of ["fields", "regions", "points", "options"]) {
    if (data[k]) {
      try {
        data[k] = JSON.parse(data[k]);
      } catch {
        throw Error("Enter valid JSON for " + k + ".");
      }
    }
  }
  for (const k of ["confirmed", "authorized", "consent"])
    if (data[k]) data[k] = true;
  for (const k of [
    "target_kb",
    "size",
    "margin",
    "angle",
    "x",
    "y",
    "width",
    "height",
    "start",
  ])
    if (data[k] !== " " && data[k] !== undefined) {
      if (data[k] === "") delete data[k];
      else data[k] = Number(data[k]);
    }
  return data;
}
export function bindUpload(t, onSubmit) {
  const ctl = $("#picked");
  if (!ctl) return;
  $("#choose").onclick = () => ctl.click();
  const drop = $("#drop");
  drop.onclick = (e) => {
    if (
      e.target === drop ||
      e.target.tagName === "P" ||
      e.target.tagName === "H2"
    )
      ctl.click();
  };
  function add(list, replace) {
    const accepted = accepts(t).split(",");
    const files = Array.from(list);
    if (
      files.some(
        (f) => !accepted.some((ext) => f.name.toLowerCase().endsWith(ext)),
      )
    )
      return note("Choose a supported file: " + accepted.join(", "));
    if (
      files.some(
        (f) =>
          !f.size ||
          (state.session && f.size > state.session.limits.mb * 1000000),
      )
    )
      return note("File is empty or exceeds your upload limit.");
    const count = files.length + (replace || !multiple(t) ? 0 : state.files.length);
    if (state.session && count > state.session.limits.files)
      return note(`Choose up to ${state.session.limits.files} files per job.`);
    state.files =
      replace || !multiple(t)
        ? files.slice(0, multiple(t) ? undefined : 1)
        : [...state.files, ...files];
    showFiles(t);
    if (!t && state.files.length) pickTool();
  }
  ctl.onchange = () => {
    add(ctl.files, ctl.dataset.replace === "1");
    ctl.value = "";
    delete ctl.dataset.replace;
  };
  drop.ondragover = (e) => {
    e.preventDefault();
    drop.classList.add("drag");
  };
  drop.ondragleave = () => drop.classList.remove("drag");
  drop.ondrop = (e) => {
    e.preventDefault();
    drop.classList.remove("drag");
    add(e.dataTransfer.files, false);
  };
  showFiles(t);
  $$("input[name=level]").forEach(
    (el) => (el.onchange = () => estimateCompression().catch(() => {})),
  );
  if (t)
    bindForm("#operation", async (data, form) => {
      if (!state.files.length) throw Error("Choose at least one file.");
      if (
        t.premium &&
        state.session?.tier !== "premium" &&
        t.slug !== "automated-workflows"
      ) {
        const msg = $(".status", form);
        msg.innerHTML =
          "This tool requires Premium. " +
          button("View plans", "/premium", "small");
        return;
      }
      await startJob(t.slug, onSubmit ? onSubmit(data) : collect(data), form);
    });
}
const pendingUploads = new WeakMap();
export async function startJob(slug, opts, form) {
  const data = new FormData();
  data.set("tool", slug);
  const options = JSON.stringify(opts);
  data.set("options", options);
  let submission = pendingUploads.get(form);
  if (!submission || submission.slug !== slug || submission.options !== options ||
      submission.files.length !== state.files.length ||
      state.files.some((file, i) => file !== submission.files[i])) {
    submission = {key: crypto.randomUUID(), slug, options, files: [...state.files]};
    pendingUploads.set(form, submission);
  }
  state.files.forEach((f) => data.append("files", f));
  const box = $("#job-state");
  box.innerHTML =
    '<p class="status">Uploading files…</p><progress max="100"></progress>';
  const progress = $("progress", box);
  const result = await new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/jobs");
    xhr.setRequestHeader("X-MRH-Request", "1");
    xhr.setRequestHeader("Idempotency-Key", submission.key);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) progress.value = (e.loaded * 100) / e.total;
    };
    xhr.onload = () => {
      let j;
      try {
        j = JSON.parse(xhr.responseText);
      } catch {
        j = { detail: "File service unavailable." };
      }
      if (xhr.status >= 400) {
        box.innerHTML = "";
        reject(
          Error(typeof j.detail === "string" ? j.detail : "Upload rejected."),
        );
      } else resolve(j);
    };
    xhr.onerror = () => {
      box.innerHTML = "";
      reject(Error("Upload connection failed."));
    };
    xhr.send(data);
  });
  const id = result.id;
  pendingUploads.delete(form);
  $(".status", form).textContent = "";
  box.innerHTML =
    '<p class="status">Queued for processing…</p><progress max="100"></progress><button class="link" type="button">Cancel job</button>';
  $("button", box).onclick = async () => {
    try {
      await api("/jobs/" + id + "/cancel", "POST");
      note("Cancellation requested.");
    } catch (e) {
      note(e.message);
    }
  };
  await new Promise((resolve, reject) => {
    const events = new EventSource("/api/jobs/" + id + "/events");
    events.onmessage = (e) => {
      const job = JSON.parse(e.data);
      if (!box.isConnected) {
        events.close();
        resolve();
        return;
      }
      if (job.state === "done") {
        events.close();
        const sizes =
          slug === "compress-pdf"
            ? `<p>${(job.input_bytes / 1000).toFixed(1)} kB → ${(job.output_bytes / 1000).toFixed(1)} kB · ${Math.round((1 - job.output_bytes / job.input_bytes) * 100)}% smaller</p>`
            : "";
        box.innerHTML =
          sizes +
          button(
            "Download " + esc(job.name),
            "/api/jobs/" + id + "/download",
            "primary",
          );
        if (["ai-smart-redaction", "ai-smart-split"].includes(slug))
          import("./review.js")
            .then((m) =>
              m.showReview(slug, "/api/jobs/" + id + "/download", box, form),
            )
            .catch((e) => note(e.message));
        resolve();
      } else if (["failed", "cancelled"].includes(job.state)) {
        events.close();
        box.innerHTML = "";
        reject(Error(job.message || job.state));
      } else {
        $(".status", box).textContent =
          job.state === "running"
            ? "Processing your document…"
            : "Queued for processing…";
        $("progress", box).value = job.progress;
      }
    };
    events.onerror = () => {
      events.close();
      box.innerHTML = button("Check job status", "/job/" + id, "small");
      resolve();
    };
  });
}
