import { $, icon } from "./ui.js";

try {
  document.body.dataset.theme =
    localStorage.getItem("mrh-admin-theme") || "light";
} catch {}
$("#brand-symbol").innerHTML = icon("form", 42);
$("#reveal").onclick = () => {
  const input = $("[name=password]");
  const visible = input.type === "password";
  input.type = visible ? "text" : "password";
  $("#reveal").textContent = visible ? "Hide" : "Show";
  $("#reveal").setAttribute(
    "aria-label",
    visible ? "Hide password" : "Show password",
  );
};
const form = /** @type {HTMLFormElement} */ (
  document.querySelector("#admin-login")
);
const error = /** @type {HTMLElement} */ (
  document.querySelector("#admin-login-error")
);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  error.textContent = "";
  const button = /** @type {HTMLButtonElement} */ (
    form.querySelector("button[type=submit]")
  );
  button.disabled = true;
  button.textContent = "Signing in…";
  const data = Object.fromEntries(new FormData(form));
  try {
    const response = await fetch("/api/auth/login", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-MRH-Request": "1",
      },
      body: JSON.stringify(data),
    });
    if (!response.ok) {
      error.textContent =
        response.status === 429
          ? "Too many attempts. Please wait and try again."
          : response.status >= 500
            ? "Sign-in is temporarily unavailable. Please try again."
            : "Check your email and password, then try again.";
      return;
    }
    const access = await fetch("/api/admin/overview?view=identity", {
      credentials: "same-origin",
      cache: "no-store",
    });
    if (!access.ok) {
      await fetch("/api/auth/logout", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-MRH-Request": "1" },
      });
      error.textContent =
        access.status === 403
          ? "This account is not authorized for administration."
          : "Administration is temporarily unavailable. Please try again.";
      return;
    }
    location.replace("/admin" + location.search);
  } catch {
    error.textContent = "Login is temporarily unavailable. Please try again.";
  } finally {
    button.disabled = false;
    button.textContent = "Sign in";
  }
});
