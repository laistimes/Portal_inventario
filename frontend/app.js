"use strict";
const API_BASE = "http://localhost:8000"; // Set the HTTPS API URL for production.
const AUTH_CONFIG = { enabled: false, clientId: "", tenantId: "", apiScope: "" };
const PAGE_SIZE = 25;
let currentPage = 1, devices = [], lastAlerts = [], selectedId = null;
let permissions = { can_operate: false }, mode = "unknown", sourceError = null;
let lastUpdate = null, msalReady = null, signInPromise = null;
const actionState = new Map();
const $ = id => document.getElementById(id);

// All source data becomes text nodes, never HTML or inline event handlers.
function element(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined && text !== null) el.textContent = String(text);
  if (className) el.className = className;
  return el;
}
function button(text, onClick, disabled = false) {
  const el = element("button", text, "btn");
  el.disabled = disabled;
  el.addEventListener("click", onClick);
  return el;
}
function badge(kind, text) {
  return element("span", text, "badge " + (["compliant", "low"].includes(kind) ? "ok" : kind === "medium" ? "warn" : "bad"));
}
async function authHeaders() {
  if (!AUTH_CONFIG.enabled) return {};
  if (!msalReady) msalReady = (async () => {
    const instance = new msal.PublicClientApplication({
      auth: { clientId: AUTH_CONFIG.clientId, authority: "https://login.microsoftonline.com/" + AUTH_CONFIG.tenantId,
              redirectUri: window.location.origin + window.location.pathname },
      cache: { cacheLocation: "sessionStorage" }
    });
    await instance.initialize();
    const result = await instance.handleRedirectPromise();
    if (result?.account) instance.setActiveAccount(result.account);
    return instance;
  })();
  const instance = await msalReady;
  const account = instance.getActiveAccount() || instance.getAllAccounts()[0];
  if (!account) {
    if (!signInPromise) signInPromise = instance.loginRedirect({ scopes: [AUTH_CONFIG.apiScope] });
    await signInPromise;
    throw new Error("Login necessario");
  }
  try {
    const result = await instance.acquireTokenSilent({ scopes: [AUTH_CONFIG.apiScope], account });
    return { Authorization: "Bearer " + result.accessToken };
  } catch (error) {
    if (!(error instanceof msal.InteractionRequiredAuthError)) throw error;
    if (!signInPromise) signInPromise = instance.acquireTokenRedirect({ scopes: [AUTH_CONFIG.apiScope] });
    await signInPromise;
    throw new Error("Renovacao do login necessaria");
  }
}
async function api(path, method = "GET") {
  const resp = await fetch(API_BASE + path, { method, headers: await authHeaders() });
  const body = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(typeof body.detail === "string" ? body.detail : "HTTP " + resp.status);
  return body;
}
function renderStats(list) {
  $("stats").replaceChildren();
  const values = [
    ["Dispositivos", list.length],
    ["Noncompliant", list.filter(d => d.compliance_state === "noncompliant").length],
    ["Risco alto (Vicarius)", list.filter(d => d.risk_score === "high").length],
    ["Vulnerabilidades abertas", list.reduce((sum, d) => sum + (Number(d.vulnerabilities_count) || 0), 0)]
  ];
  for (const [label, value] of values) {
    const el = element("div", null, "stat");
    el.append(element("p", label), element("p", value));
    $("stats").append(el);
  }
}
function renderTable(list) {
  const totalPages = Math.max(1, Math.ceil(list.length / PAGE_SIZE));
  currentPage = Math.min(currentPage, totalPages);
  $("tbody").replaceChildren();
  for (const d of list.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE)) {
    const row = element("tr", null, "row");
    row.addEventListener("click", () => showDetail(d.id));
    for (const text of [d.name, d.user_principal_name || "-", [d.os, d.os_version].filter(Boolean).join(" ") || "-"]) row.append(element("td", text));
    const compliance = element("td"), risk = element("td");
    compliance.append(d.compliance_state ? badge(d.compliance_state, d.compliance_state) : element("span", "-"));
    risk.append(d.risk_score ? badge(d.risk_score, d.risk_score + " - " + (d.vulnerabilities_count ?? "-") + " vulns") : element("span", "-"));
    row.append(compliance, risk, element("td", d.last_sync ? new Date(d.last_sync).toLocaleString("pt-BR") : "-"));
    $("tbody").append(row);
  }
  $("pagination").replaceChildren();
  if (list.length) $("pagination").append(
    button("Anterior", () => { currentPage--; applyFilters(); }, currentPage <= 1),
    element("span", "Pagina " + currentPage + " de " + totalPages + " (" + list.length + " dispositivos)"),
    button("Proxima", () => { currentPage++; applyFilters(); }, currentPage >= totalPages)
  );
}
function showDetail(id) {
  selectedId = id;
  const d = devices.find(item => item.id === id), detail = $("detail");
  detail.replaceChildren();
  if (!d) { detail.style.display = "none"; return; }
  detail.style.display = "block";
  detail.append(element("h3", d.name));
  const fields = [
    ["Modelo", d.model], ["Serial", d.serial_number], ["Sistema", [d.os, d.os_version].filter(Boolean).join(" ")],
    ["CPU", d.cpu], ["RAM (GB)", d.ram_gb], ["BIOS", d.bios_version],
    ["Disco livre / total (GB)", (d.free_storage_gb ?? "-") + " / " + (d.total_storage_gb ?? "-")],
    ["Atualizacao do sistema", d.os_patch_status], ["Aplicativos", (d.installed_apps || []).join(", ")],
    ["Fontes", (d.sources || []).join(", ")]
  ];
  for (const [name, value] of fields) detail.append(element("p", name + ": " + (value ?? "indisponivel")));
  detail.append(element("p", "Impressoras instaladas:"));
  const printers = element("ul", null, "printer-list");
  for (const p of d.installed_printers || []) {
    const item = element("li", null, p.is_corporate === false ? "printer-external" : "");
    const label = p.is_corporate === true ? "rede corporativa" : p.is_corporate === false ? "fora da rede" : "desconhecido";
    item.append(element("span", p.name + (p.ip ? " (" + p.ip + ")" : "")), element("span", label, "printer-tag"));
    printers.append(item);
  }
  detail.append(printers.children.length ? printers : element("p", "Nenhuma impressora reportada."));
  const actions = element("div", null, "actions-row");
  const state = actionState.get(id);
  if ((d.sources || []).includes("intune") && permissions.can_operate) {
    actions.append(button(mode === "demo" ? "Simular sincronizacao" : "Solicitar sincronizacao", e => runDeviceAction(d.id, "sync", e.currentTarget), Boolean(state?.pending)));
  }
  actions.append(element("span", "Rotina de limpeza indisponivel: integracao pendente."));
  const result = element("span", state?.text); result.id = "actionResult";
  actions.append(result); detail.append(actions);
}
async function runDeviceAction(id, action, btn) {
  if (actionState.get(id)?.pending) return;
  actionState.set(id, { pending: true, text: "Enviando solicitacao..." });
  btn.disabled = true;
  if (selectedId === id) showDetail(id);
  try {
    const body = await api("/api/devices/" + encodeURIComponent(id) + "/actions/" + action, "POST");
    actionState.set(id, { pending: false, text: body.status === "simulado" ? "Simulacao: nenhuma acao executada." : body.detail || "Solicitacao enviada; conclusao ainda nao confirmada." });
  } catch (error) { actionState.set(id, { pending: false, text: "Falha: " + error.message }); }
  finally { if (selectedId === id) showDetail(id); }
}
function applyFilters() {
  const q = $("search").value.toLowerCase(), compliance = $("filterCompliance").value, risk = $("filterRisk").value;
  const list = devices.filter(d =>
    (!q || [d.name, d.user_principal_name, d.serial_number].some(v => String(v || "").toLowerCase().includes(q))) &&
    (!compliance || d.compliance_state === compliance) && (!risk || d.risk_score === risk));
  renderStats(list); renderTable(list);
}
function renderAlerts(alerts) {
  $("alertsCount").textContent = alerts.length + " ativos";
  const list = $("alertsList"); list.replaceChildren();
  if (!alerts.length) { list.append(element("p", "Nenhum alerta calculado. Fontes indisponiveis nao comprovam ausencia de problemas.")); return; }
  for (const a of [...alerts].sort((a, b) => Number(b.severity === "critical") - Number(a.severity === "critical"))) {
    const row = element("div", null, "alert-row"), text = element("div");
    text.append(element("span", a.rule_name, "alert-rule"), element("span", " - " + a.target_name, "alert-target"),
      element("span", a.data_status === "disponivel" ? "dado real" : "simulado", a.data_status === "disponivel" ? "pill-live" : "pill-pending"),
      element("div", a.message, "alert-msg"));
    row.append(element("span", null, "sev-dot " + (a.severity === "critical" ? "sev-critical" : "sev-warning")), text);
    list.append(row);
  }
}
function setConn(state, text) { $("connDot").className = "dot " + state; $("connText").textContent = text; }
function renderStatus() {
  const age = lastUpdate ? Date.now() / 1000 - lastUpdate : null;
  const label = mode === "demo" ? "Demonstracao: dados ficticios" : mode === "production" ? "Producao: telemetria do agente ainda indisponivel" : "Conectando";
  $("status").textContent = label + ". " + devices.length + " dispositivos. Alertas exibidos somente no painel." +
    (sourceError ? " " + sourceError : "") + (age !== null && age > 60 ? " Verifique a idade dos dados: sem atualizacao recente." : "");
  $("updatedAt").textContent = lastUpdate ? "Consulta ao portal: " + new Date(lastUpdate * 1000).toLocaleString("pt-BR") : "Sem consulta concluida";
}
function applySnapshot(payload) {
  devices = payload.devices || []; lastAlerts = payload.alerts || [];
  mode = payload.mode; sourceError = payload.sourceError; lastUpdate = payload.updatedAt;
  renderStatus(); applyFilters(); renderAlerts(lastAlerts);
  if (selectedId !== null) showDetail(selectedId);
}
async function consumeStream(headers, onMessage) {
  const resp = await fetch(API_BASE + "/api/stream", { headers });
  if (!resp.ok || !resp.body) throw new Error("HTTP " + resp.status);
  const reader = resp.body.getReader(), decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let index;
      while ((index = buffer.indexOf("\n\n")) >= 0) {
        const raw = buffer.slice(0, index); buffer = buffer.slice(index + 2);
        const data = raw.split("\n").filter(line => line.startsWith("data:")).map(line => line.slice(5).trimStart()).join("\n");
        if (data) onMessage(JSON.parse(data));
      }
    }
  } finally { reader.releaseLock(); }
}
async function start() {
  let retryDelay = 2000;
  while (true) {
    try {
      setConn("connecting", "conectando...");
      permissions = await api("/api/me"); mode = permissions.mode;
      $("refreshNow").disabled = !permissions.can_operate;
      await consumeStream(await authHeaders(), payload => {
        retryDelay = 2000; applySnapshot(payload);
        setConn(payload.sourceError ? "down" : "live", payload.sourceError ? "falha nas fontes" : "conectado ao portal");
      });
    } catch (error) { $("status").textContent = "Falha na conexao: " + error.message; }
    permissions = { can_operate: false }; $("refreshNow").disabled = true;
    if (selectedId !== null) showDetail(selectedId);
    setConn("down", "Reconectando em " + Math.round(retryDelay / 1000) + "s");
    await new Promise(resolve => setTimeout(resolve, retryDelay));
    retryDelay = Math.min(retryDelay * 1.5, 15000);
  }
}
for (const id of ["search", "filterCompliance", "filterRisk"]) $(id).addEventListener(id === "search" ? "input" : "change", () => { currentPage = 1; applyFilters(); });
$("refreshNow").addEventListener("click", async () => {
  $("refreshNow").disabled = true;
  try { await api("/api/refresh", "POST"); }
  catch (error) { $("status").textContent = "Falha ao atualizar: " + error.message; }
  finally { $("refreshNow").disabled = !permissions.can_operate; }
});
setInterval(renderStatus, 15000);
start();
