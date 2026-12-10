/* Attendify scanner module
   - USB reader over Web Serial (Chrome / Edge, open the site via http://127.0.0.1:3000)
   - Online scanning with an automatic OFFLINE queue (stored in this browser)
   - Every queued scan keeps the class_id that was active when the card was tapped
   - Card capture dialog used to assign an RFID UID to a student (USB / Wi-Fi / keyboard)
   Loaded AFTER app.js; uses $, api, esc, me, classes, activeClass from app.js at call time. */

const Q_KEY = "attendify.queue.v1";
const FAIL_KEY = "attendify.failed.v1";
const ROSTER_KEY = "attendify.roster.";

const store = {
  get(k, def) { try { const v = JSON.parse(localStorage.getItem(k)); return v ?? def; } catch { return def; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* storage full/blocked */ } },
};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const cleanUid = v => String(v || "").toUpperCase().replace(/[^0-9A-F]/g, "");
const rand = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2));
const pad = n => String(n).padStart(2, "0");
const localStamp = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;

function badge(status) {
  const s = String(status || "absent");
  return `<span class="badge ${esc(s)}">${esc(s.replace("_", " "))}</span>`;
}

/* ---------- toast ---------- */
function toast(message, kind = "info") {
  let box = document.getElementById("toasts");
  if (!box) { box = document.createElement("div"); box.id = "toasts"; document.body.appendChild(box); }
  const t = document.createElement("div");
  t.className = `toast ${kind}`; t.textContent = message; box.appendChild(t);
  setTimeout(() => { t.classList.add("leave"); setTimeout(() => t.remove(), 300); }, 3500);
}

/* ---------- offline queue (browser) ---------- */
const queue = {
  all: () => store.get(Q_KEY, []),
  mine: () => (me ? queue.all().filter(i => i.user_id === me.id) : []),
  save(q) { store.set(Q_KEY, q); updateChip(); },
  add(item) { const q = queue.all(); if (!q.some(i => i.event_id === item.event_id)) { q.push(item); queue.save(q); } },
  remove(id) { queue.save(queue.all().filter(i => i.event_id !== id)); },
};
const failed = {
  all: () => store.get(FAIL_KEY, []),
  add(item) { store.set(FAIL_KEY, [item, ...failed.all()].slice(0, 30)); },
  clear() { store.set(FAIL_KEY, []); },
};

/* ---------- roster cache (lets us name the student while offline) ---------- */
async function cacheRoster(cid) {
  if (!cid) return;
  try { store.set(ROSTER_KEY + cid, (await api(`/classes/${cid}/students`)).students); } catch { /* offline: keep old cache */ }
}
const rosterFind = (cid, uid) => store.get(ROSTER_KEY + cid, []).find(s => cleanUid(s.rfid_uid) === uid);
const rosterKnown = cid => store.get(ROSTER_KEY + cid, null) !== null;

/* ---------- server calls ---------- */
let serverOnline = true;
let deviceStatus = { registered: false, online: false, device_name: null, last_seen_at: null };
async function postScan(item) {
  let r;
  try {
    r = await fetch("/api/attendance/manual-scan", {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ uid: item.uid, class_id: item.class_id, timestamp: item.timestamp, event_id: item.event_id, source: item.source }),
    });
  } catch {
    serverOnline = false; updateChip();
    const e = new Error("Server unreachable"); e.retryable = true; throw e;
  }
  serverOnline = true;
  const data = await r.json().catch(() => ({}));
  if (r.ok) return data;
  const e = new Error(data.error || `Server error ${r.status}`);
  e.status = r.status; e.retryable = r.status === 401 || r.status === 408 || r.status >= 500;
  throw e;
}

async function pingServer() {
  try { const r = await fetch("/api/health", { cache: "no-store" }); serverOnline = r.ok; } catch { serverOnline = false; }
  updateChip();
}
async function refreshDeviceStatus(){
  if(!me || me.role==="student") return;
  try{const d=await api("/device/status");deviceStatus=d;}catch{deviceStatus={registered:false,online:false,device_name:null,last_seen_at:null};}
  updateChip();
}

let syncing = false;
async function syncQueue() {
  if (syncing || !me) return { sent: 0, rejected: 0, remaining: queue.mine().length };
  syncing = true; let sent = 0, rejected = 0;
  try {
    for (const item of queue.mine()) {
      try { await postScan({ ...item, source: "offline" }); queue.remove(item.event_id); sent++; }
      catch (e) {
        if (e.retryable) break;                       // offline / logged out: try again later
        queue.remove(item.event_id); failed.add({ ...item, error: e.message }); rejected++;
      }
    }
  } finally { syncing = false; updateChip(); }
  if (sent) toast(`Synced ${sent} offline scan${sent > 1 ? "s" : ""}.`, "success");
  if (rejected) toast(`${rejected} queued scan${rejected > 1 ? "s were" : " was"} rejected by the server.`, "error");
  if (typeof onQueueChanged === "function") onQueueChanged();
  return { sent, rejected, remaining: queue.mine().length };
}

/* ---------- scan handling ---------- */
const scanLog = [];            // this session's scans (newest first)
let lastScan = null;           // for the big status card

function feedbackFor(result) {
  if (result.kind === "error") return result.unreg ? "unreg" : "error";
  if (result.kind === "offline") return "offline";
  if (result.status === "excused") return "excused";
  if (result.duplicate) return "dup";
  return result.status === "late" ? "late" : result.status === "absent" ? "absent" : "ok";
}

async function submitScan(rawUid, via = "usb") {
  const uid = cleanUid(rawUid);
  if (!uid) return;
  const when = new Date();
  let result;
  if (!me) result = { kind: "error", message: "Sign in first." };
  else if (!activeClass) result = { kind: "error", message: "Select an active class first." };
  else {
    const cls = classes.find(c => c.id === activeClass);
    const item = {
      event_id: "web-" + rand(), uid, class_id: activeClass, user_id: me.id, source: via,
      timestamp: when.toISOString(), class_label: cls ? `${cls.class_code} — ${cls.class_name}` : String(activeClass),
    };
    try {
      const r = await postScan(item);
      result = { kind: "online", ...r, student: r.student };
    } catch (e) {
      if (!e.retryable) {
        result = { kind: "error", message: e.message, unreg: e.status === 404 };
      } else {
        const known = rosterFind(item.class_id, uid);
        if (rosterKnown(item.class_id) && !known) {
          result = { kind: "error", message: "Unregistered RFID or student is not enrolled in this class.", unreg: true };
        } else {
          queue.add(item);
          result = { kind: "offline", student: known || null, message: "Saved offline — will sync automatically." };
        }
      }
    }
  }
  result.uid = uid; result.at = when;
  lastScan = result; scanLog.unshift(result); scanLog.length = Math.min(scanLog.length, 20);
  const who = result.student ? result.student.full_name : uid;
  toast(result.kind === "error" ? result.message : result.kind === "offline" ? `${who}: saved offline` : result.duplicate ? `${who}: already recorded` : `${who}: ${String(result.status).replace("_", " ")}`,
        result.kind === "error" ? "error" : result.kind === "offline" ? "warn" : "success");
  if (reader.connected) reader.feedback(feedbackFor(result));
  if (typeof onScanResult === "function") onScanResult();
  updateChip();
}

/* ---------- USB reader (Web Serial) ---------- */
const reader = {
  supported: "serial" in navigator, port: null, rd: null, writer: null, connected: false, closing: false,
  buf: "", handlers: new Set(), pingTimer: null,
  onLine(fn) { this.handlers.add(fn); return () => this.handlers.delete(fn); },
  emit(line) { for (const h of [...this.handlers]) { try { h(line); } catch { /* ignore handler errors */ } } },
  async connect() {
    if (!this.supported) throw Error("This browser has no USB (Web Serial) support. Use Chrome or Edge and open http://127.0.0.1:3000.");
    if (this.connected) return;
    const port = await navigator.serial.requestPort();
    await port.open({ baudRate: 115200 });
    this.port = port; this.connected = true; this.closing = false; this.buf = "";
    this.writer = port.writable.getWriter();
    this.readLoop();
    updateChip();
    await sleep(1800);                       // ESP32 boards reset when the port opens
    await this.send("PING");
    this.pingTimer = setInterval(() => this.send("PING").catch(() => {}), 2000);
    await this.send("SETTIME " + localStamp());
    if (activeClass) await this.send("SETCLASS " + activeClass);
    toast("USB reader connected.", "success");
    importReaderQueue().catch(() => {});     // pull scans the reader stored while offline
  },
  async readLoop() {
    const dec = new TextDecoder();
    try {
      while (this.port && this.port.readable && !this.closing) {
        const rd = this.port.readable.getReader(); this.rd = rd;
        try {
          for (;;) {
            const { value, done } = await rd.read();
            if (done) break;
            this.buf += dec.decode(value, { stream: true });
            let i;
            while ((i = this.buf.indexOf("\n")) >= 0) {
              const line = this.buf.slice(0, i).replace(/\r$/, "").trim(); this.buf = this.buf.slice(i + 1);
              if (line) this.emit(line);
            }
          }
        } finally { rd.releaseLock(); }
      }
    } catch { /* cable unplugged */ }
    this.cleanup();
  },
  async disconnect() {
    this.closing = true; clearInterval(this.pingTimer);
    try { await this.rd?.cancel(); } catch { /* ignore */ }
    try { this.writer?.releaseLock(); } catch { /* ignore */ }
    try { await this.port?.close(); } catch { /* ignore */ }
    this.cleanup();
  },
  cleanup() {
    const was = this.connected;
    clearInterval(this.pingTimer);
    this.port = null; this.rd = null; this.writer = null; this.connected = false; this.closing = false; this.buf = "";
    updateChip(); if (was && typeof onReaderChanged === "function") onReaderChanged();
  },
  async send(line) {
    if (!this.writer) throw Error("Reader is not connected.");
    await this.writer.write(new TextEncoder().encode(line + "\n"));
  },
  feedback(kind) { this.send("FEEDBACK " + kind).catch(() => {}); },
};
reader.onLine(line => { if (line.startsWith("UID:")) submitScan(line.slice(4), "usb"); });
if (reader.supported) navigator.serial.addEventListener("disconnect", () => reader.cleanup());

/* Pull scans the ESP32 stored while it had no connection, then confirm (ACK) them. */
async function importReaderQueue() {
  if (!reader.connected) throw Error("Connect the USB reader first.");
  const records = [];
  await new Promise((resolve, reject) => {
    const off = reader.onLine(line => {
      if (line.startsWith("RECORD ")) { try { records.push(JSON.parse(line.slice(7))); } catch { /* skip */ } }
      else if (line === "EXPORT_END") { off(); resolve(); }
    });
    reader.send("EXPORT").catch(e => { off(); reject(e); });
    setTimeout(() => { off(); resolve(); }, 8000);
  });
  let added = 0, skipped = 0; const ack = [];
  for (const r of records) {
    const mine = classes.some(c => c.id === Number(r.classId));
    if (!r.classId) { failed.add({ uid: r.uid, timestamp: r.timestamp, error: "Stored by old firmware without a class — cannot be filed." }); ack.push(r.eventId); continue; }
    if (!mine) { skipped++; continue; }       // belongs to another professor: leave it on the reader
    const cls = classes.find(c => c.id === Number(r.classId));
    queue.add({ event_id: r.eventId, uid: cleanUid(r.uid), class_id: Number(r.classId), user_id: me.id, source: "offline",
      timestamp: String(r.timestamp).replace(" ", "T"), class_label: `${cls.class_code} — ${cls.class_name}` });
    ack.push(r.eventId); added++;
  }
  for (let i = 0; i < ack.length; i += 5) { await reader.send("ACK " + ack.slice(i, i + 5).join(",")); await sleep(120); }
  if (added) toast(`Imported ${added} offline scan${added > 1 ? "s" : ""} from the reader.`, "success");
  if (added) syncQueue();
  if (typeof onQueueChanged === "function") onQueueChanged();
  return { found: records.length, added, skipped };
}

/* ---------- status chip in the header ---------- */
function deviceTip() {
  const d = deviceStatus;
  if (!d.registered) return "No reader is registered";
  if (!d.online) return "Offline. Last heard from: " + (d.last_seen_at || "never");
  const parts = ["Heard from " + (d.seconds_since_seen ?? 0) + "s ago"];
  if (d.ip) parts.push(d.ip);
  if (d.wifi_rssi != null) parts.push(d.wifi_rssi + " dBm");
  const live = (d.in_session || []).map(x => x.class_name);
  parts.push(live.length ? "Recording: " + live.join(", ") : "No class in session");
  return parts.join(" · ");
}
function updateChip() {
  const el = document.getElementById("statusChip"); if (!el) return;
  const pending = me ? queue.mine().length : 0;
  el.innerHTML =
    `<span class="chip ${serverOnline ? "ok" : "bad"}" title="Connection to the Attendify server"><i></i>Server ${serverOnline ? "Online" : "Offline"}</span>` +
    `<span class="chip ${deviceStatus.online ? "ok" : "bad"}" title="${esc(deviceTip())}"><i></i>ESP32 ${deviceStatus.online ? "Online" : "Offline"}</span>` +
    `<span class="chip ${reader.connected ? "ok" : "off"}" title="USB reader"><i></i>USB ${reader.connected ? "Connected" : "Disconnected"}</span>` +
    (pending ? `<span class="chip warn" title="Scans waiting to sync"><i></i>${pending} pending</span>` : "");
}

let services = false;
function startScannerServices() {
  updateChip(); cacheRoster(activeClass); refreshDeviceStatus();
  if (services) return; services = true;
  window.addEventListener("online", () => { pingServer().then(syncQueue); });
  window.addEventListener("offline", () => { serverOnline = false; updateChip(); });
  setInterval(async () => { await pingServer(); if (serverOnline && queue.mine().length) syncQueue(); }, 5000);
  setInterval(refreshDeviceStatus, 3000);   // reader status follows its heartbeat closely
  pingServer().then(() => queue.mine().length && syncQueue());
}
function onActiveClassChanged() {
  cacheRoster(activeClass);
  if (reader.connected && activeClass) reader.send("SETCLASS " + activeClass).catch(() => {});
}

/* ---------- card capture dialog (assign UID to a student) ---------- */
function captureUid({ excludeStudentId = null } = {}) {
  return new Promise(resolve => {
    const dlg = document.createElement("dialog"); dlg.className = "modal";
    dlg.innerHTML = `<form method="dialog" class="modal-body">
      <h3>Scan RFID card</h3>
      <p class="muted">Choose how to read the card, then tap it on the reader.</p>
      <div class="method-row">
        <button type="button" data-m="usb">USB reader</button>
        <button type="button" data-m="wifi" class="secondary">Wi-Fi reader</button>
      </div>
      <div class="scan-card idle" id="capStatus"><div class="scan-icon">◎</div><div><strong>Waiting</strong><span>Pick a reader above, or type the UID below.</span></div></div>
      <label>Card UID<input id="capUid" placeholder="Tap card, or type / use a keyboard-style reader" autocomplete="off"></label>
      <p id="capWarn" class="error"></p>
      <div class="row end"><button value="cancel" class="secondary">Cancel</button><button value="ok" id="capOk" disabled>Use this UID</button></div></form>`;
    document.body.appendChild(dlg);
    const status = dlg.querySelector("#capStatus"), input = dlg.querySelector("#capUid"), warn = dlg.querySelector("#capWarn"), okBtn = dlg.querySelector("#capOk");
    let offLine = null, poll = null, wifiActive = false, usbActive = false;
    const say = (cls, title, text) => { status.className = `scan-card ${cls}`; status.querySelector("strong").textContent = title; status.querySelector("span").textContent = text; };

    async function setUid(raw) {
      const uid = cleanUid(raw); input.value = uid; warn.textContent = ""; okBtn.disabled = uid.length < 4;
      if (uid.length < 4) return;
      try {
        const d = await api(`/rfid/lookup?uid=${uid}`);
        if (d.student && d.student.id !== excludeStudentId) { warn.textContent = `Already assigned to ${d.student.full_name} (${d.student.student_no}).`; okBtn.disabled = true; say("error", "Card already in use", warn.textContent); }
        else say("ok", "Card read", uid);
      } catch { say("ok", "Card read", uid); }
    }
    function stopAll() {
      if (offLine) { offLine(); offLine = null; }
      if (poll) { clearInterval(poll); poll = null; }
      if (usbActive && reader.connected) reader.send("CANCEL_SCAN").catch(() => {});
      if (wifiActive) api("/rfid/registration/cancel", { method: "POST" }).catch(() => {});
      usbActive = wifiActive = false;
    }
    dlg.querySelector('[data-m="usb"]').onclick = async () => {
      stopAll();
      try {
        say("busy", "Connecting…", "Choose the ESP32 serial port in the browser prompt.");
        await reader.connect(); usbActive = true;
        offLine = reader.onLine(line => { if (line.startsWith("CARD_UID ")) { usbActive = false; offLine(); offLine = null; setUid(line.slice(9)); } });
        await reader.send("SCAN_CARD");
        say("busy", "Ready — tap the card now", "The reader LED turns yellow while waiting (30 s).");
      } catch (e) { say("error", "USB reader unavailable", e.message); }
    };
    dlg.querySelector('[data-m="wifi"]').onclick = async () => {
      stopAll();
      try {
        await api("/rfid/registration/start", { method: "POST" }); wifiActive = true;
        say("busy", "Ready — tap the card now", "Wi-Fi reader is in registration mode (60 s).");
        poll = setInterval(async () => {
          try {
            const d = await api("/rfid/registration/poll");
            if (d.uid) { wifiActive = false; clearInterval(poll); poll = null; setUid(d.uid); }
            else if (!d.active) { wifiActive = false; clearInterval(poll); poll = null; say("error", "Timed out", "No card was scanned. Try again."); }
          } catch { /* keep polling */ }
        }, 1000);
      } catch (e) { say("error", "Could not start", e.message); }
    };
    input.addEventListener("input", () => setUid(input.value));
    input.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); if (!okBtn.disabled) okBtn.click(); } });
    dlg.addEventListener("close", () => { stopAll(); const v = dlg.returnValue === "ok" ? cleanUid(input.value) : null; dlg.remove(); resolve(v); }, { once: true });
    dlg.showModal(); input.focus();
  });
}

/* ---------- Live Scan page ---------- */
function scanCardHtml() {
  const r = lastScan;
  if (!r) return `<div class="scan-card idle big"><div class="scan-icon">◎</div><div><strong>Ready to scan</strong><span>Tap a card on the reader.</span></div></div>`;
  const st = r.student, time = r.at.toLocaleTimeString();
  let cls = "ok", title = st ? st.full_name : r.uid, text = "";
  if (r.kind === "error") { cls = "error"; title = r.unreg ? "Card not recognized" : "Scan failed"; text = r.message; }
  else if (r.kind === "offline") { cls = "warn"; text = (st ? `${st.student_no} · ` : "") + "Saved offline — will sync automatically"; }
  else if (r.duplicate) { cls = "dup"; text = `${st.student_no} · already recorded today (${String(r.status).replace("_", " ")})`; }
  else { cls = r.status === "late" ? "warn" : r.status === "absent" ? "error" : "ok"; text = `${st.student_no} · ${String(r.status).replace("_", " ")}`; }
  return `<div class="scan-card ${cls} big"><div class="scan-icon">${cls === "error" ? "✕" : cls === "warn" ? "!" : "✓"}</div><div><strong>${esc(title)}</strong><span>${esc(text)}</span><small>${esc(time)} · UID ${esc(r.uid)}</small></div></div>`;
}
function queueTableHtml() {
  const q = queue.mine(), f = failed.all();
  const rows = q.map(i => `<tr><td>${esc(new Date(i.timestamp).toLocaleString())}</td><td>${esc(i.uid)}</td><td>${esc(i.class_label || i.class_id)}</td></tr>`).join("");
  const frows = f.map(i => `<tr><td>${esc(i.timestamp ? new Date(i.timestamp).toLocaleString() : "—")}</td><td>${esc(i.uid || "")}</td><td class="error">${esc(i.error || "")}</td></tr>`).join("");
  return `<div class="table-wrap"><table><thead><tr><th>Scanned at</th><th>UID</th><th>Class</th></tr></thead><tbody>${rows || '<tr><td colspan="3" class="muted">Nothing waiting — all scans are synced.</td></tr>'}</tbody></table></div>` +
    (f.length ? `<h4>Rejected during sync</h4><div class="table-wrap"><table><thead><tr><th>Scanned at</th><th>UID</th><th>Reason</th></tr></thead><tbody>${frows}</tbody></table></div><button class="secondary" id="clearFailed">Clear rejected list</button>` : "");
}
function logHtml() {
  if (!scanLog.length) return '<p class="muted">No scans yet in this session.</p>';
  return `<ul class="scan-log">${scanLog.map(r => `<li><span class="muted">${esc(r.at.toLocaleTimeString())}</span><b>${esc(r.student ? r.student.full_name : r.uid)}</b>${r.kind === "error" ? '<span class="badge absent">rejected</span>' : r.kind === "offline" ? '<span class="badge late">offline</span>' : r.duplicate ? '<span class="badge excused">duplicate</span>' : badge(r.status)}</li>`).join("")}</ul>`;
}

function scanPage() {
  if (!requireClass()) return;
  const cls = classes.find(c => c.id === activeClass);
  $("#content").innerHTML = `
  <div class="scan-layout">
    <div class="panel">
      <div class="panel-head"><div><h3>${esc(cls ? cls.class_code + " — " + cls.class_name : "Class")}</h3><p class="muted">Scans are filed under this class, even if you switch classes before they sync.</p></div></div>
      <div id="scanCardBox">${scanCardHtml()}</div>
      <label>Keyboard-style reader / manual UID<input id="manualUid" placeholder="Click here, then tap a card (or type a UID and press Enter)" autocomplete="off"></label>
    </div>
    <div class="panel">
      <h3>USB reader</h3>
      <p class="muted" id="readerNote"></p>
      <div class="row"><button id="btnReader"></button><button class="secondary" id="btnImport">Import offline scans from reader</button></div>
    </div>
  </div>
  <div class="panel"><div class="panel-head"><h3>Offline queue</h3><button id="btnSync" class="secondary">Sync now</button></div><div id="queueBox">${queueTableHtml()}</div></div>
  <div class="panel"><h3>Recent scans</h3><div id="logBox">${logHtml()}</div></div>`;
  const manual = $("#manualUid");
  manual.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); submitScan(manual.value, "keyboard"); manual.value = ""; } });
  manual.focus();
  const refreshReader = () => {
    $("#btnReader").textContent = reader.connected ? "Disconnect reader" : "Connect USB reader";
    $("#btnReader").className = reader.connected ? "secondary" : "";
    $("#btnImport").disabled = !reader.connected;
    $("#readerNote").textContent = !reader.supported
      ? "This browser has no Web Serial support. Use Chrome or Edge, or a keyboard-style reader with the box above."
      : reader.connected ? "Connected. Scans are recorded by this page — online or into the offline queue — and the reader shows the result."
      : "Plug the ESP32 into this computer and connect. Without USB, the reader sends scans over Wi-Fi by itself and queues them in its own memory when the server is unreachable.";
  };
  refreshReader();
  $("#btnReader").onclick = async () => { try { reader.connected ? await reader.disconnect() : await reader.connect(); } catch (e) { if (e.name !== "NotFoundError") toast(e.message, "error"); } refreshReader(); };
  $("#btnImport").onclick = async () => { try { const r = await importReaderQueue(); toast(r.found ? `Found ${r.found} stored scan(s).` : "The reader has no stored scans.", "info"); } catch (e) { toast(e.message, "error"); } };
  $("#btnSync").onclick = async () => { await pingServer(); const r = await syncQueue(); if (!r.sent && !r.rejected) toast(r.remaining ? "Server not reachable yet — will retry automatically." : "Nothing to sync.", "info"); };
  const wireClear = () => { const b = $("#clearFailed"); if (b) b.onclick = () => { failed.clear(); onQueueChanged(); }; };
  wireClear();
  window.onScanResult = () => { if (page !== "Live Scan") return; $("#scanCardBox").innerHTML = scanCardHtml(); $("#logBox").innerHTML = logHtml(); $("#queueBox").innerHTML = queueTableHtml(); wireClear(); };
  window.onQueueChanged = () => { if (page !== "Live Scan") return; $("#queueBox").innerHTML = queueTableHtml(); wireClear(); };
  window.onReaderChanged = () => { if (page === "Live Scan") refreshReader(); };
}
