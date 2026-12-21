// A form that takes long says that it works (docs/mailbox-service/ui/pages.md
// 4.7). Loaded on every page, the sign-in among them, after app.js, whose
// question before a form goes first. Without it a form posts as always.
"use strict";

// <form data-busy> that goes on to the server: busy at once, its buttons
// locked a tick later, once the browser took the button pressed into
// what it sends, the one pressed with a spinner. A second submit sends
// nothing. <a data-busy> likewise. Undone when the browser shows the
// page again from its history.
document.addEventListener("submit", (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement) || !form.hasAttribute("data-busy")) return;
  if (form.getAttribute("aria-busy") === "true") {
    event.preventDefault();
    return;
  }
  if (event.defaultPrevented) return;
  form.setAttribute("aria-busy", "true");
  const pressed = event.submitter;
  setTimeout(() => {
    for (const control of form.elements) {
      if (control.type !== "submit" || control.disabled) continue;
      control.disabled = true;
      control.dataset.locked = "";
    }
    pressed?.classList.add("busy");
  });
});

document.addEventListener("click", (event) => {
  const link = event.target.closest?.("a[data-busy]");
  if (!link || event.button !== 0) return;
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  if (link.getAttribute("aria-busy") === "true") {
    event.preventDefault();
    return;
  }
  if (event.defaultPrevented) return;
  link.setAttribute("aria-busy", "true");
  link.setAttribute("aria-disabled", "true");
  link.classList.add("busy");
});

window.addEventListener("pageshow", () => {
  for (const busy of document.querySelectorAll('[data-busy][aria-busy="true"]')) {
    busy.removeAttribute("aria-busy");
    if (busy instanceof HTMLAnchorElement) busy.removeAttribute("aria-disabled");
  }
  for (const control of document.querySelectorAll("[data-locked]")) {
    control.disabled = false;
    delete control.dataset.locked;
  }
  for (const spinning of document.querySelectorAll(".busy")) {
    spinning.classList.remove("busy");
  }
});
