// The second factor in a form, and passkeys (docs/mailbox-service/AUTHENTICATION.md 4,
// 5). The browser makes and signs passkeys, this script carries its
// answer into the form that asked.
//
// An element data-ways holds the methods of the second step, each a
// data-way: "passkey", "totp" or "recovery". One shows at a time, the
// first that works, with its fields on and the others' off. "Try
// another way" (data-ways-other) lists them (data-way-pick). Where the
// passkey shows, sending the form first signs the challenge of its
// data-passkey-options with one of the person's passkeys, puts the
// answer in its hidden field "passkey" and sends the form again with the
// button that sent it, or in a dialog with the dialog's own. data-ways-focus puts the cursor
// in the step when the page opens, data-ways-first names the method shown
// first when the user has it, on the step or on a dialog opened again.
// A <button data-passkey-create="options"> makes a new passkey and sends
// its answer in the hidden field "answer".
// A passkey is offered only where the browser makes passkeys, and an
// element data-passkey-missing shows instead. Without this script the
// first code field shows alone.
"use strict";

// base64url, as WebAuthn writes bytes in JSON, to bytes and back.
function bytesOf(text) {
  const base = text.replace(/-/g, "+").replace(/_/g, "/");
  const padded = base + "===".slice((base.length + 3) % 4);
  return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0)).buffer;
}

function textOf(buffer) {
  let binary = "";
  for (const byte of new Uint8Array(buffer)) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function described(list) {
  return (list || []).map((item) => ({ ...item, id: bytesOf(item.id) }));
}

function creation(options) {
  return {
    ...options,
    challenge: bytesOf(options.challenge),
    user: { ...options.user, id: bytesOf(options.user.id) },
    excludeCredentials: described(options.excludeCredentials),
  };
}

function request(options) {
  return {
    ...options,
    challenge: bytesOf(options.challenge),
    allowCredentials: described(options.allowCredentials),
  };
}

// The credential as the service reads it: the JSON of WebAuthn Level 3.
function answerOf(credential) {
  const found = credential.response;
  const response = { clientDataJSON: textOf(found.clientDataJSON) };
  for (const key of ["attestationObject", "authenticatorData", "signature", "userHandle"]) {
    if (found[key]) response[key] = textOf(found[key]);
  }
  return JSON.stringify({
    id: credential.id,
    rawId: textOf(credential.rawId),
    type: credential.type,
    response,
    clientExtensionResults: credential.getClientExtensionResults(),
  });
}

const works = "PublicKeyCredential" in window && Boolean(navigator.credentials);

// The browser's answer in the form's notice, which shows only with a
// text.
function say(form, text) {
  const status = form.querySelector("[data-passkey-status]");
  if (!status) return;
  status.textContent = text;
  status.hidden = !text;
}

// While the browser asks, the form takes no second click: its buttons
// are locked and the notice says it waits. ``busy`` false frees them.
function waiting(form, buttons, busy) {
  if (busy) {
    form.dataset.passkeyBusy = "";
  } else {
    delete form.dataset.passkeyBusy;
  }
  for (const button of buttons) button.disabled = busy;
  say(form, busy ? "Waiting for your browser…" : "");
}

// The methods of a step this browser can use, in their order.
function usable(step) {
  return [...step.querySelectorAll("[data-way]")].filter(
    (way) => way.dataset.way !== "passkey" || works,
  );
}

// Whether a part of a form is in use: in no dialog, or in the open one.
// A dialog closed with Cancel stays in its form, and its step then asks
// for nothing.
function inUse(part) {
  const dialog = part.closest("dialog");
  return !dialog || dialog.open;
}

function firstInUse(form, selector) {
  return [...(form.querySelectorAll?.(selector) || [])].find(inUse);
}

function active(step) {
  return step.querySelector("[data-way]:not([hidden])");
}

// The buttons that send the form of the step, locked or free.
function lock(form, locked) {
  for (const button of form?.querySelectorAll("[type=submit]") || []) {
    button.disabled = locked;
  }
}

// Shows the method ``name`` of the step, its fields on, the others off.
// A method shown frees the form's buttons again.
function show(step, name) {
  for (const way of step.querySelectorAll("[data-way]")) {
    const on = way.dataset.way === name;
    way.hidden = !on;
    for (const field of way.querySelectorAll("input")) field.disabled = !on;
  }
  for (const hint of step.querySelectorAll("[data-ways-only]")) hint.hidden = true;
  step.querySelector("[data-ways-choices]").hidden = true;
  const other = step.querySelector("[data-ways-other]");
  other.hidden = usable(step).length < 2;
  other.setAttribute("aria-expanded", "false");
  if (name !== null) lock(step.closest("form"), false);
  say(step.closest("form") || step, "");
}

function focus(step) {
  const way = active(step);
  const field = way && way.querySelector("input:not([type=hidden])");
  const target = field || step.closest("form")?.querySelector("[type=submit]");
  target?.focus();
}

// Shows the first method of the step, or the one named to come first.
function begin(step) {
  const ways = usable(step);
  if (!ways.length) return;
  for (const pick of step.querySelectorAll("[data-way-pick]")) {
    pick.hidden = !ways.some((way) => way.dataset.way === pick.dataset.wayPick);
  }
  // A dialog opened again after a refusal names it for its step.
  const named =
    step.dataset.waysFirst || step.closest("dialog[data-open]")?.dataset.waysFirst;
  const first = ways.find((way) => way.dataset.way === named);
  show(step, (first || ways[0]).dataset.way);
}

// The submit button a step means where none was pressed: in a dialog its
// own last one, as Enter there means it (app.js), else the form's first.
function meant(form, step) {
  const dialog = step.closest("dialog");
  const own = [...form.elements].filter(
    (one) => one.type === "submit" && dialog?.contains(one),
  );
  return own[own.length - 1] || null;
}

// Sends the form again once the passkey answered, with the button that
// sent it first: its name and value, such as step=save, go along.
function resend(form, sender) {
  if (sender?.form === form && sender.isConnected) {
    form.requestSubmit(sender);
  } else {
    form.requestSubmit();
  }
}

// The question the browser asks for a form now, to take it back.
const questions = new WeakMap();

async function sign(form, way, sender) {
  const buttons = form.querySelectorAll("[type=submit]");
  const question = new AbortController();
  questions.set(form, question);
  waiting(form, buttons, true);
  try {
    const publicKey = request(JSON.parse(way.dataset.passkeyOptions));
    const { signal } = question;
    const credential = await navigator.credentials.get({ publicKey, signal });
    // Cancelled in the page while the browser asked: nothing is sent.
    if (signal.aborted) return;
    way.querySelector("[name=passkey]").value = answerOf(credential);
  } catch (error) {
    if (question.signal.aborted) return;
    throw error;
  } finally {
    // Taken back, the form is free already, and may ask anew by now.
    if (questions.get(form) === question) {
      questions.delete(form);
      waiting(form, buttons, false);
    }
  }
  resend(form, sender || meant(form, way));
}

async function create(button) {
  const form = button.form;
  waiting(form, [button], true);
  try {
    const options = creation(JSON.parse(button.dataset.passkeyCreate));
    const credential = await navigator.credentials.create({ publicKey: options });
    form.elements.answer.value = answerOf(credential);
  } finally {
    waiting(form, [button], false);
  }
  form.requestSubmit();
}

// NotAllowedError: the person cancelled, or the time ran out.
function failed(form, error, made) {
  const cancelled = error && error.name === "NotAllowedError";
  say(
    form,
    made
      ? cancelled
        ? "No passkey was made. Try again."
        : "The browser made no passkey: " + (error && error.message)
      : cancelled
        ? "The passkey was not used. Try again, or try another way."
        : "The browser used no passkey: " + (error && error.message),
  );
}

// The list of the methods in place of the one shown, its fields off
// and the form's buttons locked until a pick.
function choose(step) {
  show(step, null);
  const other = step.querySelector("[data-ways-other]");
  other.setAttribute("aria-expanded", "true");
  other.hidden = true;
  step.querySelector("[data-ways-choices]").hidden = false;
  lock(step.closest("form"), true);
  step.querySelector("[data-way-pick]:not([hidden])")?.focus();
}

// A form whose step shows the passkey asks for it before it is sent,
// and one whose step lists the methods waits for a pick, also when the
// Enter key sends it. Capturing at the window, the form goes nowhere
// else until then.
window.addEventListener(
  "submit",
  (event) => {
    const form = event.target;
    const choosing = firstInUse(form, "[data-ways-choices]:not([hidden])");
    if (choosing) {
      event.preventDefault();
      event.stopImmediatePropagation();
      choosing.querySelector("[data-way-pick]:not([hidden])")?.focus();
      return;
    }
    const way = firstInUse(form, '[data-way="passkey"]:not([hidden])');
    if (!way || way.querySelector("[name=passkey]").value) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if ("passkeyBusy" in form.dataset) return;
    sign(form, way, event.submitter).catch((error) => failed(form, error, false));
  },
  true,
);

// Takes back what the form asks the browser for, and frees the form.
function takeBack(form) {
  const question = form && questions.get(form);
  if (!question) return;
  questions.delete(form);
  question.abort();
  waiting(form, form.querySelectorAll("[type=submit]"), false);
}

// A dialog closed starts anew when it opens next: the browser's question
// goes with it, its step shows its first method, and the form's buttons
// are free, those outside it as well.
document.addEventListener(
  "close",
  (event) => {
    for (const step of event.target.querySelectorAll("[data-ways]")) {
      takeBack(step.closest("form"));
      begin(step);
    }
  },
  true,
);

document.addEventListener("click", (event) => {
  const other = event.target.closest?.("[data-ways-other]");
  if (other) {
    choose(other.closest("[data-ways]"));
    return;
  }
  const pick = event.target.closest?.("[data-way-pick]");
  if (pick) {
    const step = pick.closest("[data-ways]");
    show(step, pick.dataset.wayPick);
    const form = step.closest("form");
    // A passkey picked asks for it at once, when nothing else is missing.
    if (pick.dataset.wayPick === "passkey" && form?.checkValidity()) {
      resend(form, meant(form, step));
    } else {
      focus(step);
    }
    return;
  }
  const button = event.target.closest?.("[data-passkey-create]");
  if (!button || !button.form) return;
  event.preventDefault();
  if ("passkeyBusy" in button.form.dataset) return;
  create(button).catch((error) => failed(button.form, error, true));
});

function reveal() {
  const shown = works ? "[data-passkey-create]" : "[data-passkey-missing]";
  for (const element of document.querySelectorAll(shown)) element.hidden = false;
  for (const step of document.querySelectorAll("[data-ways]")) {
    begin(step);
    if ("waysFocus" in step.dataset) focus(step);
  }
}

// Deferred like every script of a page: the page is read by now.
reveal();
