import { $, $$, esc, note } from "./ui.js";
import { startJob } from "./workspace.js";

export async function showReview(slug, url, box, form) {
  const data = await (await fetch(url)).json();
  const splitting = slug === "ai-smart-split";
  const options = splitting ? data.sections : data.candidates;
  const group = document.createElement("section");
  group.className = "panel";
  group.innerHTML = `<h2>${splitting ? "Review section boundaries" : "Review redaction candidates"}</h2><p>${splitting ? "Keep the starts you want to split on." : "Check every passage you want permanently removed. Review the output before sharing."}</p>${options.map((o, i) => `<label class="checks"><input type="checkbox" value="${i}" ${splitting ? "checked" : ""} ${splitting && o.start === 1 ? "disabled" : ""}>Page ${Number(o.start || o.page)} Â· ${esc(o.title || o.text)}</label>`).join("")}${options.length ? `<button class="btn primary" type="button">${splitting ? "Split at selected pages" : "Permanently redact selected passages"}</button>` : "<p>No matching passages found. You can use Redact PDF to select additional regions.</p>"}`;
  box.append(group);
  const confirm = $("button", group);
  if (confirm)
    confirm.onclick = async () => {
      try {
        const selected = $$("input:checked", group).map(
          (input) => options[Number(input.getAttribute("value"))],
        );
        if (!selected.length) return note("Select at least one suggestion.");
        confirm.disabled = true;
        const opts = splitting
          ? {
              pages: selected
                .map((o, i) => {
                  const end = (selected[i + 1]?.start || data.pages + 1) - 1;
                  return o.start === end ? String(end) : o.start + "-" + end;
                })
                .join(","),
            }
          : { confirmed: true, regions: selected.flatMap((o) => o.regions) };
        await startJob(
          splitting ? "split-pdf" : "manual-pdf-redaction",
          opts,
          form,
        );
      } catch (e) {
        note(e.message);
      } finally {
        confirm.disabled = false;
      }
    };
}
