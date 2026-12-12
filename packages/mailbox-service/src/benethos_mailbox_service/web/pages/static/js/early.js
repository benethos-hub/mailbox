// Runs before the page is drawn. It marks that the script runs, so the
// forms at a row fold until opened (without it they show at once), and
// keeps a folded sidebar folded on every page. The fold is the viewer's
// own choice, kept in this browser: nothing breaks without it. It also
// names the browser's time zone to the server in a cookie, for the times
// of the next page: without it they are in UTC.
"use strict";

document.documentElement.classList.add("js");
try {
  if (window.localStorage.getItem("mailbox.sidebar") === "folded") {
    document.documentElement.classList.add("nav-folded");
  }
} catch {
  // Storage blocked: the sidebar stays open.
}

try {
  // A name of the zone data holds letters, digits and _ / + - alone, as
  // a cookie may carry them without encoding.
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const kept = document.cookie.split("; ").find((c) => c.startsWith("mailbox_ui_zone="));
  if (/^[A-Za-z0-9_/+-]{1,64}$/.test(zone || "") && kept !== "mailbox_ui_zone=" + zone) {
    const secure = window.location.protocol === "https:" ? "; Secure" : "";
    document.cookie =
      "mailbox_ui_zone=" + zone + "; Path=/ui; Max-Age=31536000; SameSite=Lax" + secure;
  }
} catch {
  // No zone or no cookie: the times stay in UTC.
}
