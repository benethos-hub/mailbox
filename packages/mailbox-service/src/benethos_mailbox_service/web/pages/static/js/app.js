// The configuration UI's own script. The pages work without it; it adds a
// question before forms that change much, copy buttons and a few keys.
// No inline handlers: the content security policy allows scripts from
// this origin only.
"use strict";

// --- the question before a form (docs/mailbox-service/UI.md 7) -------------------------------

// <form data-confirm="Delete this? It cannot be undone."> asks before it
// is sent; so does a <button data-confirm="..."> for the submit it makes.
// The text up to the first question mark is the heading, the rest says
// what happens. data-confirm-label names the button, data-confirm-danger
// makes it red. The button carries the icon of the one that asked, and
// where the action is itself a Cancel, the way back reads "Keep it".
// data-confirm-names="id id" names what those fields hold, e.g. the
// recipients of a message: "It goes to ann@example.org."
const asked = new WeakSet();

function named(source) {
  const ids = (source.dataset.confirmNames || "").split(" ").filter(Boolean);
  const names = ids.map((id) => document.getElementById(id)?.value.trim()).filter(Boolean);
  return names.length ? ` It goes to ${names.join(", ")}.` : "";
}

function ask(source, submitter) {
  const button = submitter || source.querySelector('[type="submit"]');
  return askWith(source.dataset.confirm + named(source), {
    label: source.dataset.confirmLabel || "OK",
    danger: source.hasAttribute("data-confirm-danger"),
    icon: button?.querySelector("svg.i"),
  });
}

// Who waits for the answer of the dialog.
let answer = null;

// The dialog is closed: its answer goes to who asked. The event comes a
// moment after, and by then the dialog may ask the next question.
function answered(dialog) {
  if (dialog.open) return;
  answer?.(dialog.returnValue === "ok");
  answer = null;
}

document.getElementById("confirm")?.addEventListener("close", (event) => answered(event.target));

function askWith(question, { label, danger = false, icon = null }) {
  const dialog = document.getElementById("confirm");
  if (!(dialog instanceof HTMLDialogElement) || !dialog.showModal) {
    return Promise.resolve(window.confirm(question));
  }
  const end = question.indexOf("?");
  const heading = end < 0 ? question : question.slice(0, end + 1);
  document.getElementById("confirm-title").textContent = heading;
  document.getElementById("confirm-text").textContent =
    end < 0 ? "" : question.slice(end + 1).trim();
  const ok = document.getElementById("confirm-ok");
  ok.replaceChildren(...(icon ? [icon.cloneNode(true), " "] : []), label);
  document.getElementById("confirm-cancel").textContent = /^Cancel\b/.test(label)
    ? "Keep it"
    : "Cancel";
  ok.className = danger ? "danger solid" : "primary";
  answered(dialog);
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((resolve) => {
    answer = resolve;
  });
}

// A form with data-confirm-when="moved" asks only when its select with
// data-was holds another value than it had: a new name alone saves. One
// with data-confirm-when="chosen:id:value" asks only while the select
// of that id holds the value, e.g. delete for good among the actions.
// A form or button with data-confirm-when="filled:id id" asks only while
// one of those fields holds something: Send without a recipient goes to
// the service unasked, which names the field to fill. A button with
// data-confirm-when="edited" asks only while its form holds what was
// typed or came back typed.
function unchanged(source) {
  const when = source.dataset.confirmWhen || "";
  if (when === "edited") return !edited(source.form);
  if (when.startsWith("chosen:")) {
    const [, id, value] = when.split(":");
    return document.getElementById(id)?.value !== value;
  }
  if (when.startsWith("filled:")) {
    const ids = when.slice("filled:".length).split(" ");
    return ids.every((id) => !document.getElementById(id)?.value.trim());
  }
  if (when !== "moved") return false;
  const form = source instanceof HTMLFormElement ? source : source.form;
  const select = form?.querySelector("[data-was]");
  return !select || select.value === select.dataset.was;
}

document.addEventListener("submit", (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement) || form.method === "dialog") return;
  const submitter = event.submitter;
  const source = submitter?.dataset.confirm ? submitter : form;
  if (!source.dataset.confirm || unchanged(source)) return;
  if (asked.has(form)) {
    asked.delete(form);
    return;
  }
  event.preventDefault();
  ask(source, submitter).then((yes) => {
    if (!yes) {
      goesOn = null;
      return;
    }
    asked.add(form);
    form.requestSubmit(submitter && form.contains(submitter) ? submitter : null);
  });
});

// Enter in a field of a dialog means the dialog's own submit button. The
// browser means the first of the form, which is not the dialog's where
// the form has one earlier in the page, as Save in the head of Settings.
document.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.defaultPrevented || event.isComposing) return;
  const field = event.target;
  const dialog = field.closest?.("dialog");
  if (!(field instanceof HTMLInputElement) || !field.form || !dialog) return;
  const buttons = [...field.form.elements].filter((one) => one.type === "submit");
  const own = buttons.filter((one) => dialog.contains(one));
  if (!own.length || dialog.contains(buttons[0])) return;
  event.preventDefault();
  field.form.requestSubmit(own[own.length - 1]);
});

// --- password fields (docs/mailbox-service/ui/pages.md 4.7) -----------------------

// The eye beside a password field is reveal.js, loaded on the sign-in
// page as well.

// <input data-same-as="id"> refuses while it differs from the field ``id``,
// so the browser says so before anything is sent.
function checkSame(repeat) {
  const first = document.getElementById(repeat.dataset.sameAs);
  const differs = first && repeat.value !== "" && repeat.value !== first.value;
  repeat.setCustomValidity(differs ? "The two new passwords differ." : "");
}

document.addEventListener("input", (event) => {
  for (const repeat of document.querySelectorAll("[data-same-as]")) {
    if (event.target === repeat || event.target.id === repeat.dataset.sameAs) {
      checkSame(repeat);
    }
  }
});

// --- lists that act in the row (docs/mailbox-service/UI.md 4.2) ----------------------------------

// <button data-toggle="id"> opens and closes the form at a row, or at the
// head of a list, and puts the cursor in its first field.
document.addEventListener("click", (event) => {
  const button = event.target.closest?.("[data-toggle]");
  if (!button) return;
  const target = document.getElementById(button.dataset.toggle);
  if (!target) return;
  const open = !target.classList.contains("open");
  target.classList.toggle("open", open);
  for (const other of document.querySelectorAll(`[data-toggle="${target.id}"]`)) {
    other.setAttribute("aria-expanded", String(open));
  }
  if (open) target.querySelector("input:not([type=hidden]), select")?.focus();
});

// --- the grants in their editor (components/grants.html) -------------------

// The number of an added grant in place of the mark __i__ of the
// template, in the names and ids alone, also in a template inside: what a
// person reads, such as the address of an account, may hold the mark.
function numbered(root, index) {
  for (const element of root.querySelectorAll("*")) {
    for (const attribute of element.attributes) {
      if (attribute.name === "value" || !attribute.value.includes("__i__")) continue;
      attribute.value = attribute.value.replaceAll("__i__", String(index));
    }
    if (element instanceof HTMLTemplateElement) numbered(element.content, index);
  }
}

// Add a grant (data-grant-add) opens the empty grant under it, and once
// that is open adds a further one at each click from <template
// data-grant-template>, its fields numbered on from the form's count of
// grants, with a bin (data-grant-drop) that takes it out again. Without
// the script the empty grant shows, one more grant at each Save.
document.addEventListener("click", (event) => {
  const add = event.target.closest?.("[data-grant-add]");
  const drop = event.target.closest?.("[data-grant-drop]");
  if (drop) {
    drop.closest(".grant-line")?.remove();
    return;
  }
  if (!add) return;
  const lines = add.closest(".grant-lines");
  const first = lines?.querySelector("#grant-new");
  if (first && !first.classList.contains("open")) {
    first.classList.add("open");
    first.querySelector("input:not([type=hidden]), select")?.focus();
    return;
  }
  const count = add.form?.querySelector('input[name="grants"]');
  const template = lines?.querySelector("template[data-grant-template]");
  if (!count || !template) return;
  const index = Number(count.value);
  const copy = template.content.cloneNode(true);
  numbered(copy, index);
  lines.append(copy);
  count.value = String(index + 1);
  const added = lines.lastElementChild;
  for (const list of added.querySelectorAll("[data-list]")) startList(list);
  added.querySelector("input:not([type=hidden])")?.focus();
});

// --- a list edited in the page, saved once (components/lists.html) ----------

// [data-list] holds a field per entry (data-list-entry), the last one
// for a new entry (data-list-new). Remove (data-list-remove) takes a row
// out, Add (data-list-add) or Enter in the new field makes it a row.
// Nothing is sent before the Save. In a form of its own
// (data-list-form), what the Save asks (data-list-save) shows only while
// the list differs from the one the service holds (data-list-was).
// Without this script the fields are sent as they stand.
function listOf(list) {
  const entries = list.querySelectorAll("[data-list-entry]");
  return [...entries].map((field) => field.value.trim()).filter(Boolean);
}

function listChanged(list) {
  return JSON.stringify(listOf(list)) !== JSON.stringify(JSON.parse(list.dataset.listWas || "[]"));
}

function countList(list) {
  const form = list.closest("form[data-list-form]");
  if (!form) return;
  const same = !listChanged(list);
  for (const part of form.querySelectorAll("[data-list-save]")) part.hidden = same;
  for (const button of form.querySelectorAll("button[type=submit]")) button.disabled = same;
}

function showSave(list) {
  countList(list);
  list.dispatchEvent(new Event("list-changed", { bubbles: true }));
}

function listRow(list, value) {
  const row = list.querySelector("[data-list-template]").content.firstElementChild.cloneNode(true);
  row.querySelector("[data-list-entry]").value = value;
  row.querySelector("[data-list-remove]").setAttribute("aria-label", `Remove ${value}`);
  row.querySelector("[data-list-remove]").hidden = false;
  list.querySelector("[data-list-rows]").append(row);
}

function addEntry(list) {
  const field = list.querySelector("[data-list-new]");
  const value = field.value.trim();
  if (!value) return field.focus();
  listRow(list, value);
  field.value = "";
  field.focus();
  showSave(list);
}

function startList(list) {
  for (const hidden of list.querySelectorAll("[data-list-remove], [data-list-add]")) {
    hidden.hidden = false;
  }
  for (const plain of list.querySelectorAll("[data-list-plain]")) plain.hidden = true;
  showSave(list);
}

document.addEventListener("click", (event) => {
  const list = event.target.closest?.("[data-list]");
  if (!list) return;
  if (event.target.closest("[data-list-add]")) return addEntry(list);
  const remove = event.target.closest("[data-list-remove]");
  if (!remove) return;
  remove.closest("[data-list-row]").remove();
  list.querySelector("[data-list-new]").focus();
  showSave(list);
});

document.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || !event.target.matches?.("[data-list] [data-list-entry]")) {
    return;
  }
  event.preventDefault();
  if (event.target.matches("[data-list-new]")) addEntry(event.target.closest("[data-list]"));
});

document.addEventListener("input", (event) => {
  const list = event.target.closest?.("[data-list]");
  if (list && event.target.matches("[data-list-entry]")) showSave(list);
});

function startLists() {
  for (const list of document.querySelectorAll("[data-list]")) startList(list);
}

// --- the page Settings, saved at once (pages/settings.html) -----------------

// <form data-settings> holds a field per setting ([data-setting]): a tick
// (data-kind="switch"), a number or a choice ("text"), a list ("list") or
// a tick per entry the service knows ("ticks"),
// with the field as the page made it (data-was) and at its default
// (data-default). A field that differs is marked (data-changed-mark),
// each folded group counts its own (data-group-count), and the head shows
// the count, Discard and Save (data-save-head) while anything differs.
// The steps of their own (data-own-step) wait meanwhile, and leaving the
// page asks first, but for the form's own Save and for Discard.
function settingChanged(setting) {
  if (setting.querySelector("[data-reset-tick]")?.checked) return true;
  const was = setting.dataset.was || "";
  if (setting.dataset.kind === "list") return listChanged(setting.querySelector("[data-list]"));
  if (setting.dataset.kind === "ticks") return ticked(setting) !== JSON.stringify(JSON.parse(was || "[]"));
  const field = setting.querySelector("[data-value]");
  if (setting.dataset.kind === "switch") return field.checked !== (was === "1");
  return !sameValue(field.value, was);
}

// The entries ticked, in the order of the ticks, as JSON.
function ticked(setting) {
  return JSON.stringify([...setting.querySelectorAll("[data-tick]:checked")].map((tick) => tick.value));
}

// Two texts of a field are the same value: the same text, or the same
// number, so typing "8" where "8.0" stood is no change.
function sameValue(typed, was) {
  const a = typed.trim();
  const b = was.trim();
  if (a === b) return true;
  if (a === "" || b === "") return false;
  return Number(a) === Number(b);
}

function countChanges(form) {
  let all = 0;
  for (const group of form.querySelectorAll("details.card")) {
    let here = 0;
    for (const setting of group.querySelectorAll("[data-setting]")) {
      const changed = settingChanged(setting);
      setting.querySelector("[data-changed-mark]").hidden = !changed;
      if (changed) here += 1;
    }
    const mark = group.querySelector("[data-group-count]");
    if (mark) {
      mark.textContent = `${here} changed`;
      mark.hidden = here === 0;
    }
    all += here;
  }
  form.dataset.changes = String(all);
  for (const head of document.querySelectorAll("[data-save-head]")) head.hidden = all === 0;
  for (const count of document.querySelectorAll("[data-save-count]")) {
    count.textContent = all ? `${all} change${all === 1 ? "" : "s"}` : "";
  }
  for (const step of document.querySelectorAll("[data-own-step]")) step.disabled = all > 0;
  // Beside each locked step, what it waits for.
  const waits = `Waits for your ${all} change${all === 1 ? "" : "s"}: save or discard them first.`;
  for (const note of document.querySelectorAll("[data-own-wait]")) {
    note.hidden = all === 0;
    note.textContent = all ? waits : "";
  }
}

// Reset sets the field to its default, ticks it back to its default, and
// a later change of the field takes that back.
function resetSetting(setting) {
  const value = setting.dataset.default || "";
  if (setting.dataset.kind === "list") {
    const list = setting.querySelector("[data-list]");
    for (const row of list.querySelectorAll("[data-list-row]")) row.remove();
    for (const entry of JSON.parse(value || "[]")) listRow(list, entry);
    list.querySelector("[data-list-new]").value = "";
  } else if (setting.dataset.kind === "ticks") {
    const entries = JSON.parse(value || "[]");
    for (const tick of setting.querySelectorAll("[data-tick]")) tick.checked = entries.includes(tick.value);
  } else {
    const field = setting.querySelector("[data-value]");
    if (setting.dataset.kind === "switch") field.checked = value === "1";
    else field.value = value;
  }
  setting.querySelector("[data-reset-tick]").checked = true;
}

function untick(event) {
  const setting = event.target.closest?.("[data-setting]");
  if (!setting || event.target.matches?.("[data-reset-tick]")) return;
  const tick = setting.querySelector("[data-reset-tick]");
  if (tick) tick.checked = false;
}

function startSettings() {
  const form = document.querySelector("form[data-settings]");
  if (!form) return;
  for (const plain of form.querySelectorAll("[data-reset-plain]")) plain.hidden = true;
  for (const button of form.querySelectorAll("[data-reset]")) button.hidden = false;
  const recount = () => countChanges(form);
  form.addEventListener("input", (event) => {
    untick(event);
    recount();
  });
  form.addEventListener("change", (event) => {
    untick(event);
    recount();
  });
  form.addEventListener("list-changed", (event) => {
    untick(event);
    recount();
  });
  form.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-reset]");
    if (!button) return;
    resetSetting(button.closest("[data-setting]"));
    recount();
  });
  recount();
}

// The question before the page is left with changes not saved: on the
// page Settings, and in an editor, <form data-unsaved>, with something
// typed, or shown again with what was typed, <form data-typed>. The
// form's own buttons and Discard are no leaving of that kind.
let leaving = false;
// The other form of the page that is sent although something is not
// saved, once the person said so.
let goesOn = null;

const itsOwn = "form[data-settings], form[data-discard], form[data-unsaved]";

// Another form of the page, such as Sign out or the time zone beside the
// editor of a name, asks in the page's dialog, before any other question
// and before it is sent. The browser would ask only once it was sent, and
// tells nobody the answer: the form could be sent a second time while the
// first is on its way.
document.addEventListener(
  "submit",
  (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || form.method !== "post") return;
    if (form.matches(itsOwn) || form === goesOn || !unsaved()) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const submitter = event.submitter;
    askWith("Leave without saving? What was typed on this page is lost.", {
      label: "Leave",
    }).then((yes) => {
      if (!yes) return;
      goesOn = form;
      form.requestSubmit(submitter && form.contains(submitter) ? submitter : null);
    });
  },
  true,
);

document.addEventListener("submit", (event) => {
  if (event.defaultPrevented) return;
  if (event.target.matches?.(itsOwn) || event.target === goesOn) leaving = true;
});

// Whoever types on has not left.
document.addEventListener("input", () => {
  goesOn = null;
});

window.addEventListener("pageshow", () => {
  leaving = false;
  goesOn = null;
});

// Whether a field of ``form`` holds other than the page brought, or an
// entry was taken out of a list, which leaves no field to compare.
function edited(form) {
  return (
    form.hasAttribute("data-typed") ||
    [...form.elements].some(fieldEdited) ||
    [...form.querySelectorAll("[data-list]")].some(listChanged)
  );
}

function fieldEdited(field) {
  if (field.type === "checkbox" || field.type === "radio") {
    return field.checked !== field.defaultChecked;
  }
  if (field instanceof HTMLSelectElement) {
    const options = [...field.options];
    if (field.multiple) return options.some((option) => option.selected !== option.defaultSelected);
    // A single choice the page marked none of brings its first option.
    const brought = options.filter((option) => option.defaultSelected).pop() || options[0];
    return (field.selectedOptions[0] || null) !== (brought || null);
  }
  if (field.type === "file") return field.files.length > 0;
  if (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement) {
    return field.type !== "hidden" && field.value !== field.defaultValue;
  }
  return false;
}

// Whether the page holds changes that are not saved.
function unsaved() {
  const settings = document.querySelector("form[data-settings]");
  return (
    (settings !== null && Number(settings.dataset.changes) > 0) ||
    [...document.querySelectorAll("form[data-unsaved]")].some(edited)
  );
}

window.addEventListener("beforeunload", (event) => {
  if (leaving || !unsaved()) return;
  event.preventDefault();
  event.returnValue = "";
});

// --- the groups of the page Settings ---------------------------------------

// Open all and Fold all act in the page, so what was typed stays.
document.addEventListener("click", (event) => {
  const link = event.target.closest?.("[data-open-all], [data-fold-all]");
  if (!link) return;
  event.preventDefault();
  const open = link.hasAttribute("data-open-all");
  for (const group of document.querySelectorAll("main details.card")) group.open = open;
});

// A dialog whose form came back refused opens again, the cursor in its
// first field.
function reopen() {
  const dialog = document.querySelector("dialog[data-open]");
  if (dialog instanceof HTMLDialogElement && dialog.showModal) showDialog(dialog);
}

function showDialog(dialog) {
  dialog.showModal();
  dialog.querySelector("input:not([type=hidden]):not([disabled])")?.focus();
}

// <button data-dialog="id"> opens a dialog that holds a form, e.g. one
// that asks for the password and a code. data-close inside a dialog or a
// form at a row closes it, nothing is sent.
document.addEventListener("click", (event) => {
  const opener = event.target.closest?.("[data-dialog]");
  if (opener) {
    askIn(document.getElementById(opener.dataset.dialog), opener.closest("form"));
    return;
  }
  const closer = event.target.closest?.("[data-close]");
  if (!closer) return;
  const dialog = closer.closest("dialog");
  if (dialog) {
    dialog.close();
    return;
  }
  const row = closer.closest(".row-form");
  if (row) closeRow(row);
});

// Opens ``dialog``. When it lies in the form ``form``, whose button it
// holds, as the proof of Change password does, the fields of the form
// outside it are checked first: a slip there shows before the proof is
// asked.
function askIn(dialog, form) {
  if (!(dialog instanceof HTMLDialogElement) || !dialog.showModal) return;
  if (form?.contains(dialog)) {
    for (const field of form.elements) {
      if (dialog.contains(field) || !field.willValidate) continue;
      if (!field.reportValidity()) return;
    }
  }
  showDialog(dialog);
}

// Enter in a field of a form that asks its proof in a dialog of its own
// (<form data-proof="id">) opens that dialog, as its button does. In the
// dialog Enter sends the form.
document.addEventListener("keydown", (event) => {
  const field = event.target;
  if (event.key !== "Enter" || !(field instanceof HTMLInputElement)) return;
  const form = field.form;
  if (!form?.dataset.proof || field.closest("dialog")) return;
  event.preventDefault();
  askIn(document.getElementById(form.dataset.proof), form);
});

// Closes the form at a row and gives the focus back to the button that
// opens it, so the keyboard goes on from there.
function closeRow(row) {
  row.classList.remove("open");
  const openers = [...document.querySelectorAll(`[data-toggle="${row.id}"]`)];
  for (const other of openers) other.setAttribute("aria-expanded", "false");
  openers.find((one) => one.getClientRects().length)?.focus();
}

// <input data-tick-all="name" data-batch="id"> ticks every row of a batch.
document.addEventListener("change", (event) => {
  const all = event.target;
  if (!(all instanceof HTMLInputElement) || !all.dataset.tickAll) return;
  const boxes = document.querySelectorAll(
    `input[type=checkbox][name="${all.dataset.tickAll}"][form="${all.dataset.batch}"]`,
  );
  for (const box of boxes) box.checked = all.checked;
});

// --- the bar for ticked rows (docs/mailbox-service/ui/look.md) -------------------------

// <form class="batch-bar" data-batch-one="user" data-batch-many="users">:
// its [data-batch-count] counts the ticks, the box in the head shows all,
// none or some ticked, Apply waits for a tick and a choice, and the
// question is the chosen option's data-ask, or the bar's, with {n} the
// ticked rows and {role} the role chosen, red with data-danger. The
// choice, [data-batch-choice], starts at an empty "Choose …".
function batchBoxes(bar) {
  return [...document.querySelectorAll(`input[type=checkbox][form="${bar.id}"]`)];
}

function updateBatch(bar) {
  const boxes = batchBoxes(bar);
  const ticked = boxes.filter((box) => box.checked).length;
  const count = bar.querySelector("[data-batch-count]");
  if (count) count.textContent = ticked ? `${ticked} ticked` : "None ticked";
  for (const all of document.querySelectorAll(`[data-tick-all][data-batch="${bar.id}"]`)) {
    all.checked = ticked > 0 && ticked === boxes.length;
    all.indeterminate = ticked > 0 && ticked < boxes.length;
  }
  const chosen = [...bar.querySelectorAll("select")].every(
    (select) => select.disabled || select.value !== "",
  );
  for (const button of bar.querySelectorAll('button[type="submit"]')) {
    button.disabled = ticked === 0 || !chosen;
  }
  const choice = bar.querySelector("[data-batch-choice]");
  const option = choice?.selectedOptions[0];
  const source = option?.dataset.ask ? option : bar.dataset.ask ? bar : null;
  if (!source) return;
  const noun = ticked === 1 ? bar.dataset.batchOne : bar.dataset.batchMany;
  const role = bar.querySelector('select[name="role"]')?.value || "";
  bar.dataset.confirm = source.dataset.ask
    .replace("{n}", `${ticked} ${noun}`)
    .replace("{role}", role);
  bar.toggleAttribute("data-confirm-danger", source.hasAttribute("data-danger"));
}

function startBatches() {
  for (const bar of document.querySelectorAll("form.batch-bar[data-batch-one]")) {
    const choice = bar.querySelector("[data-batch-choice]");
    if (choice && !choice.querySelector('option[value=""]')) {
      const none = new Option("Choose …", "");
      choice.prepend(none);
      choice.value = "";
    }
    updateBatch(bar);
  }
}

// <select data-show-for="key:value other"> shows only while the chooser
// holds one of the values, e.g. the role of a batch that gives one. The
// key names a select by its id, or a pair of radio buttons by their
// name. A field it hides is not sent. Without the script it always
// shows.
function chosen(key) {
  const select = document.getElementById(key);
  if (select) return select.value;
  const radio = document.querySelector(`input[type="radio"][name="${CSS.escape(key)}"]:checked`);
  return radio ? radio.value : null;
}

function showFor() {
  for (const field of document.querySelectorAll("[data-show-for]")) {
    const [key, values] = field.dataset.showFor.split(":");
    const value = chosen(key);
    if (value === null) continue;
    const shown = values.split(" ").includes(value);
    field.hidden = !shown;
    for (const input of [field, ...field.querySelectorAll("input, select")]) {
      input.disabled = !shown;
    }
  }
}

document.addEventListener("change", (event) => {
  const target = event.target;
  if (target instanceof HTMLSelectElement || (target instanceof HTMLInputElement && target.type === "radio")) {
    showFor();
  }
});

// The bar counts after showFor, which shows and hides a field of it: the
// browser calls the listeners of one event in the order they came.
document.addEventListener("change", (event) => {
  const field = event.target;
  const id = field.dataset?.batch || field.getAttribute?.("form") || field.form?.id;
  const bar = id ? document.getElementById(id) : null;
  if (bar?.matches("form.batch-bar[data-batch-one]")) updateBatch(bar);
});

// <div data-every-or-these> holds a choice of every item, the radio
// buttons with data-every, beside ticks of single items: choosing every
// item takes the ticks away, a tick chooses "only these". Without the
// script the service refuses a form that ticks items under every one.
document.addEventListener("change", (event) => {
  const field = event.target;
  const group = field.closest?.("[data-every-or-these]");
  if (!group || !(field instanceof HTMLInputElement)) return;
  if (field.type === "radio" && field.dataset.every === "1" && field.checked) {
    for (const tick of group.querySelectorAll('input[type="checkbox"]')) tick.checked = false;
  } else if (field.type === "checkbox" && field.checked) {
    const these = group.querySelector('input[type="radio"][data-every="0"]');
    if (these) these.checked = true;
  }
});

// --- copying a secret shown once -----------------------------------------------

function toast(text) {
  const box = document.getElementById("toast");
  if (!box) return;
  box.textContent = text;
  box.hidden = false;
  clearTimeout(box.dataset.timer);
  box.dataset.timer = setTimeout(() => {
    box.hidden = true;
  }, 1800);
}

function select(element) {
  const range = document.createRange();
  range.selectNodeContents(element);
  const selection = window.getSelection();
  selection.removeAllRanges();
  selection.addRange(range);
}

// The check mark in place of the button's icon for a moment. A second
// copy meanwhile starts the moment again: the icon to come back to is
// the first one, not the check mark.
function showCopied(button) {
  const use = button.querySelector("use");
  if (!use) return;
  button.dataset.icon ??= use.getAttribute("href");
  use.setAttribute("href", button.dataset.icon.replace(/#.*/, "#clipboard-check"));
  clearTimeout(button.dataset.timer);
  button.dataset.timer = setTimeout(() => use.setAttribute("href", button.dataset.icon), 1800);
}

// <button data-copy="id"> copies the text of the element with that id.
// Without the clipboard (a page not on https or localhost) the text is
// selected, to copy with the keyboard.
document.addEventListener("click", (event) => {
  const button = event.target.closest?.("[data-copy]");
  if (!button) return;
  const element = document.getElementById(button.dataset.copy);
  if (!element) return;
  const text = element.innerText.trim();
  if (!navigator.clipboard) {
    select(element);
    toast("Selected: press Ctrl+C to copy");
    return;
  }
  navigator.clipboard.writeText(text).then(
    () => {
      showCopied(button);
      toast("Copied");
    },
    () => {
      select(element);
      toast("Selected: press Ctrl+C to copy");
    },
  );
});

// --- the account menu and the folded sidebar (docs/mailbox-service/UI.md 3) ---------------------

// The menus are a <details>: they open without a script, and close here on
// a click elsewhere and on Escape. The entries of a narrow screen as well.
const MENUS = "details.account-menu, details.nav-menu";
const OPEN_MENUS = "details.account-menu[open], details.nav-menu[open]";

function closeMenus(except) {
  for (const menu of document.querySelectorAll(OPEN_MENUS)) {
    if (menu !== except) menu.open = false;
  }
}

document.addEventListener("click", (event) => {
  closeMenus(event.target.closest?.(MENUS));
});

// Folded, the sidebar shows its icons alone: each entry's word becomes its
// tooltip. The choice is kept in this browser only.
function fold(folded) {
  document.documentElement.classList.toggle("nav-folded", folded);
  const button = document.querySelector("[data-fold]");
  if (button) {
    const label = folded ? "Unfold the sidebar" : "Fold the sidebar";
    button.setAttribute("aria-expanded", String(!folded));
    button.title = label;
    button.setAttribute("aria-label", label);
  }
  for (const link of document.querySelectorAll(".nav a")) {
    if (folded) link.title = link.querySelector(".label")?.textContent || "";
    else link.removeAttribute("title");
  }
}

document.addEventListener("click", (event) => {
  if (!event.target.closest?.("[data-fold]")) return;
  const folded = !document.documentElement.classList.contains("nav-folded");
  fold(folded);
  try {
    if (folded) window.localStorage.setItem("mailbox.sidebar", "folded");
    else window.localStorage.removeItem("mailbox.sidebar");
  } catch {
    // Storage blocked: it stays folded on this page only.
  }
});

if (document.documentElement.classList.contains("nav-folded")) fold(true);

// --- a search in the page (docs/mailbox-service/ui/pages.md 4.5) ------------------

// A search field with data-narrow names the rows it narrows. As it is
// typed, a row stays when its text holds what is typed, case ignored: the
// parts marked data-narrow-text, or all of it. Where a row, the <dd> of a
// <dt> or the heading of a card holds data-narrow-words, it looks in
// those words alone, the words the service searches. A <dt> is one row with its
// <dd>. A folding card whose heading holds the text keeps every row, a
// card without a row left is hidden, one with a row left opens. Nothing
// is loaded, so what was typed elsewhere stays. The search button loads
// only where the page came with a search or another filter changed: a
// link, and the page without the script, search as before.
function narrowText(row) {
  const words = (row.tagName === "DT" ? row.nextElementSibling : row)?.dataset.narrowWords;
  if (words !== undefined) return words;
  const parts = row.tagName === "DT" ? [row, row.nextElementSibling] : [row];
  return parts
    .map((part) => {
      const marked = [...(part?.querySelectorAll("[data-narrow-text]") || [])];
      return (marked.length ? marked : [part]).map((one) => one?.textContent || "").join(" ");
    })
    .join(" ")
    .toLowerCase();
}

function narrow(field) {
  const wanted = field.value.trim().toLowerCase();
  const cards = new Map();
  let left = 0;
  for (const row of document.querySelectorAll(field.dataset.narrow)) {
    const card = row.closest("details.card");
    const summary = card?.querySelector(":scope > summary");
    const heading = summary?.dataset.narrowWords ?? (summary?.textContent.toLowerCase() || "");
    const keep = !wanted || heading.includes(wanted) || narrowText(row).includes(wanted);
    row.hidden = !keep;
    if (row.tagName === "DT" && row.nextElementSibling) row.nextElementSibling.hidden = !keep;
    if (keep) left += 1;
    if (card) cards.set(card, cards.get(card) || keep);
  }
  for (const [card, kept] of cards) {
    card.hidden = !kept;
    if (wanted && kept) card.open = true;
  }
  for (const none of document.querySelectorAll("[data-narrow-none]")) none.hidden = left > 0;
}

function narrowAll() {
  for (const field of document.querySelectorAll("[data-narrow]")) {
    if (field.value.trim()) narrow(field);
  }
}

document.addEventListener("input", (event) => {
  if (event.target.matches?.("[data-narrow]")) narrow(event.target);
});

document.addEventListener("submit", (event) => {
  const field = event.target.querySelector?.("[data-narrow]");
  if (!field || field.defaultValue.trim()) return;
  if ([...event.target.elements].some((other) => other !== field && fieldEdited(other))) return;
  event.preventDefault();
  narrow(field);
});

// A table that reloaded itself is narrowed again.
document.addEventListener("htmx:after:settle", narrowAll);

// --- tables wider than their card (docs/mailbox-service/ui/look.md) ----------

// A table that scrolls sideways: the keyboard reaches it and scrolls it,
// a screen reader hears it by the heading of its card or page, and while
// more of it lies to the right it has the class "more", a shadow at the
// edge. Without the script the browser scrolls it alone.
function scroller(block) {
  const wide = block.scrollWidth > block.clientWidth + 1;
  if (wide && !block.hasAttribute("tabindex")) {
    const heading = block.closest(".card")?.querySelector("h2") || document.querySelector("h1");
    block.tabIndex = 0;
    block.setAttribute("role", "region");
    block.setAttribute("aria-label", `${heading?.textContent.trim() || "Table"}, scrolls sideways`);
  } else if (!wide && block.hasAttribute("tabindex")) {
    for (const name of ["tabindex", "role", "aria-label"]) block.removeAttribute(name);
  }
  block.classList.toggle("more", wide && block.scrollLeft + block.clientWidth < block.scrollWidth - 1);
}

function scrollers() {
  for (const block of document.querySelectorAll(".table-scroll")) scroller(block);
}

document.addEventListener("scroll", (event) => {
  if (event.target.classList?.contains("table-scroll")) scroller(event.target);
}, true);
window.addEventListener("resize", scrollers);
document.addEventListener("htmx:after:settle", scrollers);
// --- parts that reload themselves (docs/mailbox-service/ui/pages.md 5) -----------------

// A part with data-reload asks htmx for its state every 30 seconds. While
// the tab is hidden it does not ask. When the tab shows again each part
// asks at once, through its trigger "reload". It keeps the place of the
// person: while the focus is inside it does not ask, and a table in it
// that was scrolled sideways stands where it stood.
const scrolledParts = new Map();

document.addEventListener("htmx:before:request", (event) => {
  const source = event.target;
  if (!(source instanceof Element) || !source.hasAttribute("data-reload")) return;
  if (document.hidden || source.contains(document.activeElement)) {
    event.preventDefault();
    return;
  }
  const places = [...source.querySelectorAll(".table-scroll")].map((block) => block.scrollLeft);
  if (source.id) scrolledParts.set(source.id, { source, places });
});

document.addEventListener("htmx:after:settle", () => {
  for (const [id, { source, places }] of scrolledParts) {
    const part = document.getElementById(id);
    if (!part || part === source) continue;
    part.querySelectorAll(".table-scroll").forEach((block, i) => {
      if (places[i]) block.scrollLeft = places[i];
    });
    scrolledParts.delete(id);
  }
});

document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  for (const part of document.querySelectorAll("[data-reload]")) {
    part.dispatchEvent(new Event("reload"));
  }
});

// --- keys ------------------------------------------------------------------------

// Escape closes an open menu, or the form at a row the focus is in. The
// dialog closes by itself.
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const open = document.querySelector(OPEN_MENUS);
  if (open) {
    open.open = false;
    open.querySelector("summary")?.focus();
    return;
  }
  const row = event.target.closest?.(".row-form.open");
  if (row && !event.target.closest("dialog")) closeRow(row);
});

// A menu closes when the keyboard leaves it. A click elsewhere closes it
// as well, above; focus that goes nowhere, as a click on a word in it,
// leaves it open.
document.addEventListener("focusout", (event) => {
  const menu = event.target.closest?.(OPEN_MENUS);
  const next = event.relatedTarget;
  if (menu && next instanceof Element && !menu.contains(next)) menu.open = false;
});

// "/" puts the cursor in the search field of the page, as many sites do.
document.addEventListener("keydown", (event) => {
  if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
  const here = document.activeElement;
  if (here && (here.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(here.tagName))) {
    return;
  }
  const search = document.querySelector("form[role=search] input:not([type=hidden])");
  if (!search) return;
  event.preventDefault();
  search.focus();
  search.select();
});

// --- the start of a page -------------------------------------------------------

// Every script tag of a page has ``defer``: the page is read when this
// runs. The lists come before Settings, whose count reads them, and
// showFor before the batch bars, which count the fields shown.
startLists();
startSettings();
showFor();
startBatches();
reopen();
narrowAll();
scrollers();

// Back from the page that followed, some browsers put back what was typed,
// after the scripts ran and with no event of a field. What the script
// made of the fields is worked out again, nothing is taken as typed.
window.addEventListener("pageshow", () => {
  for (const list of document.querySelectorAll("[data-list]")) countList(list);
  const settings = document.querySelector("form[data-settings]");
  if (settings) countChanges(settings);
  showFor();
  for (const bar of document.querySelectorAll("form.batch-bar[data-batch-one]")) updateBatch(bar);
  narrowAll();
});
