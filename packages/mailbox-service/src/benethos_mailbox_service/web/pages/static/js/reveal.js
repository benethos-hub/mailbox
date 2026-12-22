// The eye beside a password field (docs/mailbox-service/ui/pages.md 4.7).
// Loaded on every page, the sign-in among them. Without it the eye is
// not shown and the field stays hidden as typed.
"use strict";

// <button data-reveal="id"> shows what was typed in the password field
// ``id``, and hides it again. Its icon follows aria-pressed.
document.addEventListener("click", (event) => {
  const button = event.target.closest?.("[data-reveal]");
  if (!button) return;
  const field = document.getElementById(button.dataset.reveal);
  if (!field) return;
  const shown = field.type === "password";
  field.type = shown ? "text" : "password";
  button.setAttribute("aria-pressed", String(shown));
});
