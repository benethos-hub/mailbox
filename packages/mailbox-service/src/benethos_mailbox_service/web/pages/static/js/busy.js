// A form is sent once, and one that takes long says that it works
// (docs/mailbox-service/ui/pages.md 4.7). Loaded on every page, the sign-in among them, after app.js, whose
// question before a form goes first. Without it a form posts as always.
"use strict";

// A form that posts and goes on to the server: busy at once, its buttons
// locked a tick later, once the browser took the button pressed into
// what it sends. A second submit sends nothing, so a double click makes
// one token and not two. With data-busy the button pressed gets a
// spinner. <a data-busy> likewise. Undone when the browser shows the page
// again from its history.
document.addEventListener("submit", (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement) || form.method !== "post") return;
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
    if (form.hasAttribute("data-busy")) pressed?.classList.add("busy");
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

// Every form and link of the page usable again.
function free() {
  for (const busy of document.querySelectorAll('form[aria-busy="true"], a[aria-busy="true"]')) {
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
}

window.addEventListener("pageshow", free);

// The browser asks before it leaves an editor with something typed
// (app.js, whose listener comes first) once the form was sent, and so
// locked. No timer runs while it asks: this one runs after "Stay".
window.addEventListener("beforeunload", (event) => {
  if (event.defaultPrevented) setTimeout(free);
});
