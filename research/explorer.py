"""Rebuild the self-contained service audit after running study.py (standard library)."""

import csv
import json
import re
from collections import defaultdict
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SAMPLES = {
    "Sales windows": {
        "March": ("March · all stores", "All recorded units across products."),
        "February": ("February · all stores", "Earlier window with the same stores and products."),
        "continuous": ("March · continuous stores", "Only stores with positive sales every day."),
        "basket": ("March · ten products", "Only the ten highest-volume products in February."),
        "median": (
            "March · imputed zeros",
            "Each zero replaced by the store’s lower median positive February day.",
        ),
    },
    "Allocation tests": {
        "reverse": ("Reverse tie order", "March volumes with store priority reversed for ties."),
        "shock": ("Late shortage", "March’s entire shortage pushed to the latest possible dates."),
    },
    "Service targets": {
        f"target{q}": (
            f"March · {q}% target",
            "March volumes with the shortage recalculated for this target.",
        )
        for q in (90, 95, 97, 99)
    },
    "Volume tests": {
        f"scale{k}": (
            f"March · {k}× volume",
            f"Every March store-day multiplied by {k}. Store count stays constant.",
        )
        for k in (2, 5, 10)
    },
}
RULES = ("daily", "carry", "guard")


def results(name):
    with (ROOT / "results" / f"{name}.csv").open(encoding="utf-8-sig", newline="") as src:
        for record in csv.DictReader(src):
            sample = record.pop("sample")
            rule = record.pop("rule")
            store = record.pop("store", "")
            if store and not re.fullmatch(r"STR-[0-9]+", store):
                raise ValueError(f"Unexpected store code {store!r}")
            fields = {
                k: (float(v) if "." in v else int(v)) if v else None for k, v in record.items()
            }
            yield sample, rule, store, fields


def build():
    data = {}
    choices = []
    for group, samples in SAMPLES.items():
        choices.append(f'<optgroup label="{escape(group)}">')
        for sample, (title, note) in samples.items():
            choices.append(f'<option value="{sample}">{escape(title)}</option>')
            data[sample] = {"note": note, "summary": {}, "stores": defaultdict(dict)}
        choices.append("</optgroup>")

    for sample, rule, _, row in results("service"):
        if sample in data:
            data[sample]["summary"][rule] = row
    for sample, rule, store, row in results("stores"):
        if sample in data:
            data[sample]["stores"][store][rule] = row

    for sample, case in data.items():
        for rule in RULES:
            totals = case["summary"][rule]
            rows = [s[rule] for s in case["stores"].values() if s[rule]["units"]]
            if (
                len(rows) != totals["n"]
                or sum(s["units"] for s in rows) != totals["units"]
                or sum(s["missed"] for s in rows) != totals["failed"]
                or sum(s["lost"] for s in rows) != totals["lost"]
                or sum(s["repair"] for s in rows) != totals["reserve"]
            ):
                raise ValueError(f"Inconsistent study outputs for {sample} / {rule}")
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    html = PAGE.replace("@@SAMPLES@@", "\n".join(choices)).replace("@@DATA@@", payload)
    (ROOT / "explorer.html").write_text(html, encoding="utf-8")


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>Store service under shortage · Interactive audit</title>
<style>
:root{
  --ink:#192e3d;--sub:#4c606c;--rule:#d8e0df;--paper:#fff;--faint:#f4f7f6;
  --daily:#af4320;--carry:#006c65;--guard:#505591;--tint:#e7f4f0
}
*{box-sizing:border-box}
body{margin:0;color:var(--ink);background:var(--faint);font:15px/1.48 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
main,footer{max-width:1220px;margin:auto;padding:0 32px}
h1,h2,h3,p,dl,dd,figure{margin:0}
h1{font:normal clamp(31px,4vw,47px)/1.13 Georgia,serif;letter-spacing:-.032em}
h2{font-size:19px;line-height:1.28;letter-spacing:-.023em}
small,.small,footer,figcaption{font-size:13px;color:var(--sub)}
a{color:var(--carry);text-underline-offset:3px}
button,select{font:inherit;cursor:pointer;background:white;border:1px solid #aebdbc;border-radius:6px;color:var(--ink);padding:8px 10px;min-height:38px}
select{max-width:100%;font-weight:550}
button:hover,select:hover{border-color:var(--carry);background:var(--tint)}
button:disabled{opacity:.45;cursor:default;background:white;border-color:var(--rule)}
:focus-visible{outline:3px solid #2567ae;outline-offset:3px}
header,.overline,.row,.keys,.controls{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.overline{border-top:4px solid var(--ink);padding:17px 0 0;color:var(--carry)}
.eyebrow,.overline{font-size:11px;font-weight:700;letter-spacing:.13em;text-transform:uppercase}
.overline span:last-child{color:var(--sub)}
header{padding:18px 0;align-items:flex-end}
header p{margin-top:7px;color:var(--sub);max-width:68ch}
header label{display:grid;gap:5px;width:min(100%,290px)}
header select{font-size:16px;padding:10px}
#window{font-weight:650;margin-right:8px}
.summary{background:var(--ink);color:white;margin:14px 0 16px;border-radius:11px;padding:18px 0 13px}
dl{display:grid;grid-template-columns:repeat(5,1fr)}
dl div{padding:0 22px}
dl div+div{border-left:1px solid #445664}
dt{color:#d7e2e8;font-size:13px}
dd{font-size:clamp(23px,2.4vw,31px);line-height:1.3;font-weight:550;letter-spacing:-.03em}
dl div:last-child dd{color:#97e7d6}
.summary p{margin:12px 22px 0;border-top:1px solid #445664;padding-top:10px;color:#dfebec;font-size:13px}
.card{background:var(--paper);border:1px solid var(--rule);border-radius:11px;padding:21px;min-width:0}
.comparison{display:grid;grid-template-columns:minmax(0,1.58fr) minmax(365px,1fr);gap:16px}
.keys{font-size:13px;gap:15px}
.daily{color:var(--daily)}.carry{color:var(--carry)}.guard{color:var(--guard)}
.shape{display:inline-block;width:10px;height:10px;background:currentColor;margin-right:5px}
.daily .shape{border-radius:50%}
.line{display:inline-block;width:20px;vertical-align:middle;border-top:2px dashed var(--ink);margin-right:5px}
#plot{margin:10px 0 2px;cursor:crosshair;touch-action:pan-y}
svg{display:block;width:100%;height:265px}
.controls{margin:14px 0 9px;justify-content:flex-start;gap:6px}
.controls span{margin-left:auto}
.controls button{font-size:18px;line-height:1;padding:6px 10px}
table{width:100%;border-collapse:collapse;text-align:right;font-size:14px;white-space:nowrap}
th,td{font-weight:400;padding:9px 5px;border-bottom:1px solid var(--rule)}
th:first-child,td:first-child{text-align:left;padding-left:0}
th:last-child,td:last-child{padding-right:0}
thead th{font-weight:600;color:var(--sub);font-size:13px}
tbody tr:last-child>*{border-bottom:0}
#detail th,#detail td{padding-top:5px;padding-bottom:5px;font-size:13px}
#detail tbody th,.policies thead th{font-weight:650}
.policies{margin:9px 0}
.policies tr:nth-child(3){background:var(--faint)}
.policies tr:nth-child(3)>*{font-weight:650}
#reading{margin:11px 0 12px;border-left:3px solid var(--carry);padding:10px 12px;background:var(--tint);font-size:14px}
.notes{display:grid;gap:7px}
.reserve{margin-top:16px;display:grid;grid-template-columns:1.3fr 1.65fr 1fr;align-items:center;gap:24px}
.reserve p{margin-top:6px}
.reserve strong{font-size:20px;font-weight:600}
.reserve .online{border-left:1px solid var(--rule);padding-left:22px}
.reserve .online b{display:block}
.reserve .online strong{font-size:28px;display:block;line-height:1.25}
details{margin-top:16px}
summary{cursor:pointer;font-weight:600;font-size:16px}
summary::marker{color:var(--carry)}
details p{margin-top:10px;max-width:94ch}
.scroll{overflow:auto;margin-top:8px}
#all th,#all td{padding:8px}
#all th:first-child,#all td:first-child{position:sticky;left:0;background:white;box-shadow:1px 0 var(--rule)}
#all thead tr:first-child th[colspan]{text-align:center}
#all [colspan],#all tr:nth-child(2) th:nth-child(3n+1),#all tbody td:nth-child(3n+4){border-left:1px solid var(--rule)}
#all tbody tr:hover>*{background:var(--faint)}
#all td.miss{background:#ffede5;font-weight:650;color:#8b3314}
footer{padding-top:24px;padding-bottom:34px}
footer p{max-width:112ch}
footer p+p{margin-top:8px}
@media(max-width:980px){
  .comparison{grid-template-columns:1fr}
  .reserve{grid-template-columns:1fr 1.4fr}
  .reserve .online{grid-column:1/-1;border-left:0;padding:0;border-top:1px solid var(--rule);padding-top:14px}
  .reserve .online strong{font-size:22px}
  dl div{padding:0 14px}
}
@media(max-width:710px){
  main,footer{padding-left:15px;padding-right:15px}
  .overline{font-size:10px;letter-spacing:.09em}
  header{padding:14px 0}
  header label{width:100%}
  dl{grid-template-columns:1fr 1fr;row-gap:14px}
  dl div:nth-child(odd){border:0}
  dl div:last-child{grid-column:1/-1;display:flex;align-items:center;gap:12px}
  .summary p{margin:10px 14px 0}
  .card{padding:15px}
  .reserve{grid-template-columns:1fr;gap:12px}
  .controls span{width:100%;margin-left:0}
  th,td{padding:9px 3px}
  table{font-size:13px}
  .policies thead th{font-size:12px}
  .controls button,.controls select{min-height:44px}
  .keys{gap:10px}
}
@media(max-width:380px){
  .card{padding:12px}
  .policies th,.policies td,#detail th,#detail td{font-size:11px}
}
@media print{
  body{background:white}
  main,footer{padding:0}
  .card{break-inside:avoid}
  .comparison{display:block}
  .summary,.summary *{color:var(--ink)!important;background:white}
  .controls button{display:none}
  .scroll{overflow:visible}
  #all th,#all td{font-size:9px;padding:4px 2px}
  #store-table{break-inside:auto}
}
</style>
</head>
<body>
<main>
<div class="overline"><span>Supply chain research</span><span>Store service audit</span></div>
<header>
  <div>
    <h1>Who falls below the fill target?</h1>
    <p>Published sales from an unnamed retailer stand in for requests.<br>Shortages, allocations and purchases are simulated.</p>
  </div>
  <label><span class="eyebrow">Experiment</span>
    <select id="sample">@@SAMPLES@@</select>
  </label>
</header>
<noscript>Enable JavaScript to display these locally embedded results.</noscript>
<p class="small" role="status"><span id="window"></span> <span id="note"></span></p>
<section class="summary" aria-label="Before reserve purchases">
  <dl>
    <div><dt>Requested units</dt><dd id="units"></dd></div>
    <div><dt>Planned shortage</dt><dd id="short"></dd></div>
    <div><dt>Network fill</dt><dd id="fill"></dd></div>
    <div><dt>Store target</dt><dd id="target"></dd></div>
    <div><dt>Possible failures</dt><dd id="range"></dd></div>
  </dl>
  <p id="bounds"></p>
</section>
<div class="comparison">
  <figure class="card">
    <div class="row">
      <h2>Fill by store</h2>
      <div class="keys">
        <b class="daily"><i class="shape"></i>Daily</b>
        <b class="carry"><i class="shape"></i>Carry</b>
        <span><i class="line"></i><span id="line-label"></span></span>
      </div>
    </div>
    <div id="plot" role="slider" tabindex="0" aria-label="Store rank by daily fill"
      aria-valuemin="1" aria-describedby="hint">
      <svg id="chart" aria-hidden="true"></svg>
    </div>
    <figcaption id="hint">Stores ranked by daily fill, lowest first. Choose a point or use the arrow keys to inspect a store. <a href="#store-table" id="view-all">Full table</a></figcaption>
    <div class="controls">
      <button id="prev" type="button" aria-label="Previous store">←</button>
      <select id="store" aria-label="Inspect store"></select>
      <button id="next" type="button" aria-label="Next store">→</button>
      <span class="small" id="info"></span>
    </div>
    <table id="detail" aria-label="Selected store results">
      <thead><tr><th scope="col">Policy</th><th scope="col">Fill</th><th scope="col">Lost</th><th scope="col">Repair</th><th scope="col">Result</th></tr></thead>
      <tbody></tbody>
    </table>
  </figure>
  <section class="card">
    <h2>Allocation results</h2>
    <table class="policies" aria-label="Service metrics by policy">
      <thead><tr><th scope="col">Measure</th><th scope="col" class="daily">Daily</th><th scope="col" class="carry">Carry</th><th scope="col" class="guard">Guard</th></tr></thead>
      <tbody id="metrics"></tbody>
    </table>
    <p id="reading" aria-live="polite"></p>
    <div class="small notes">
      <p><b>Any loss</b> counts stores missing even one unit. <b>Below target</b> counts only stores strictly below the target at the end. Equality passes.</p>
      <p><b>Worst fill</b> is the lowest store rate. <b>Repair</b> counts extra units needed in hindsight to bring each failing store up to target, keeping assigned losses in place.</p>
      <p><b>Daily</b> divides available units proportionally each day. <b>Carry</b> assigns each loss to the eligible store furthest below its running loss quota. <b>Guard</b> also buys extra units, so its supply differs.</p>
    </div>
  </section>
</div>
<section class="card reserve">
  <div>
    <h2>Reserve capacity</h2>
    <p class="small">With all dates known, how many extra units protect every store? Total is the minimum over the period. Peak is the smallest daily capacity that suffices.</p>
  </div>
  <table aria-label="Minimum reserve with advance knowledge">
    <thead><tr><th scope="col">Target checked</th><th scope="col">Total</th><th scope="col">Peak / day</th></tr></thead>
    <tbody id="reserve"></tbody>
  </table>
  <div class="online">
    <b class="guard">Guard purchases</b>
    <strong id="bought"></strong>
    <p class="small">Uses only requests seen so far. Protects each store’s cumulative fill at every daily cutoff.</p>
  </div>
</section>
<details class="card" id="store-table">
  <summary id="all-label">All stores</summary>
  <p class="small">In chart order. Allowance is the largest whole-unit loss that still passes. Bold shaded fill rates fall below target. Decisions use exact counts before rounding.</p>
  <div class="scroll" tabindex="0" role="region" aria-label="Scroll to see all store metrics">
    <table id="all" aria-labelledby="all-label">
      <thead>
        <tr><th rowspan="2" scope="col">Store</th><th rowspan="2" scope="col">Units</th><th rowspan="2" scope="col">Allowance</th>
          <th colspan="3" scope="colgroup" class="daily">Daily</th><th colspan="3" scope="colgroup" class="carry">Carry</th><th colspan="3" scope="colgroup" class="guard">Guard</th></tr>
        <tr><th>Fill</th><th>Lost</th><th>Repair</th><th>Fill</th><th>Lost</th><th>Repair</th><th>Fill</th><th>Lost</th><th>Repair</th></tr>
      </thead>
      <tbody></tbody>
    </table>
  </div>
</details>
<details class="card">
  <summary>How to read the audit</summary>
  <p>Fill is the percentage of requested units served. Network fill weights stores by volume. The failure count gives each store equal weight. Shortages follow the change in the network’s cumulative whole-unit allowance each day, except in the late shortage test.</p>
  <p>A store requesting 120 units can lose two at a 98% target. Losing a third puts it below target. To maximize failures with only the total shortage known, spend losses on the smallest failure thresholds first. To minimize failures, use the available supply to cover the smallest passing requirements first.</p>
  <p>Those bounds ignore dispatch dates. The reserve calculations respect daily request volumes and shortage timing. The end test checks the final cumulative fill. The daily test checks cumulative fill through each date, including the last. Unused daily standby capacity expires.</p>
  <p>Repair measures how far a particular allocation fell short after the fact. It does not imply a late delivery could fix a past miss. Guard replenishes before the daily cutoff. A matching total for Guard and the advance plan in one case does not guarantee equal performance in other cases.</p>
</details>
</main>
<footer>
  <p>Adapted from Jimmy Smith (2026), <a href="https://doi.org/10.17632/27x8mjm8k4.1">Retail Transactions and Stocks Data, version 1</a>, Mendeley Data. Data and adaptations licensed under <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. No endorsement implied.</p>
  <p>Nonreturn sales were aggregated by store and day, with zeros for absent sales. A zero can reflect a reporting gap. Volumes pool products and do not establish true demand or any company’s actual service levels.</p>
</footer>
<script>
const data = @@DATA@@;
const $ = id => document.getElementById(id);
const set = (id, value) => $(id).textContent = value;
const fmt = n => n.toLocaleString("en-US");
const pct = (n, digits=3) => n.toFixed(digits) + "%";
const names = {daily:"Daily",carry:"Carry",guard:"Guard"};
const rules = Object.keys(names);
let stores, selected, target, step, left;

function loadSample(){
  const sample = $("sample").value;
  const {note,summary,stores:detail} = data[sample];
  const {daily:d,carry:c,guard:g} = summary;
  target = d.target;
  const month = sample==="February" ? "Feb" : "Mar";
  set("window",month+" 1–28, 2026  ·  "+d.n+" stores");
  set("note",note);
  set("units",fmt(d.units));
  set("short",fmt(d.planned));
  set("fill",pct(d.fill,4));
  set("target",target+"%");
  set("line-label",target+"% target");
  set("range",d.lower+"–"+d.upper+" of "+d.n);
  set("bounds","Daily and Carry share the same requests and shortage. With only store totals and "+
    fmt(d.lost)+" lost units known, anywhere from "+d.lower+" to "+d.upper+
    " stores could fall below target. This range ignores dispatch dates.");
  const measures = [
    ["Lost units","lost",fmt],["Any loss","touched",fmt],["Below target","failed",fmt],
    ["Worst fill","worst",v=>pct(v)],["Repair units","reserve",fmt],["Network fill","fill",v=>pct(v,4)]
  ];
  $("metrics").innerHTML = measures.map(([title,key,format]) =>
    '<tr><th scope="row">'+title+'</th>'+rules.map(rule =>
      '<td>'+format(summary[rule][key])+'</td>').join("")+'</tr>').join("");
  const gap = c.failed-d.failed;
  const change = gap===0 ? "Daily and Carry have the same number of failures." :
    "With Carry, "+Math.abs(gap)+(gap>0 ? " more" : " fewer")+" store"+(Math.abs(gap)===1?" falls":"s fall")+
    " below "+target+"% than with Daily.";
  set("reading",change+" The lowest fill "+
    (d.worst===c.worst?"stays at "+pct(c.worst)+".":(c.worst>d.worst?"rises":"falls")+
      " from "+pct(d.worst)+" to "+pct(c.worst)+"."));
  $("reserve").innerHTML = [
    ["Period end",d.timed_min,d.final_peak],["Every cutoff",d.prefix_min,d.prefix_peak]
  ].map(([label,total,peak])=>'<tr><th scope="row">'+label+'</th><td><strong>'+fmt(total)+
    '</strong></td><td><strong>'+fmt(peak)+'</strong></td></tr>').join("");
  set("bought",fmt(g.bought)+" units");

  stores = Object.entries(detail).filter(([,s])=>s.daily.units)
    .map(([id,s])=>({id,...s})).sort((a,b)=>a.daily.fill-b.daily.fill || a.id.localeCompare(b.id));
  set("all-label","All "+stores.length+" stores · fill, losses and repair");
  $("all").tBodies[0].innerHTML = stores.map(s=>'<tr><th scope="row">'+s.id+
    '</th><td>'+fmt(s.daily.units)+'</td><td>'+fmt(s.daily.allowance)+'</td>'+
    rules.map(k=>'<td class="'+(s[k].missed?"miss":"")+'">'+pct(s[k].fill)+'</td><td>'+
      fmt(s[k].lost)+'</td><td>'+fmt(s[k].repair)+'</td>').join("")+'</tr>').join("");
  $("store").innerHTML = stores.map((s,i)=>'<option value="'+i+'">'+s.id+'</option>').join("");
  $("plot").setAttribute("aria-valuemax",stores.length);
  selectStore(0);
}

function selectStore(index){
  selected = Math.min(stores.length-1,Math.max(0,index));
  const s = stores[selected];
  $("store").value = selected;
  $("prev").disabled = selected===0;
  $("next").disabled = selected===stores.length-1;
  set("info",fmt(s.daily.units)+" units  ·  "+fmt(s.daily.allowance)+" allowed losses");
  $("plot").setAttribute("aria-valuenow",selected+1);
  $("plot").setAttribute("aria-valuetext",s.id+", Daily "+pct(s.daily.fill)+", Carry "+pct(s.carry.fill));
  $("detail").tBodies[0].innerHTML = rules.map(k=>
    '<tr><th scope="row" class="'+k+'">'+names[k]+'</th><td>'+pct(s[k].fill)+'</td><td>'+
      fmt(s[k].lost)+'</td><td>'+fmt(s[k].repair)+'</td><td>'+(s[k].missed?"Below":"Pass")+
    '</td></tr>').join("");
  draw();
}

function draw(){
  const chart = $("chart");
  const width = chart.clientWidth, height = chart.clientHeight;
  const top = 14, bottom = height-29;
  const low = Math.min(...stores.flatMap(s=>[s.daily.fill,s.carry.fill]),target);
  const high = Math.max(...stores.flatMap(s=>[s.daily.fill,s.carry.fill]),target);
  const tick = [0.1,0.2,0.5,1,2,3,5,10,20].find(v=>v*5 >= high-low);
  const min = target - tick*Math.ceil((target-low)/tick);
  const max = Math.min(100,target + tick*Math.ceil((high-target)/tick));
  left = tick<1 ? 50 : 41;
  step = (width-left-11)/stores.length;
  const x = i=>left+(i+.5)*step;
  const y = v=>top+(bottom-top)*(max-v)/(max-min||1);
  const radius = Math.max(2.5,Math.min(4.5,step*.31));
  let svg = '<rect x="'+(x(selected)-step/2)+'" y="3" width="'+step+
    '" height="'+(bottom+6)+'" rx="3" fill="#dee8eb"/>';
  const labels = new Set([max,target,min]);
  for(let i=1;min+i*tick<max-0.00001;i++){
    const v = min+i*tick;
    if(Math.abs(y(max)-y(v))>19 && Math.abs(y(target)-y(v))>19) labels.add(v);
  }
  for(const v of labels){
    const t = v===target;
    svg+='<line x1="'+left+'" x2="'+(width-3)+'" y1="'+y(v)+'" y2="'+y(v)+
      '" stroke="'+(t?'#192e3d" stroke-width="1.5" stroke-dasharray="5 4':'#dce4e4')+'"/>'+
      '<text x="'+(left-6)+'" y="'+(y(v)+4)+'" text-anchor="end" font-size="12" fill="'+
      (t?'#192e3d" font-weight="700':'#4c606c')+'">'+Number(v.toFixed(1))+'%</text>';
  }
  stores.forEach((s,i)=>{
    const cx=x(i), daily=y(s.daily.fill), carry=y(s.carry.fill);
    const r = i===selected ? radius+1 : radius;
    const coincident = Math.abs(daily-carry)<r*2;
    const dr = coincident ? r+1.6 : r;
    const cr = coincident ? r*.68 : r;
    svg+='<line x1="'+cx+'" x2="'+cx+'" y1="'+daily+'" y2="'+carry+
      '" stroke="#a3b6bc" stroke-width="1.5"/>'+
      '<circle cx="'+cx+'" cy="'+daily+'" r="'+dr+'" fill="var(--daily)" stroke="white"/>'+
      '<rect x="'+(cx-cr)+'" y="'+(carry-cr)+'" width="'+(cr*2)+'" height="'+(cr*2)+
      '" fill="var(--carry)" stroke="white" stroke-width=".8"/>';
    if(i===0 || (i+1)%(width<490 ? 10 : 5)===0){
      svg+='<text x="'+cx+'" y="'+(height-5)+'" text-anchor="middle" fill="#4c606c" font-size="12">'+(i+1)+'</text>';
    }
  });
  chart.innerHTML=svg;
}

$("plot").addEventListener("click",ev=>{
  selectStore(Math.floor((ev.clientX-$("chart").getBoundingClientRect().left-left)/step));
  $("plot").focus({preventScroll:true});
});
$("plot").addEventListener("keydown",ev=>{
  const dest={ArrowLeft:selected-1,ArrowRight:selected+1,ArrowUp:selected+1,
    ArrowDown:selected-1,Home:0,End:stores.length-1};
  if(Object.hasOwn(dest,ev.key)){ ev.preventDefault(); selectStore(dest[ev.key]); }
});
$("prev").onclick=()=>selectStore(selected-1);
$("next").onclick=()=>selectStore(selected+1);
$("store").onchange=ev=>selectStore(Number(ev.target.value));
$("sample").onchange=loadSample;
$("view-all").onclick=()=>{ $("store-table").open=true; $("all-label").focus(); };
loadSample();
new ResizeObserver(draw).observe($("chart"));
</script>
</body>
</html>
"""


if __name__ == "__main__":
    build()
