// The eye beside a password field (docs/mailbox-service/ui/pages.md 4.7).
// Loaded on every page, the sign-in among them. Without it the eye is
// not shown and the field stays hidden as typed.
"use strict";

// <button data-reveal="id"> shows what was typed in the password field
// ``id``, and hides it again. Its icon follows aria-pressed, its tooltip
// says what a click does. A screen reader hears the name and whether it
// is pressed, so the name stays.
document.addEventListener("click", (event) => {
  const button = event.target.closest?.("[data-reveal]");
  if (!button) return;
  const field = document.getElementById(button.dataset.reveal);
  if (!field) return;
  const shown = field.type === "password";
  field.type = shown ? "text" : "password";
  button.setAttribute("aria-pressed", String(shown));
  const name = button.getAttribute("aria-label") || "";
  button.title = shown ? name.replace(/^Show/, "Hide") : name;
});
