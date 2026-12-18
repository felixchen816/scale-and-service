"use strict";

const $ = selector => document.querySelector(selector);
const read = () => JSON.parse($("#scenario").textContent);
const copy = value => structuredClone(value);
const historyStack = [];
let committed = read();
let draft = copy(committed);
let busy = false, dirty = false, editing, rawMode = false;
const icons = {
  undo: "M9 5 3 11l6 6M4 11h11a6 6 0 0 1 6 6v2",
  reset: "M3 4v6h6M3 10a9 9 0 1 1 2 8",
  play: "M7 4v16l13-8Z",
  clone: "M9 9h12v12H9zM5 15H3V3h12v2",
  edit: "M4 7h6m4 0h6M4 17h10m4 0h2M10 4v6m6 4v6",
  book: "M12 6v15M3 4q6-1 9 2 3-3 9-2v15q-6-1-9 2-3-3-9-2z",
  import: "M12 15V3m-5 5 5-5 5 5M4 14v6h16v-6",
  export: "M12 3v12m-5-5 5 5 5-5M4 14v6h16v-6"
};
function decorate() {
  for (const button of document.querySelectorAll("[data-icon]")) {
    if (button.querySelector("svg")) continue;
    const svg = document.createElementNS("http://www.w3.org/2000/svg","svg");
    const path = document.createElementNS(svg.namespaceURI,"path");
    svg.setAttribute("viewBox","0 0 24 24");
    svg.setAttribute("aria-hidden","true");
    path.setAttribute("d",icons[button.dataset.icon]);
    svg.append(path);
    button.prepend(svg);
  }
  const select = $("#example");
  select.querySelector("[value=custom]")?.remove();
  const match = [...select.options].find(o => o.text === committed.name);
  if (!match) select.add(new Option(committed.name, "custom"));
  select.value = match?.value ?? "custom";
  $("#summary").textContent = [committed.orders.length + (committed.orders.length === 1 ? " order" : " orders"),
    committed.orders.reduce((n,o) => n + o.quantity,0) + " units", committed.minutes + " min shift"].join("  ·  ");
}
function status(text = "", type = "") {
  const box = $("#status");
  box.className = type;
  box.textContent = text;
  $('[data-action="undo"]').disabled = !historyStack.length && !dirty;
  $('[data-action="export"]').disabled = dirty || busy;
  $("#results").setAttribute("aria-busy", String(busy));
  document.body.classList.toggle("busy", busy);
  document.body.classList.toggle("stale", dirty);
  for (const element of document.querySelectorAll(".outcomes, #inspection")) element.inert = busy || dirty;
  for (const element of document.querySelectorAll("nav,.toolbar,.quick,.editor-body")) element.inert = busy;
}
function pending() {
  dirty = true;
  status("Edited inputs · Results are stale. Run comparison to update.", "notice");
}
async function post(path, body) {
  const response = await fetch(path, {method:"POST", headers:{"Content-Type":"application/json"}, body});
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || "Cannot run this comparison. Check the service and retry.");
  }
  return response;
}
async function run(input, {plan="",order=0,undo=false,clone=false} = {}) {
  if (busy) return;
  const wasOrder = document.activeElement === $("#order");
  busy = true;
  status("Running comparison…", "notice");
  const editor = $("#editor");
  $("#editor-error").textContent = "";
  try {
    const response = await post("/view?" + new URLSearchParams({plan,order}),
      typeof input === "string" ? input : JSON.stringify(input));
    // Only the same-origin autoescaped server template is inserted as HTML.
    const html = await response.text();
    const scroll = $(".planlist").scrollTop;
    const left = $(".planlist").scrollLeft;
    $("#results").innerHTML = html;
    const next = read();
    if (undo) historyStack.pop();
    else if (JSON.stringify(committed) !== JSON.stringify(next)) {
      historyStack.push(committed);
      if (historyStack.length > 12) historyStack.shift();
    }
    committed = next;
    draft = copy(next);
    dirty = false;
    decorate();
    if (editor.open) editor.close();
    busy = false;
    status();
    if (plan) {
      $(".planlist").scrollTo(left,scroll);
      (wasOrder ? $("#order") : $(".selected button"))?.focus({preventScroll:true});
    } else {
      const row = $(".selected");
      const list = $(".planlist");
      if (row && list.scrollHeight > list.clientHeight) list.scrollTop = row.offsetTop-list.clientHeight/2;
    }
    status(clone ? "Copy created in this tab. Undo returns to the previous scenario." : "", clone ? "notice" : "");
  } catch (e) {
    busy = false;
    if (editor.open) $("#editor-error").textContent = e.message;
    status(editor.open ? "" : e.message + (dirty ? " · Results are stale." : ""), "error");
    decorate();
  }
}
function quickInput() {
  const time = $("#pickup"), cost = $("#charge");
  if (!time.disabled) draft.services[0].pickups[0] = time.value === "" ? null : Number(time.value);
  if (!cost.disabled) draft.changes[0].cents = /^\d+(?:\.\d{1,2})?$/.test(cost.value)
    ? Math.round(Number(cost.value)*100) : null;
  $('[data-action="earlier"]').disabled = time.disabled || !(Number(time.value) >= 1);
  pending();
}
async function download(kind) {
  $("#export").close();
  const memo = kind === "memo" ? window.open("about:blank", "_blank") : null;
  busy = true;
  status("Preparing export…","notice");
  try {
    const body = JSON.stringify(committed, null, 2);
    const blob = kind === "scenario" ? new Blob([body], {type:"application/json"})
      : await (await post("/export/"+kind, body)).blob();
    const url = URL.createObjectURL(blob);
    if (memo) {
      memo.opener = null;
      memo.location.replace(url);
    } else {
      const link = document.createElement("a");
      link.href = url;
      const extension = kind === "memo" ? "html" : ["scenario","results"].includes(kind) ? "json" : "csv";
      link.download = "factory-" + kind + "." + extension;
      link.click();
    }
    setTimeout(() => URL.revokeObjectURL(url),60000);
    busy = false;
    status();
  } catch(e) {
    memo?.close();
    busy = false;
    status(e.message, "error");
  }
}

const specs = {
  machines: ["Machines", {name:"Station", process_time:"Min / unit", parallel_units:"Servers",
    downtime_minutes:"Down minutes", process_time_schedule:"Slowdowns · JSON [{\"start\":1,\"end\":3,\"value\":4}]"}],
  services: ["Freight services", {id:"Service ID", pickups:"Pickup minutes", transit:"Transit", cents:"Cents / order"}],
  orders: ["Orders", {id:"Order ID",quantity:"Quantity",release:"Release",promise:"Due",pack:"Pack",services:"Service IDs"}],
  changes: ["Production options", {station:"Station",kind:"Change",value:"New count or min",cents:"Cents / run"}]
};
const defaults = {
  machines:{name:"Station",process_time:1,parallel_units:1,downtime_minutes:[],process_time_schedule:[]},
  services:{id:"Freight",pickups:[],transit:0,cents:0},
  orders:{id:"Order",quantity:1,release:0,promise:30,pack:0,services:[]},
  changes:{station:"",kind:"parallel",value:2,cents:0}
};
function element(tag, value="", cls="") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = value;
  return node;
}
function makeField(item,key,title) {
  const label = element("label",title);
  const input = element(key === "kind" ? "select" : "input");
  if (key === "kind") for (const k of ["parallel","faster"]) input.add(new Option(k,k));
  const schedule = key === "process_time_schedule";
  const list = Array.isArray(item[key]);
  const numeric = typeof item[key] === "number" || item[key] === null;
  if (numeric) { input.type="number"; input.step="any"; }
  if (schedule || list) label.className = "wide";
  input.value = schedule ? JSON.stringify(item[key]) : list ? item[key].join(", ") : item[key] ?? "";
  input.oninput = () => {
    const v = input.value.trim();
    input.setCustomValidity("");
    if (schedule) {
      try {
        const windows = JSON.parse(v);
        if (!Array.isArray(windows)) throw Error();
        item[key] = windows;
      } catch {
        input.setCustomValidity("Use a JSON array of start, end and value windows.");
      }
    } else if (list) {
      const values = v ? v.split(",").map(x=>x.trim()) : [];
      item[key] = key==="services" ? values : values.map(x=>x ? Number(x) : null);
    } else item[key] = numeric ? (v ? Number(v) : null) : v;
  };
  label.append(input);
  return label;
}
function showFields() {
  const body = $(".editor-body");
  body.replaceChildren();
  $('[data-action="source"]').textContent = rawMode ? "Show fields" : "Edit JSON";
  if (rawMode) {
    const raw = element("textarea");
    raw.setAttribute("aria-label","Scenario JSON");
    raw.spellcheck = false;
    raw.value = typeof editing === "string" ? editing : JSON.stringify(editing,null,2);
    body.append(raw);
    return;
  }
  const meta = element("div","","formrow");
  meta.append(makeField(editing,"name","Scenario name"), makeField(editing,"minutes","Shift minutes"));
  body.append(meta);
  for (const [section,[title,fields]] of Object.entries(specs)) {
    const bar = element("div","","bar");
    const add = element("button","+ Add","link");
    add.setAttribute("aria-label","Add to "+title);
    bar.append(element("h3",title),add);
    body.append(bar);
    add.onclick = () => {
      if (!validFields()) return;
      const item = copy(defaults[section]);
      if (section==="changes") item.station = editing.machines[0]?.name || "";
      editing[section].push(item);
      showFields();
    };
    editing[section].forEach((item,i) => {
      const row = element("div","","formrow");
      for (const [key,label] of Object.entries(fields)) row.append(makeField(item,key,label));
      const remove = element("button","Remove","link remove");
      remove.onclick = () => { if (validFields()) { editing[section].splice(i,1); showFields(); } };
      row.append(remove);
      body.append(row);
    });
  }
}
function validFields() {
  return [...document.querySelectorAll(".editor-body input")].every(i => i.reportValidity());
}
$("#editor").addEventListener("cancel", () => { if (dirty) pending(); else status(); });
function openEditor(input) {
  editing = copy(input);
  rawMode = typeof editing === "string";
  $("#editor-error").textContent = "";
  showFields();
  $("#editor").showModal();
}
async function toggleSource() {
  if (!validFields()) return;
  if (rawMode) {
    const raw = $("textarea").value;
    try {
      const response = await post("/view",raw);
      const html = new DOMParser().parseFromString(await response.text(),"text/html");
      editing = JSON.parse(html.querySelector("#scenario").textContent);
      $("#editor-error").textContent = "";
    } catch (e) {
      $("#editor-error").textContent = e.message;
      return;
    }
  }
  rawMode = !rawMode;
  showFields();
}
async function loadExample(name) {
  try {
    const response = await fetch("/api/examples/"+name);
    if (!response.ok) throw Error("Example unavailable.");
    await run(await response.json());
  } catch(e) { status(e.message,"error"); }
}
document.addEventListener("input", e => {
  if (["pickup","charge"].includes(e.target.id)) quickInput();
});
document.addEventListener("change", async e => {
  const target = e.target;
  if (target.id==="example" && target.value!=="custom") loadExample(target.value);
  if (target.id==="order" && !dirty) run(committed,{plan:$("#inspection").dataset.id,order:target.value});
  if (target.id==="file" && target.files.length) {
    const file = target.files[0];
    target.value = "";
    if (file.size > 65536) return status("Scenario exceeds 64 KiB","error");
    const raw = await file.text();
    openEditor(raw);
    await run(raw);
  }
});
document.addEventListener("click", e => {
  if (busy) return;
  const row = e.target.closest("[data-plan]");
  if (row && !dirty) return run(committed,{plan:row.dataset.plan,order:$("#order")?.value||0});
  const btn = e.target.closest("button");
  if (!btn) return;
  if (btn.hasAttribute("data-close")) { btn.closest("dialog").close(); if(dirty) pending(); else status(); return; }
  if (btn.dataset.download) return download(btn.dataset.download);
  switch(btn.dataset.action) {
    case "notes": case "export": $("#"+btn.dataset.action).showModal(); break;
    case "import": $("#file").click(); break;
    case "undo": run(dirty ? committed : historyStack.at(-1),{undo:!dirty}); break;
    case "reset": loadExample($("#example").value==="shift" ? "shift" : "teaching"); break;
    case "edit": openEditor(draft); break;
    case "clone": {
      const clone = copy(draft);
      clone.name = clone.name.slice(0,30)+" copy";
      run(clone,{clone:true});
      break;
    }
    case "run": run(draft); break;
    case "earlier": {
      const field = $("#pickup");
      field.value = (Number(field.value)-1).toFixed(3);
      quickInput();
      run(draft);
      break;
    }
    case "apply": if (validFields()) run(rawMode ? $("textarea").value : editing); break;
    case "source": toggleSource(); break;
  }
});
decorate();
status();
