"use strict";
// Every value from the server is written with textContent, never innerHTML,
// so a malicious reason or name can't run as script (XSS defense).

const API = "/api/v1";
let token = sessionStorage.getItem("token");

const $ = (id) => document.getElementById(id);
function show(id, visible) { $(id).hidden = !visible; }

function showMessage(text) {
  $("message").textContent = text;
  show("message", Boolean(text));
}
function showNotice(text) {
  $("notice").textContent = text;
  show("notice", Boolean(text));
}

async function api(path, options = {}) {
  const headers = Object.assign({}, options.headers);
  if (token) headers["Authorization"] = "Bearer " + token;
  if (options.body) headers["Content-Type"] = "application/json";
  return fetch(API + path, Object.assign({}, options, { headers }));
}

async function apiJson(path, options) {
  const res = await api(path, options);
  let data = null;
  try { data = await res.json(); } catch (e) { /* no JSON body */ }
  if (!res.ok) {
    if (res.status === 401 && token) { clearSession(); }
    throw new Error((data && data.error) || "Request failed (" + res.status + ")");
  }
  return data;
}

function clearSession() {
  token = null;
  sessionStorage.removeItem("token");
  ["studentView", "staffView", "adminView", "who"].forEach((id) => show(id, false));
  show("loginView", true);
  $("slipImg").hidden = true;
  showNotice("");
}

// Build a table row from plain text values (textContent only).
function addRow(body, values, classes = {}) {
  const tr = document.createElement("tr");
  values.forEach((text, i) => {
    const td = document.createElement("td");
    td.textContent = text === null || text === undefined ? "" : String(text);
    if (classes[i]) td.className = classes[i];
    tr.appendChild(td);
  });
  body.appendChild(tr);
}

// ---------- student ----------

function renderStudent(result) {
  $("overall").textContent = result.overall;
  $("overall").className = "badge " + result.overall;
  const body = $("officeRows");
  body.replaceChildren();
  for (const o of result.offices) {
    addRow(body, [o.office.replace("_", " "), o.status, o.reason], { 1: o.status });
  }
  $("slipBtn").disabled = result.overall !== "CLEARED";
  $("slipBtn").title = result.overall === "CLEARED" ? "" : "Available when every office is CLEARED";
  show("studentView", true);
}

// ---------- staff ----------

async function loadHolds() {
  const data = await apiJson("/holds");
  const body = $("holdRows");
  body.replaceChildren();
  for (const h of data.holds) {
    addRow(body, [h.student_id, h.first_name + " " + h.last_name, h.office.replace("_", " "), h.reason]);
  }
  if (data.holds.length === 0) addRow(body, ["No holds", "", "", ""]);
}

// ---------- admin ----------

async function loadAudit() {
  const data = await apiJson("/audit?limit=100");
  const body = $("auditRows");
  body.replaceChildren();
  for (const e of data.entries) {
    addRow(body, [e.at, e.actor + " (" + e.actor_role + ")", e.student_id,
                  e.office.replace("_", " "), (e.old_status || "none") + " -> " + e.new_status, e.reason]);
  }
  if (data.entries.length === 0) addRow(body, ["No changes recorded yet", "", "", "", "", ""]);
}

async function downloadReport(format) {
  const office = $("reportOffice").value;
  const query = "?format=" + encodeURIComponent(format) + (office ? "&office=" + encodeURIComponent(office) : "");
  const res = await api("/report" + query);
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new Error((data && data.error) || "Could not download report");
  }
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = "holds." + format;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// ---------- home ----------

async function showHome() {
  const me = await apiJson("/me");
  $("whoText").textContent = me.username + " (" + me.role + ")";
  show("who", true);
  show("loginView", false);
  ["studentView", "staffView", "adminView"].forEach((id) => show(id, false));

  if (me.role === "student") {
    renderStudent(await apiJson("/clearance/" + encodeURIComponent(me.student_id)));
    return;
  }

  $("staffTitle").textContent = me.role === "admin" ? "Admin" : "Staff (" + me.office.replace("_", " ") + ")";
  if (me.role === "staff") {
    // staff can only change their own office, so lock the selector to it
    $("signOffice").value = me.office;
    $("signOffice").disabled = true;
  } else {
    $("signOffice").disabled = false;
    $("signOffice").selectedIndex = 0;
  }
  show("staffView", true);
  await loadHolds();
  if (me.role === "admin") {
    show("adminView", true);
    await loadAudit();
  }
}

// ---------- events ----------

$("loginForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  showMessage("");
  try {
    const data = await apiJson("/login", {
      method: "POST",
      body: JSON.stringify({ username: $("username").value, password: $("password").value }),
    });
    token = data.token;
    sessionStorage.setItem("token", token);
    $("password").value = "";
    await showHome();
  } catch (err) {
    showMessage(err.message);
  }
});

$("logoutBtn").addEventListener("click", async () => {
  try { await api("/logout", { method: "POST" }); } catch (e) { /* ignore */ }
  clearSession();
  showMessage("");
});

$("slipBtn").addEventListener("click", async () => {
  showMessage("");
  try {
    const me = await apiJson("/me");
    const res = await api("/slip/" + encodeURIComponent(me.student_id) + "?format=png");
    if (!res.ok) {
      const data = await res.json().catch(() => null);
      throw new Error((data && data.error) || "Could not get slip");
    }
    $("slipImg").src = URL.createObjectURL(await res.blob());
    show("slipImg", true);
  } catch (err) {
    showMessage(err.message);
  }
});

$("refreshHolds").addEventListener("click", () => {
  showMessage("");
  loadHolds().catch((err) => showMessage(err.message));
});

$("refreshAudit").addEventListener("click", () => {
  showMessage("");
  loadAudit().catch((err) => showMessage(err.message));
});

$("signForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  showMessage("");
  showNotice("");
  try {
    const student = $("signStudent").value.trim();
    const office = $("signOffice").value;
    const data = await apiJson(
      "/clearance/" + encodeURIComponent(student) + "/" + encodeURIComponent(office),
      { method: "POST",
        body: JSON.stringify({ status: $("signStatus").value, reason: $("signReason").value }) });
    showNotice("Saved: " + data.student_id + " " + data.office.replace("_", " ") + " is now " + data.new_status);
    $("signReason").value = "";
    await loadHolds();
    if (!$("adminView").hidden) await loadAudit();
  } catch (err) {
    showMessage(err.message);
  }
});

$("verifyForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  showMessage("");
  showNotice("");
  try {
    const data = await apiJson("/slip/verify", {
      method: "POST", body: JSON.stringify({ token: $("verifyToken").value.trim() }) });
    showNotice(data.valid
      ? "VALID slip: " + data.student + " (" + data.student_id + ")"
      : "NOT valid: " + data.reason);
  } catch (err) {
    showMessage(err.message);
  }
});

document.querySelectorAll(".dl").forEach((btn) => {
  btn.addEventListener("click", () => {
    showMessage("");
    downloadReport(btn.dataset.format).catch((err) => showMessage(err.message));
  });
});

if (token) {
  showHome().catch(() => clearSession());
}
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => { /* app works without it */ });
}