"use strict";
// Every value from the server is written with textContent, never innerHTML,
// so a malicious reason or name can't run as script (XSS defense).

const API = "/api/v1";
const TABS = ["holds", "lookup", "update", "verify", "reports", "audit"];

let token = sessionStorage.getItem("token");
let me = null;
let noticeTimer = null;
let slipUrl = null;
let scanStream = null;
let scanning = false;
let jsqrLoading = null;

const $ = (id) => document.getElementById(id);
// toggleAttribute works on SVG elements too (the .hidden property does not).
const show = (id, visible) => { $(id).toggleAttribute("hidden", !visible); };

function officeLabel(office) {
  const text = String(office).replace("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function statusClass(status) { return status === "CLEARED" ? "CLEARED" : "HOLD"; }

function showMessage(text) {
  $("message").textContent = text;
  show("message", Boolean(text));
}

function showNotice(text) {
  clearTimeout(noticeTimer);
  $("notice").textContent = text;
  show("notice", Boolean(text));
  if (text) noticeTimer = setTimeout(() => show("notice", false), 8000);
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

function resetSlip() {
  show("heroQr", false);
  show("codeRow", false);
  $("slipCode").value = "";
  if (slipUrl) { URL.revokeObjectURL(slipUrl); slipUrl = null; }
}

function clearSession() {
  stopScan();
  token = null;
  me = null;
  sessionStorage.removeItem("token");
  ["studentView", "staffView", "who"].forEach((id) => show(id, false));
  show("loginView", true);
  resetSlip();
  show("verifyResult", false);
  $("lookupResult").replaceChildren();
  $("verifyToken").value = "";
  showNotice("");
}

// A little confetti for the "cleared" moments. Skipped when the user prefers less motion.
function celebrate(container) {
  container.replaceChildren();
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  for (let i = 0; i < 52; i++) {
    const piece = el("span", "piece c" + (i % 5));
    piece.style.setProperty("--x", (Math.random() * 100).toFixed(1) + "%");
    piece.style.setProperty("--dx", ((Math.random() - 0.5) * 200).toFixed(0) + "px");
    piece.style.setProperty("--rot", (Math.random() * 720).toFixed(0) + "deg");
    piece.style.setProperty("--delay", (Math.random() * 0.5).toFixed(2) + "s");
    piece.style.setProperty("--dur", (1.8 + Math.random() * 1.4).toFixed(2) + "s");
    container.appendChild(piece);
  }
  setTimeout(() => container.replaceChildren(), 4500);
}

function addRow(body, values) {
  const tr = document.createElement("tr");
  for (const value of values) {
    tr.appendChild(el("td", "", value === null || value === undefined ? "" : String(value)));
  }
  body.appendChild(tr);
  return tr;
}

function buildOfficeCards(container, offices, forStudent) {
  container.replaceChildren();
  offices.forEach((o, i) => {
    const card = el("div", "office-card " + (o.status === "CLEARED" ? "ok" : "hold"));
    card.style.setProperty("--i", String(i));
    const head = el("div", "office-head");
    head.appendChild(el("strong", "", officeLabel(o.office)));
    head.appendChild(el("span", "pill " + statusClass(o.status), o.status));
    card.appendChild(head);
    card.appendChild(el("p", "reason", o.reason));
    if (forStudent && o.status !== "CLEARED") {
      card.appendChild(el("p", "action", "Settle this with the " + officeLabel(o.office) + " office."));
    }
    container.appendChild(card);
  });
}

// ---------- student ----------

function renderStudent(result) {
  const cleared = result.overall === "CLEARED";
  const offices = result.offices;
  const holds = offices.filter((o) => o.status !== "CLEARED").length;

  $("hero").className = "hero " + (cleared ? "win" : "alert");
  show("heroOk", cleared);
  show("heroHold", !cleared);
  $("heroName").textContent = result.name;
  $("heroId").textContent = result.student_id;
  $("heroTitle").textContent = cleared
    ? "You are fully cleared!"
    : (holds === 1 ? "1 office still has a hold" : holds + " offices still have a hold");
  $("heroSub").textContent = cleared
    ? "Every office has signed off. Your QR slip is on this card."
    : "Go to each office marked HOLD and settle the reason shown. Refresh this page after the office releases the hold.";

  const progress = $("progress");
  progress.replaceChildren();
  offices.forEach((o, i) => {
    const seg = el("div", "seg " + (o.status === "CLEARED" ? "ok" : "hold"));
    seg.style.setProperty("--i", String(i));
    progress.appendChild(seg);
  });
  $("progressText").textContent = (offices.length - holds) + " of " + offices.length + " offices cleared";

  buildOfficeCards($("officeCards"), offices, true);

  resetSlip();
  $("slipHint").textContent = cleared ? "" : "The QR slip and its code unlock when every office is CLEARED.";
  show("studentView", true);
  if (cleared) {
    celebrate($("confetti"));
    loadPass();
  }
}

// When a student is cleared, the QR slip appears on the card automatically.
async function loadPass() {
  try {
    const sid = encodeURIComponent(me.student_id);
    const res = await api("/slip/" + sid + "?format=png");
    if (!res.ok) {
      const data = await res.json().catch(() => null);
      throw new Error((data && data.error) || "Could not get your slip");
    }
    const blob = await res.blob();
    const info = await apiJson("/slip/" + sid);
    if (!me) return;                      // logged out while loading
    if (slipUrl) URL.revokeObjectURL(slipUrl);
    slipUrl = URL.createObjectURL(blob);
    $("slipImg").src = slipUrl;
    $("slipCode").value = info.token;
    $("hero").classList.add("has-qr");
    show("heroQr", true);
    show("codeRow", true);
  } catch (err) {
    showMessage(err.message);
  }
}

async function copySlipCode() {
  try {
    await navigator.clipboard.writeText($("slipCode").value);
    showNotice("Slip code copied. Staff can paste it into Verify slip.");
  } catch (e) {
    $("slipCode").select();
    showNotice("Code selected. Press Ctrl+C to copy it.");
  }
}

// ---------- camera scanner (staff) ----------

// jsQR is a small local file (hub/static/jsQR.js). It loads only when staff press Scan.
function loadJsQr() {
  if (window.jsQR) return Promise.resolve();
  if (jsqrLoading) return jsqrLoading;
  jsqrLoading = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "/static/jsQR.js";
    script.onload = () => resolve();
    script.onerror = () => {
      jsqrLoading = null;
      reject(new Error("Camera scanning needs the file hub/static/jsQR.js. Paste the slip code for now."));
    };
    document.head.appendChild(script);
  });
  return jsqrLoading;
}

function stopScan() {
  scanning = false;
  if (scanStream) scanStream.getTracks().forEach((t) => t.stop());
  scanStream = null;
  $("scanVideo").srcObject = null;
  show("scanner", false);
}

function onScanned(text) {
  scanning = false;
  $("scanner").classList.add("hit");
  $("scanHelp").textContent = "Code read. Checking it now...";
  $("verifyToken").value = text.trim();
  setTimeout(() => {
    stopScan();
    $("verifyForm").requestSubmit();
  }, 400);
}

async function startScan() {
  showMessage("");
  showNotice("");
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showMessage("This browser cannot open the camera. Paste the slip code instead.");
    return;
  }
  try {
    await loadJsQr();
    scanStream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: "environment" } }, audio: false });
  } catch (err) {
    showMessage(err && err.name === "NotAllowedError"
      ? "The camera is blocked. Allow camera access in the address bar, or paste the slip code."
      : (err && err.message) || "Could not open the camera.");
    return;
  }
  const video = $("scanVideo");
  video.srcObject = scanStream;
  try { await video.play(); } catch (e) { /* autoplay can fail; the stream still works */ }
  $("scanner").classList.remove("hit");
  $("scanHelp").textContent = "Hold the QR code inside the frame.";
  show("scanner", true);
  show("verifyResult", false);
  scanning = true;

  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  const tick = () => {
    if (!scanning) return;
    if (video.readyState === video.HAVE_ENOUGH_DATA && video.videoWidth) {
      const scale = Math.min(1, 640 / video.videoWidth);
      canvas.width = Math.round(video.videoWidth * scale);
      canvas.height = Math.round(video.videoHeight * scale);
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      const frame = ctx.getImageData(0, 0, canvas.width, canvas.height);
      const found = window.jsQR(frame.data, frame.width, frame.height, { inversionAttempts: "dontInvert" });
      if (found && found.data) { onScanned(found.data); return; }
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

// ---------- staff and admin ----------

function setTab(name) {
  if (name !== "verify") stopScan();
  TABS.forEach((t) => { $("panel-" + t).hidden = t !== name; });
  document.querySelectorAll("#tabs button").forEach((b) => {
    b.setAttribute("aria-selected", String(b.dataset.tab === name));
  });
  if (name === "holds") loadHolds().catch((err) => showMessage(err.message));
  if (name === "audit") loadAudit().catch((err) => showMessage(err.message));
  if (name === "verify") $("verifyToken").focus();
  if (name === "lookup") $("lookupId").focus();
}

function pickStudent(studentId, office) {
  showMessage("");
  $("signStudent").value = studentId;
  if (me.role === "admin") $("signOffice").value = office;
  $("signStatus").value = "CLEARED";
  setTab("update");
  $("signReason").focus();
  showNotice("Student " + studentId + " selected. Write a reason and press Save to release the hold.");
}

async function loadHolds() {
  const data = await apiJson("/holds");
  const body = $("holdRows");
  body.replaceChildren();
  for (const h of data.holds) {
    const tr = addRow(body, [h.student_id, h.first_name + " " + h.last_name, officeLabel(h.office), h.reason]);
    tr.className = "clickable";
    tr.tabIndex = 0;
    const choose = () => pickStudent(h.student_id, h.office);
    tr.addEventListener("click", choose);
    tr.addEventListener("keydown", (ev) => { if (ev.key === "Enter") choose(); });
  }
  if (data.holds.length === 0) addRow(body, ["No holds. Every student is cleared here.", "", "", ""]);
  $("holdCount").textContent = data.holds.length + (data.holds.length === 1 ? " student on hold" : " students on hold");
}

async function loadAudit() {
  const data = await apiJson("/audit?limit=100");
  const body = $("auditRows");
  body.replaceChildren();
  for (const e of data.entries) {
    addRow(body, [e.at, e.actor + " (" + e.actor_role + ")", e.student_id, officeLabel(e.office),
                  (e.old_status || "none") + " to " + e.new_status, e.reason]);
  }
  if (data.entries.length === 0) addRow(body, ["No changes recorded yet", "", "", "", "", ""]);
}

async function downloadReport(format) {
  const office = $("reportOffice").value;
  let query = "?format=" + encodeURIComponent(format);
  if (office) query += "&office=" + encodeURIComponent(office);
  if ($("maskIds").checked) query += "&masked=1";
  const res = await api("/report" + query);
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new Error((data && data.error) || "Could not download the report");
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

function showVerifyResult(ok, title, detail) {
  const box = $("verifyResult");
  box.hidden = true;           // hide first so the animation plays again
  box.className = "result " + (ok ? "win" : "fail");
  show("resOk", ok);
  show("resBad", !ok);
  $("resTitle").textContent = title;
  $("resDetail").textContent = detail;
  box.hidden = false;
  if (ok) celebrate($("verifyConfetti")); else $("verifyConfetti").replaceChildren();
}

// ---------- home ----------

async function showHome() {
  me = await apiJson("/me");
  const roleText = me.role === "student" ? "Student"
    : me.role === "admin" ? "Administrator" : officeLabel(me.office) + " staff";
  $("whoText").textContent = me.username + " (" + roleText + ")";
  show("who", true);
  show("loginView", false);
  show("studentView", false);
  show("staffView", false);

  if (me.role === "student") {
    renderStudent(await apiJson("/clearance/" + encodeURIComponent(me.student_id)));
    return;
  }

  const admin = me.role === "admin";
  $("staffTitle").textContent = admin ? "Administrator" : officeLabel(me.office) + " office";
  $("staffIntro").textContent = admin
    ? "You can see every office, update any office, and open reports and the audit log. Pick a tab to start."
    : "You can see and update the " + officeLabel(me.office) + " office only. Pick a tab to start.";
  document.querySelectorAll("#tabs [data-admin]").forEach((b) => { b.hidden = !admin; });
  $("holdScope").textContent = admin ? "all offices" : officeLabel(me.office);

  if (admin) {
    $("signOffice").disabled = false;
    $("signOffice").selectedIndex = 0;
    $("officeNote").textContent = "Choose which office to update.";
  } else {
    // staff can only change their own office, so lock the selector to it
    $("signOffice").value = me.office;
    $("signOffice").disabled = true;
    $("officeNote").textContent = "Locked to your office. You cannot change other offices.";
  }
  show("staffView", true);
  setTab("holds");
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

$("copyBtn").addEventListener("click", copySlipCode);
$("scanBtn").addEventListener("click", startScan);
$("scanStop").addEventListener("click", stopScan);

$("tabs").addEventListener("click", (ev) => {
  const button = ev.target.closest("button[data-tab]");
  if (button) { showMessage(""); setTab(button.dataset.tab); }
});

$("refreshHolds").addEventListener("click", () => {
  showMessage("");
  loadHolds().catch((err) => showMessage(err.message));
});

$("refreshAudit").addEventListener("click", () => {
  showMessage("");
  loadAudit().catch((err) => showMessage(err.message));
});

$("lookupForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  showMessage("");
  const box = $("lookupResult");
  box.replaceChildren();
  try {
    const r = await apiJson("/clearance/" + encodeURIComponent($("lookupId").value.trim()));
    const head = el("div", "lookup-head");
    head.appendChild(el("strong", "", r.name));
    head.appendChild(el("span", "sid", r.student_id));
    head.appendChild(el("span", "pill " + statusClass(r.overall), "Overall: " + r.overall));
    const grid = el("div", "grid");
    buildOfficeCards(grid, r.offices, false);
    box.appendChild(head);
    box.appendChild(grid);
  } catch (err) {
    showMessage(err.message);
  }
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
    showNotice("Saved. " + data.student_id + " is now " + data.new_status + " in " + officeLabel(data.office) + ".");
    $("signStudent").value = "";
    $("signReason").value = "";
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
    if (data.valid) {
      showVerifyResult(true, "Valid slip: " + data.student,
        "Student ID " + data.student_id + ". Cleared in every office right now.");
    } else {
      showVerifyResult(false, "Not valid", "Reason: " + data.reason + ". Ask the student to check their clearance page.");
    }
  } catch (err) {
    showVerifyResult(false, "Slip rejected", err.message + ". Do not accept this slip.");
  }
  $("verifyToken").select();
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