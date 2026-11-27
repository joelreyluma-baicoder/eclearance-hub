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
  ["studentView", "otherView", "who"].forEach((id) => show(id, false));
  show("loginView", true);
  $("slipImg").hidden = true;
}

function renderStudent(me, result) {
  $("overall").textContent = result.overall;
  $("overall").className = "badge " + result.overall;
  const body = $("officeRows");
  body.replaceChildren();
  for (const o of result.offices) {
    const tr = document.createElement("tr");
    const status = document.createElement("td");
    status.textContent = o.status;
    status.className = o.status;
    for (const text of [o.office.replace("_", " ")]) {
      const td = document.createElement("td");
      td.textContent = text;
      tr.appendChild(td);
    }
    tr.appendChild(status);
    const reason = document.createElement("td");
    reason.textContent = o.reason;
    tr.appendChild(reason);
    body.appendChild(tr);
  }
  $("slipBtn").disabled = result.overall !== "CLEARED";
  $("slipBtn").title = result.overall === "CLEARED" ? "" : "Available when every office is CLEARED";
  show("studentView", true);
}

async function showHome() {
  const me = await apiJson("/me");
  $("whoText").textContent = me.username + " (" + me.role + ")";
  show("who", true);
  show("loginView", false);
  show("studentView", false);
  show("otherView", false);
  if (me.role === "student") {
    renderStudent(me, await apiJson("/clearance/" + encodeURIComponent(me.student_id)));
  } else {
    $("otherTitle").textContent = me.role === "admin" ? "Admin" : "Staff (" + me.office + ")";
    show("otherView", true);
  }
}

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

if (token) {
  showHome().catch(() => clearSession());
}