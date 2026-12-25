import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import { FRONTEND_TEXT } from "../custom_components/sv_dashboard/static/i18n.js";

const registry = new Map();
class Element extends EventTarget {
  constructor() {
    super();
    this.children = [];
    this.style = {};
    this.attrs = {};
    this.isConnected = false;
    this.hidden = false;
    this.textContent = "";
  }
  setAttribute(name, value) { this.attrs[name] = value; }
  attachShadow() {
    const nodes = new Map();
    return { innerHTML: "", querySelector(selector) {
      if (!nodes.has(selector)) nodes.set(selector, new Element());
      return nodes.get(selector);
    }};
  }
  append(...children) {
    for (const child of children) {
      this.children.push(child); child.parent = this;
      if (this.isConnected) child.connect();
    }
  }
  replaceChildren(...children) {
    for (const child of [...this.children]) child.remove();
    this.append(...children);
  }
  connect() {
    this.isConnected = true;
    for (const child of this.children) if (!child.isConnected) child.connect();
    this.connectedCallback?.();
  }
  disconnect() {
    this.isConnected = false;
    this.disconnectedCallback?.();
    for (const child of this.children) if (child.isConnected) child.disconnect();
  }
  remove() {
    if (this.isConnected) this.disconnect();
    if (this.parent) this.parent.children = this.parent.children.filter(c => c !== this);
    this.parent = undefined;
  }
}
globalThis.HTMLElement = Element;
globalThis.customElements = {
  get: tag => registry.get(tag),
  define(tag, cls) { assert.ok(!registry.has(tag), "duplicate " + tag); registry.set(tag, cls); },
};
globalThis.document = { createElement: tag => new (registry.get(tag) || Element)() };
let reloads = 0;
globalThis.window = { customCards: [], location: { reload() { reloads++; } } };
const { BOOTSTRAP_TEXT, defineDeferredHero } = await import("../custom_components/sv_dashboard/static/hero-bootstrap.js");
const ev = "sv-dashboard-vehicle-overview-card";
const dual = "sv-dashboard-dual-energy-overview-card";
const tick = () => new Promise(resolve => setImmediate(resolve));
const deferred = () => { let resolve, reject; const promise = new Promise((ok, no) => {resolve=ok;reject=no;}); return {promise,resolve,reject}; };

function spec(name, options = {}) {
  const tag = "test-" + name;
  return { tag, implementation: tag+"-implementation", editorTag: tag+"-editor",
    editorImplementation: tag+"-editor-implementation", size:6, pollMs:5, graceMs:0, ...options };
}
class Implementation extends Element {
  setConfig(config) { this.config = config; }
  set hass(hass) { this.state = hass; }
  getCardSize() { return 6; }
  ready() { this.dispatchEvent(new Event("sv-hero-content-ready")); }
}
function setLatest(card, config, hass) { card.setConfig(config); card.hass=hass; }

test("public Hero tags and picker exist before any renderer or i18n dependency fetch", async () => {
  const source = fs.readFileSync(new URL("../custom_components/sv_dashboard/static/hero-bootstrap.js", import.meta.url), "utf8");
  assert.doesNotMatch(source, /^\s*import\s+(?!\()/m);
  assert.ok(Buffer.byteLength(source) < 20000, "early module must stay small");
  assert.ok(registry.has(ev) && registry.has(dual));
  assert.ok(!registry.has(ev+"-implementation") && !registry.has(dual+"-implementation"));
  assert.deepEqual(window.customCards.map(c=>c.type),[ev,dual]);
  const first = registry.get(ev);
  await import("../custom_components/sv_dashboard/static/hero-bootstrap.js?repeat-test");
  assert.equal(registry.get(ev),first);
  assert.equal(window.customCards.length,2);
  assert.deepEqual(first.getStubConfig(),{});
  assert.ok(first.getConfigElement() instanceof registry.get(ev+"-editor"));
});

test("early picker metadata matches fully composed catalog in all 18 languages", () => {
  assert.deepEqual(Object.keys(BOOTSTRAP_TEXT).sort(),Object.keys(FRONTEND_TEXT.vehicleOverview).sort());
  for(const [language,labels] of Object.entries(BOOTSTRAP_TEXT)){
    const c=FRONTEND_TEXT.vehicleOverview[language], d=FRONTEND_TEXT.dualEnergyOverview[language];
    assert.deepEqual(labels.slice(0,5),[c.cardName,c.cardDescription,c.heading,d.cardName,d.cardDescription],language);
    assert.ok(labels.slice(5).length===4 && labels.slice(5).every(s=>s.trim()),language);
  }
});

test("latest config and hass are forwarded only after Button Card exists; placeholder remains until first render", async () => {
  registry.delete("button-card");
  const pending=deferred(); let loads=0;
  const s=spec("compact",{needsButton:true,load:()=>{loads++;return pending.promise;}});
  defineDeferredHero(s);defineDeferredHero(s);
  const card=document.createElement(s.tag), other=document.createElement(s.tag);
  try {
    assert.equal(card.getCardSize(),6);
    setLatest(card,{heading:"Initial"},{language:"en",states:{}});
    card.connect(); other.connect();
    assert.equal(card._placeholder.heading.textContent,"Initial");
    const config={entry_id:"latest",variant:"live"}, hass={language:"de",states:{latest:{}}};
    setLatest(card,config,hass);
    assert.ok(card._placeholder.heading.hidden);
    await tick(); assert.equal(loads,1);
    registry.set(s.implementation,Implementation);pending.resolve();await tick();
    assert.equal(card._inner,undefined);
    assert.match(card._placeholder.label.textContent,/Button Card/);
    assert.equal(card._placeholder.button.hidden,false);
    registry.set("button-card",Element);card._advance();
    const inner=card._inner;
    assert.equal(inner.config,config); assert.equal(inner.state,hass);
    assert.equal(inner.style.visibility,"hidden");
    assert.ok(card._placeholder);
    inner.ready();
    assert.equal(card._placeholder,undefined); assert.equal(inner.style.visibility,"");
    setLatest(card,{entry_id:"next"},{states:{next:{}}});
    assert.equal(inner.config.entry_id,"next");
    assert.ok(inner.state.states.next);
    card.disconnect();card.connect();assert.equal(card._inner,inner);
  } finally {card.disconnect();other.disconnect();registry.delete("button-card");}
});

test("dual energy and editor do not require Button Card; editor lifecycle forwards latest values", async () => {
  registry.delete("button-card");
  const pending=deferred();
  const s=spec("dual",{dual:true,size:5,load:()=>pending.promise});
  defineDeferredHero(s);
  const Card=registry.get(s.tag), card=new Card(), editor=Card.getConfigElement();
  try {
    assert.deepEqual(card.getGridOptions(),{columns:12,rows:5,min_columns:6,min_rows:4});
    setLatest(card,{entry_id:"a"},{states:{}});card.connect();
    setLatest(editor,{entry_id:"b"},{states:{}});editor.connect();
    registry.set(s.implementation,Implementation);
    registry.set(s.editorImplementation,Implementation);
    pending.resolve();await tick();
    assert.ok(card._placeholder);card._inner.ready();assert.equal(card._placeholder,undefined);
    assert.equal(editor._inner.config.entry_id,"b");assert.equal(editor._placeholder,undefined);
  } finally {card.disconnect();editor.disconnect();}
});

test("a real module failure is local and provides a new-page retry", async () => {
  const pending=deferred(), s=spec("failure",{load:()=>pending.promise});
  defineDeferredHero(s);const card=document.createElement(s.tag);
  const original=console.error;console.error=()=>{};
  try {
    setLatest(card,{}, {language:"de",states:{}});card.connect();await tick();
    pending.reject(new Error("network"));await tick();
    assert.match(card._placeholder.label.textContent,/konnte nicht geladen/);
    assert.equal(card._placeholder.button.hidden,false);
    card._placeholder.button.dispatchEvent(new Event("click"));assert.equal(reloads,1);
    assert.equal(card._timer,undefined);
  } finally {console.error=original;card.disconnect();}
});

test("disconnect before import completion cannot mount detached UI; reconnect uses latest data", async () => {
  const pending=deferred(), s=spec("detach",{load:()=>pending.promise});
  defineDeferredHero(s);const card=document.createElement(s.tag);
  try {
    setLatest(card,{entry_id:"old"},{states:{}});card.connect();await tick();
    card.disconnect();registry.set(s.implementation,Implementation);pending.resolve();await tick();
    assert.equal(card._inner,undefined);assert.equal(card._timer,undefined);
    setLatest(card,{entry_id:"new"},{states:{}});card.connect();await tick();
    assert.equal(card._inner.config.entry_id,"new");
    card._inner.ready();assert.equal(card._placeholder,undefined);
  } finally {card.disconnect();}
});


test("actual compact implementation finishes loading when the selected vehicle disappears during card-helper load", async () => {
  await import("../custom_components/sv_dashboard/static/vehicle-overview-card.js");
  const Implementation = registry.get(ev+"-implementation");
  assert.equal(typeof Implementation,"function");
  const card = new Implementation();
  const waiting = deferred();
  let creates = 0, ready = 0;
  window.loadCardHelpers = () => waiting.promise;
  card.addEventListener("sv-hero-content-ready",()=>ready++);
  const status = {entity_id:"sensor.test_status",attributes:{integration_domain:"sv_dashboard",entry_id:"a",entity_mapping:{battery:"sensor.test_battery"}}};
  try {
    card.setConfig({entry_id:"a"});
    card.hass = {language:"en",states:{"sensor.test_status":status}};
    card.connect();
    assert.equal(card._building,true);
    card.setConfig({entry_id:"b"});
    card.hass = {language:"en",states:{}};
    waiting.resolve({createCardElement(){creates++;return new Element();}});
    await tick();
    assert.equal(creates,0);
    assert.equal(card._building,false);
    assert.equal(card._signature,"missing");
    assert.equal(ready,1);
    assert.match(card.innerHTML,/not available|unavailable/i);
  } finally {card.disconnect();delete window.loadCardHelpers;}
});

test("actual compact implementation does not mount a card after disconnect", async () => {
  const Implementation=registry.get(ev+"-implementation");
  const card=new Implementation(), waiting=deferred();
  let creates=0, ready=0;
  window.loadCardHelpers=()=>waiting.promise;
  card.addEventListener("sv-hero-content-ready",()=>ready++);
  try {
    card.setConfig({entry_id:"a"});
    card.hass={language:"en",states:{"sensor.test_status":{entity_id:"sensor.test_status",attributes:{integration_domain:"sv_dashboard",entry_id:"a",entity_mapping:{battery:"sensor.test_battery"}}}}};
    card.connect();
    assert.ok(card._building);
    card.disconnect();
    waiting.resolve({createCardElement(){creates++;return new Element();}});
    await tick();
    assert.equal(creates,0);assert.equal(ready,0);assert.equal(card._building,false);
  } finally {card.disconnect();delete window.loadCardHelpers;}
});
