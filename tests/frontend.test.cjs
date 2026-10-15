const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

function setup() {
  const ids = new Map();
  class Element {
    constructor(tag) { this.tagName = tag; this.children = []; this.style = {}; this.value = ""; this.listeners = {}; this.textContent = ""; }
    append(...nodes) { this.children.push(...nodes); }
    replaceChildren(...nodes) { this.children = [...nodes]; }
    addEventListener(name, callback) { this.listeners[name] = callback; }
    set innerHTML(_) { throw new Error("Unsafe HTML insertion"); }
    set id(value) { ids.set(value, this); }
  }
  const document = { createElement: tag => new Element(tag), getElementById: id => {
    if (!ids.has(id)) ids.set(id, new Element("div"));
    return ids.get(id);
  }};
  const context = vm.createContext({ document, console, Date, TextDecoder, TextEncoder,
    setInterval: () => {}, setTimeout, window: { location: { origin: "http://localhost", pathname: "/" } } });
  const source = fs.readFileSync(path.join(__dirname, "../frontend/app.js"), "utf8").replace(/start\(\);\s*$/, "");
  vm.runInContext(source, context);
  return { context, ids, run: script => vm.runInContext(script, context) };
}

test("Untrusted inventory, printer and alert values are rendered as text", () => {
  const ui = setup();
  ui.run(`permissions = { can_operate: true };
    applySnapshot({mode:"demo",updatedAt:1,devices:[{
      id:"x' onclick='bad", name:"<img src=x onerror=bad()>",
      installed_apps:["<script>bad()</script>"], sources:["intune"],
      installed_printers:[{name:"<svg onload=bad()>",is_corporate:false}]
    }],alerts:[{rule_name:"<script>bad()</script>",target_name:"<img>",message:"<svg>",severity:"critical",data_status:"simulado"}]});
    showDetail(devices[0].id);`);
  assert.equal(ui.ids.get("tbody").children[0].children[0].textContent, "<img src=x onerror=bad()>");
  assert.equal(ui.ids.get("detail").children[0].textContent, "<img src=x onerror=bad()>");
});

test("Read-only user has no action button", () => {
  const ui = setup();
  ui.run('devices = [{id:"a",name:"a",sources:["intune"]}]; showDetail("a");');
  const actions = ui.ids.get("detail").children.at(-1);
  assert.equal(actions.children.some(node => node.tagName === "button"), false);
});

test("SSE handles split UTF-8 payloads and heartbeats", async () => {
  const ui = setup();
  const payload = new TextEncoder().encode('data: {"name":"ação"}\n\n: heartbeat\n\ndata: {"name":"b"}\n\n');
  const chunks = Array.from(payload, b => new Uint8Array([b]));
  let released = false;
  ui.context.fetch = async () => ({ok:true, body:{getReader: () => ({
    read: async () => chunks.length ? {value:chunks.shift(),done:false} : {done:true},
    releaseLock: () => { released = true; }
  })}});
  const received = [];
  ui.context.onMessage = value => received.push(value.name);
  await ui.run("consumeStream({}, onMessage)");
  assert.deepEqual(received, ["ação", "b"]);
  assert.equal(released, true);
});

test("Production data is not labeled demonstration", () => {
  const ui = setup();
  ui.run('applySnapshot({mode:"production",devices:[],alerts:[],sourceError:"Falha nas fontes"});');
  assert.match(ui.ids.get("status").textContent, /Producao/);
  assert.match(ui.ids.get("status").textContent, /Falha nas fontes/);
});

test("Action receipt survives automatic snapshots without claiming completion", async () => {
  const ui = setup();
  ui.context.fetch = async () => ({ ok: true, json: async () => ({status:"solicitado", detail:"Sincronizacao solicitada; conclusao nao confirmada."}) });
  ui.run('permissions = {can_operate:true}; devices = [{id:"a",name:"a",sources:["intune"]}]; mode="production"; showDetail("a");');
  await ui.run('runDeviceAction("a", "sync", {disabled:false})');
  ui.run('applySnapshot({mode:"production",devices,alerts:[]});');
  assert.match(ui.ids.get("actionResult").textContent, /solicitada; conclusao nao confirmada/);
});
