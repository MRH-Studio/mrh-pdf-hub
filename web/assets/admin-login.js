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
    form.querySelector("button")
  );
  button.disabled = true;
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
          : "Email or password is incorrect.";
      return;
    }
    location.replace("/admin");
  } catch {
    error.textContent = "Login is temporarily unavailable. Please try again.";
  } finally {
    button.disabled = false;
  }
});
