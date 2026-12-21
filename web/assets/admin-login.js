import { api } from "./ui.js";

const form = document.querySelector("form");
const status = form.querySelector(".status");
let submitting = false;

form.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.isComposing && event.target instanceof HTMLInputElement) {
    event.preventDefault();
    form.requestSubmit();
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submitting) return;
  submitting = true;
  status.textContent = "";
  try {
    await api("/auth/login", "POST", Object.fromEntries(new FormData(form)));
    location.reload();
  } catch (error) {
    status.textContent = error.message;
    submitting = false;
  }
});
