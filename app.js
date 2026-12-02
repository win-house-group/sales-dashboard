import { mountDashboard } from "./dashboard.js";
import { SCOPE_LABELS } from "./logic.js";

const ITERATIONS = 600000;
const PEPPER = "winhouse-sales-dashboard-v1";

const login = document.querySelector("#login");
const app = document.querySelector("#app");
const form = document.querySelector("#login-form");
const error = document.querySelector("#login-error");
const submit = document.querySelector("#login-submit");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  error.textContent = "";
  submit.disabled = true;
  submit.textContent = "正在確認通行碼…";
  try {
    const email = normEmail(form.email.value);
    const code = normCode(form.code.value);
    const session = await unlock(email, code);
    if (form.remember.checked) await saveSession(session);
    show(session);
  } catch (err) {
    error.textContent = err.message || "登入失敗";
  } finally {
    submit.disabled = false;
    submit.textContent = "登入";
  }
});

boot();

async function boot() {
  const saved = await loadSession();
  if (!saved) return;
  try {
    const data = await openScope(saved.scope, saved.key);
    show({ ...saved, data });
  } catch {
    await clearSession();
  }
}

function show(session) {
  login.hidden = true;
  app.hidden = false;
  mountDashboard(app, session.data, { name: session.name, scopeLabel: SCOPE_LABELS[session.scope] || session.scope }, async () => {
    await clearSession();
    app.hidden = true;
    app.innerHTML = "";
    login.hidden = false;
  });
}

async function unlock(email, code) {
  if (!email.includes("@")) throw new Error("請輸入公司信箱。");
  const id = await envelopeId(email);
  const response = await fetch(`data/e/${id}.json`);
  if (!response.ok) throw new Error("這個信箱沒有開通。");
  const env = await response.json();
  const wrapping = await deriveKey(email, code, b64(env.salt));
  let payload;
  try {
    payload = JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64(env.iv) }, wrapping, b64(env.ct))));
  } catch {
    throw new Error("通行碼不正確。");
  }
  const key = b64(payload.key);
  const data = await openScope(payload.scope, key);
  return { email, name: payload.name, scope: payload.scope, role: payload.role, key, data };
}

async function openScope(scope, keyBytes) {
  const response = await fetch(`data/s/${scope}.bin`);
  if (!response.ok) throw new Error("找不到這個範圍的資料。");
  const bytes = new Uint8Array(await response.arrayBuffer());
  const cryptoKey = await crypto.subtle.importKey("raw", keyBytes, "AES-GCM", false, ["decrypt"]);
  let plain;
  try {
    plain = new Uint8Array(await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: bytes.slice(0, 12), additionalData: new TextEncoder().encode(scope) },
      cryptoKey,
      bytes.slice(12),
    ));
  } catch {
    throw new Error("這組通行碼解不開這份資料。");
  }
  const json = new TextDecoder().decode(await gunzip(plain));
  return JSON.parse(json);
}

async function deriveKey(email, code, salt) {
  const material = new TextEncoder().encode(`${email}\n${code}`);
  const base = await crypto.subtle.importKey("raw", material, "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", salt, iterations: ITERATIONS, hash: "SHA-256" },
    base,
    { name: "AES-GCM", length: 256 },
    false,
    ["decrypt"],
  );
}

async function envelopeId(email) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${email}|${PEPPER}`));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function normEmail(value) { return value.normalize("NFKC").trim().toLowerCase(); }
function normCode(value) { return value.normalize("NFKC").trim(); }
function b64(value) {
  const bin = atob(value);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
async function gunzip(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

function db() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open("wh-sales", 1);
    req.onupgradeneeded = () => req.result.createObjectStore("session");
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
async function saveSession(session) {
  const database = await db();
  await new Promise((resolve, reject) => {
    const tx = database.transaction("session", "readwrite");
    tx.objectStore("session").put({ name: session.name, scope: session.scope, key: [...session.key] }, "current");
    tx.oncomplete = resolve;
    tx.onerror = () => reject(tx.error);
  });
}
async function loadSession() {
  const database = await db();
  const row = await new Promise((resolve, reject) => {
    const tx = database.transaction("session", "readonly");
    const req = tx.objectStore("session").get("current");
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  if (!row) return null;
  return { ...row, key: new Uint8Array(row.key) };
}
async function clearSession() {
  const database = await db();
  await new Promise((resolve, reject) => {
    const tx = database.transaction("session", "readwrite");
    tx.objectStore("session").delete("current");
    tx.oncomplete = resolve;
    tx.onerror = () => reject(tx.error);
  });
}
