"""Build the offline M5 comparison from the aggregate replay, using only stdlib."""

import csv
import json
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCENARIOS = ("base", "spare10", "spare50", "reverse", "exact")
DEPTS = ("FOODS_1", "FOODS_2", "FOODS_3", "HOBBIES_1", "HOBBIES_2", "HOUSEHOLD_1", "HOUSEHOLD_2")
FIELDS = (
    "n",
    "units",
    "planned",
    "daily_failed",
    "daily_repair",
    "daily_worst",
    "carry_failed",
    "carry_repair",
    "carry_worst",
)
RESERVE = ("end_total", "end_peak", "prefix_total", "prefix_peak", "guard_total", "guard_peak")


def read_pairs(path):
    """Keep the seven original departments in the 68 planned comparison windows."""
    cases = {s: {} for s in SCENARIOS}
    windows = {}
    volumes = {}
    first = date(2011, 2, 7)  # M5 d_10
    with path.open(encoding="utf-8-sig", newline="") as src:
        for record in csv.DictReader(src):
            scenario = record["scenario"]
            block = int(record["block"])
            if record["scope"] != "department" or scenario not in cases or not 1 <= block <= 68:
                continue
            dept = record["dept"]
            key = block, dept
            if dept not in DEPTS or key in cases[scenario]:
                raise ValueError(f"Unexpected or duplicate M5 comparison {scenario} {key}")
            start = first + timedelta(days=28 * (block - 1))
            window = [start.isoformat(), (start + timedelta(days=27)).isoformat()]
            if [record["start"], record["end"]] != window:
                raise ValueError(f"Wrong dates for M5 block {block}")
            windows[block] = window
            size = int(record["n"]), int(record["units"])
            if size != volumes.setdefault(key, size) or not 0 < size[0] <= 10:
                raise ValueError(f"Unmatched store volumes for M5 comparison {key}")
            fields = FIELDS + RESERVE if scenario == "base" else FIELDS
            values = [float(record[k]) if k.endswith("_worst") else int(record[k]) for k in fields]
            cases[scenario][key] = [block, dept, *values]

    series = {}
    for scenario, pairs in cases.items():
        if len(pairs) != 68 * len(DEPTS):
            raise ValueError(f"Incomplete M5 panel for {scenario}. Found {len(pairs)} comparisons")
        series[scenario] = [pairs[k] for k in sorted(pairs)]
    return {
        "columns": ["block", "dept", *FIELDS, *RESERVE],
        "windows": [windows[i] for i in sorted(windows)],
        "depts": DEPTS,
        "series": series,
    }


def build():
    data = read_pairs(HERE.parent / "results" / "m5.csv")
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    (HERE / "explorer.html").write_text(PAGE.replace("@@PAIRS@@", payload), encoding="utf-8")


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>M5 replay · Pricing a store fill target</title>
<style>
:root{
  --paper:#f7f6f1;--ink:#172e35;--muted:#526467;--rule:#d8deda;--sea:#00695d;
  --mist:#e1f3eb;--red:#a53824;--rose:#fcebe4;--blue:#284e83;--sky:#e5ecf7;
  --mono:ui-monospace,"SFMono-Regular",Consolas,monospace
}
*{box-sizing:border-box}
html{scroll-padding-top:80px;color-scheme:light}
body{margin:0;color:var(--ink);background:var(--paper);font:15px/1.45 system-ui,-apple-system,sans-serif;font-variant-numeric:tabular-nums}
main,footer,.wrap{max-width:1230px;margin:auto;padding:0 32px}
h1,h2,h3,p,figure,dl,dd{margin:0}
h1{font:normal clamp(31px,3.8vw,48px)/1.07 Georgia,serif;letter-spacing:-.036em}
h2{font-size:20px;letter-spacing:-.025em;line-height:1.25}
.small,footer,figcaption{font-size:13px;color:var(--muted)}
a{color:var(--sea);text-underline-offset:3px}
code,.mono{font-family:var(--mono)}
button,select,input{font:inherit;cursor:pointer;color:inherit}
button,select{border:1px solid #b7c1bc;border-radius:6px;background:white;padding:9px 10px}
button:enabled:hover,select:hover{border-color:var(--sea);background:var(--mist)}
:focus-visible{outline:3px solid #2066c8;outline-offset:3px}
button:disabled{cursor:default}
.flex{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.notice{position:sticky;top:0;z-index:10;background:var(--ink);color:white;padding:10px 0;font-size:13px}
.notice b{color:#afe8ce}
.eyebrow,.notice span{font-size:11px;font-weight:700;letter-spacing:.11em;text-transform:uppercase}
.eyebrow{color:var(--sea);margin-bottom:6px}
header{margin:25px 0 20px}
header .intro{margin-top:9px;color:var(--muted);max-width:89ch}
.controls{display:grid;grid-template-columns:1.7fr 1.15fr 1fr 1fr auto;align-items:end;gap:12px}
.controls label{display:grid;gap:5px;font-weight:600;font-size:13px}
.controls select{font-size:15px;min-width:0;width:100%;height:43px;font-weight:500}
.controls button{height:43px;background:transparent}
#selection{margin:11px 0 17px;font-size:14px}
#selection strong{color:var(--sea);margin-right:7px}
.cards{display:grid;grid-template-columns:1fr 1.03fr;gap:17px}
.panel{padding:21px 23px;background:white;border:1px solid var(--rule);border-radius:11px;min-width:0}
.introline{margin:6px 0 12px;color:var(--muted);font-size:14px}
#exposure{display:block;color:var(--muted);font-size:13px;margin-top:3px}
table{width:100%;border-collapse:collapse;font-size:14px;text-align:right}
th,td{font-weight:400;padding:8px 6px;border-bottom:1px solid var(--rule)}
th:first-child,td:first-child{text-align:left;padding-left:0}
th:last-child,td:last-child{padding-right:0}
thead th{font-size:13px;color:var(--muted);font-weight:600}
tbody tr:last-child>*{border-bottom:0}
.matrix{border-collapse:separate;border-spacing:5px;table-layout:fixed;margin:2px -5px 9px;width:calc(100% + 10px)}
.matrix th,.matrix td{text-align:center;border:0;padding:0}
.matrix th{font-size:13px;font-weight:550;line-height:1.32;color:var(--muted)}
.matrix th:first-child{text-align:left;width:20%}
.matrix thead th{padding:0 0 4px;vertical-align:bottom}
.matrix button{display:grid;place-content:center;gap:1px;min-height:77px;width:100%;background:#eef1ef;border:2px solid transparent;border-radius:6px;padding:4px 1px;line-height:1.2}
.matrix button strong{font-size:25px;letter-spacing:-.04em;font-weight:610}
.matrix button span{font-size:13px}
.matrix .benefit{color:#005d50;background:var(--mist)}
.matrix .expense{color:#922f1c;background:var(--rose)}
.matrix .mixed{color:var(--blue);background:var(--sky)}
.matrix .reversal{color:white;background:var(--blue)}
.matrix button:enabled:hover{border-color:currentColor;background-color:var(--ink);color:white}
.matrix [aria-pressed=true]{box-shadow:0 0 0 2px var(--ink);border-color:white}
.matrix button:disabled:not(.reversal){background:#f6f7f6;color:#627379}
.callout{font-size:14px;border-left:3px solid var(--blue);background:#f2f5fa;padding:10px 13px}
.callout strong{color:var(--blue)}
#example{border:0;border-bottom:1px solid currentColor;border-radius:0;padding:4px 0 1px;color:var(--blue);font-size:13px;font-weight:600;background:transparent}
#example:hover{background:var(--sky)}
#matrix-note{margin-top:10px}
#matrix-link{font-weight:600}
.price{margin-top:10px;display:grid;gap:3px}
.price label{font-size:14px;font-weight:600}
.price output{font-size:19px;color:var(--sea);font-weight:700}
.price input{width:100%;height:27px;margin:0;accent-color:var(--sea)}
.price .ticks{margin-top:-4px;font-size:12px;color:var(--muted)}
#charges{margin:4px 0 8px;white-space:nowrap}
#charges tbody tr:last-child>*{border-top:2px solid var(--ink);font-weight:660}
#charges td:last-child{font-weight:650}
.better{color:var(--sea)}.worse{color:var(--red)}
#costPlot{height:114px;width:100%;display:block}
#verdict{font-weight:650;font-size:15px;margin-top:8px}
#switch{font-size:13px;color:var(--muted);margin-top:3px}
.reserve,.ledger{margin-top:17px}
.reserve:not([hidden]){display:grid;grid-template-columns:1fr 1.45fr;gap:24px;align-items:center}
.reserve p{margin:7px 0 0}
.reserve td{font-weight:600}
.reserve th:first-child{width:28%}
.ledger .flex{margin-bottom:10px}
#clear{font-size:13px;padding:6px 10px}
#clear:disabled{opacity:.55}
.scroll{overflow:auto;max-height:465px;margin-top:12px;isolation:isolate;border-top:1px solid var(--rule)}
#detail{white-space:nowrap;font-size:13px}
#detail td,#detail th{padding:8px 9px}
#detail thead{position:sticky;top:0;z-index:2;background:#f0f3f1}
#detail th:first-child{position:sticky;left:0;background:#f0f3f1;box-shadow:1px 0 var(--rule)}
#detail tbody th{font:12px var(--mono);text-align:left}
#detail .group{border-left:1px solid var(--rule)}
#detail tbody tr:hover>*{background:#f5f8ee}
#detail th[colspan]{text-align:center}
details{margin-top:22px;max-width:96ch}
summary{font-size:16px;font-weight:600;cursor:pointer}
details p{margin-top:10px}
footer{padding-top:20px;padding-bottom:32px}
footer p{max-width:112ch}
footer p+p{margin-top:7px}
@media(max-width:980px){
  .cards{grid-template-columns:1fr}
  .controls{grid-template-columns:repeat(2,minmax(0,1fr)) auto}
  .controls label:first-child{grid-column:span 2}
  .controls label:nth-child(2){grid-column:1/2;grid-row:2}
  .controls label:nth-child(3){grid-column:2/3;grid-row:2}
  .controls label:nth-child(4){grid-column:3/4;grid-row:2}
  .controls button{grid-row:1;grid-column:3}
  .reserve:not([hidden]){grid-template-columns:1fr;gap:12px}
  .notice span{display:none}
}
@media(max-width:620px){
  main,footer,.wrap{padding-left:14px;padding-right:14px}
  .notice{font-size:12px;padding:9px 0}
  header{margin:17px 0 14px}
  .controls{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
  .controls label:nth-child(2){grid-row:2;grid-column:1}
  .controls label:nth-child(3){grid-row:3;grid-column:1}
  .controls label:nth-child(4){grid-row:3;grid-column:2}
  .controls button{grid-row:2;grid-column:2}
  .controls select{font-size:14px}
  .panel{padding:16px 13px}
  .matrix th,.matrix button span{font-size:12px}
  .matrix button strong{font-size:22px}
  .matrix button{min-height:69px}
  .matrix th:first-child{width:19%}
  #selection strong{display:block}
  #charges,#charges th,.reserve table,.reserve th{font-size:12px}
  #charges td,#charges th{padding:7px 2px}
  .price label{font-size:13px}
  .price output{font-size:17px}
  .reserve td,.reserve th{padding:7px 3px}
}
@media(max-width:380px){
  #charges,#charges th,.reserve table,.reserve th{font-size:11px}
  .matrix th{font-size:11px}
}
@media print{
  .notice{position:static;background:white;color:var(--ink)}
  .notice b{color:var(--ink)}
  .panel{break-inside:avoid}
  .ledger,.controls button,#matrix-link,.price input,.ticks{display:none}
  .matrix .reversal{color:black}
}
</style>
</head>
<body>
<div class="notice">
  <div class="wrap flex">
    <p><b>Historical Walmart M5 sales.</b> Shortages, service and fees are simulated. No actual Walmart performance is measured.</p>
    <span>Offline research supplement</span>
  </div>
</div>
<main>
<header>
  <div class="eyebrow">M5 replication &nbsp; / &nbsp; 98% store fill target</div>
  <h1>What does a missed target cost?</h1>
  <p class="intro">Daily divides available units proportionally each day. Carry considers earlier losses at each store. Test how often one rule leaves more stores below target but fewer units to make up.</p>
</header>
<noscript>Enable JavaScript to compare these locally embedded results.</noscript>
<section aria-label="Comparison filters" class="controls">
  <label>Scenario
    <select id="scenario">
      <option value="base">Baseline · 2% shortage</option>
      <option value="spare10">More supply · 1.90% shortage</option>
      <option value="spare50">More supply · 1.50% shortage</option>
      <option value="reverse">2% · reverse tie order</option>
      <option value="exact">2% · exact daily shares</option>
    </select>
  </label>
  <label>Department<select id="dept"><option value="">All seven</option></select></label>
  <label>First period<select id="first"></select></label>
  <label>Last period<select id="last"></select></label>
  <button type="button" id="reset">Reset</button>
</section>
<p id="selection" role="status"><strong id="span"></strong> <span id="note"></span><span id="exposure"></span></p>
<div class="cards">
<section class="panel">
  <h2>Count versus depth</h2>
  <p class="introline">Each pair compares Carry with Daily in one department over 28 days. Count stores below 98% and the extra units needed to bring them up to target.</p>
  <table class="matrix" aria-label="Paired differences under Carry compared with Daily">
    <thead><tr><th scope="col">Excess<br>units</th><th scope="col">Fewer<br>failures</th><th scope="col">Same<br>failures</th><th scope="col">More<br>failures</th></tr></thead>
    <tbody id="matrix"></tbody>
  </table>
  <div class="callout">
    <p id="reversal"></p>
    <button id="example" type="button" hidden></button>
  </div>
  <p class="small" id="matrix-note">Select a cell to filter the <a href="#ledger" id="matrix-link">pair table</a> below. Fees always use the full selection above.</p>
</section>
<section class="panel">
  <h2>Which rule costs less?</h2>
  <p class="introline">One excess unit costs one point. Add a fee for every store below target, billed separately in each department and period.</p>
  <div class="price">
    <div class="flex">
      <label for="ratio">Fee per failed store (h/g)</label>
      <output for="ratio" id="price"></output>
    </div>
    <input id="ratio" type="range" min="0" max="30" value="10" step="1">
    <div class="flex ticks" aria-hidden="true"><span>0</span><span>15</span><span>30</span></div>
  </div>
  <table id="charges" aria-label="Totals and changes across the selected pairs">
    <thead><tr><th scope="col">Total</th><th scope="col">Daily</th><th scope="col">Carry</th><th scope="col">Change</th></tr></thead>
    <tbody></tbody>
  </table>
  <figure>
    <figcaption>Carry minus Daily in points, by fee per failure</figcaption>
    <svg id="costPlot" role="img"></svg>
  </figure>
  <div aria-live="polite">
    <p id="verdict"></p>
    <p id="switch"></p>
  </div>
</section>
</div>
<section class="panel reserve" id="reserve">
  <div>
    <h2>Standby requirements</h2>
    <p class="small">The first two plans know all requests in advance. Guard protects cumulative fill each day using only requests seen so far.</p>
    <p class="small">Each pair has its own daily peak. Their sum counts separate commitments across departments and periods. The largest peak belongs to a single pair.</p>
  </div>
  <table aria-label="Reserve capacity for the baseline">
    <thead><tr><th scope="col">Extra supply</th><th scope="col">Period end</th><th scope="col">Every cutoff</th><th scope="col">Guard</th></tr></thead>
    <tbody id="reserveData"></tbody>
  </table>
</section>
<section class="panel ledger" id="ledger" tabindex="-1">
  <div class="flex">
    <h2 id="ledger-title">Pair table</h2>
    <button id="clear" type="button">Show all selected pairs</button>
  </div>
  <p id="pair-summary" class="small" role="status"></p>
  <div class="scroll" tabindex="0" role="region" aria-label="Scroll through department and period results">
    <table id="detail" aria-labelledby="ledger-title">
      <thead>
        <tr><th rowspan="2" scope="col">Period / dept.</th><th rowspan="2" scope="col">Start date</th><th rowspan="2" scope="col">Stores</th><th rowspan="2" scope="col">Units</th><th rowspan="2" scope="col">Short</th>
          <th class="group" colspan="3" scope="colgroup">Daily</th><th class="group" colspan="3" scope="colgroup">Carry</th><th class="group" rowspan="2" scope="col">Fee change</th></tr>
        <tr><th class="group" scope="col">Failures</th><th scope="col">Excess</th><th scope="col">Worst fill</th><th class="group" scope="col">Failures</th><th scope="col">Excess</th><th scope="col">Worst fill</th></tr>
      </thead>
      <tbody></tbody>
    </table>
  </div>
</section>
<details>
  <summary>Definitions and sample construction</summary>
  <p>Each unit sold represents one request for processing capacity in that department. We multiply cumulative requests by the scenario’s shortage rate and round down to whole units. The change since yesterday is today’s shortage. Each rule sees the same requests and shortage in a pair. Balances reset after each 28-day period.</p>
  <p>Daily uses largest remainders to round each store’s proportional allocation. Carry assigns one loss at a time to the eligible store furthest below its running loss quota. Eligibility requires an unallocated request today. The exact daily shares test gives a store its share of each day’s shortage in proportion to its requests that day.</p>
  <p>A failure means a store received strictly less than 98% of requested units over the period. Exactly 98% passes. Excess units are losses beyond each store’s whole-unit allowance, summed without offsetting another store’s unused allowance. A store requesting 120 units can lose two and still pass. Losing five creates one failure and three excess units.</p>
  <p>The paper calls the failure count H and excess units R. Charge h for each failure and g for each excess unit, with g positive. Expressing both fees in units of g gives the displayed score of (h/g) × H + R. The switch point compares the two rules applied uniformly across all selected pairs. Each pair can have a different preferred rule. All fees are hypothetical. The comparison excludes standby purchases, freight and production costs.</p>
  <p>The main sample includes M5 days 10–1,913, split into 68 consecutive periods of 28 days across seven departments. The analysis excludes the separate final check and both pooling exercises. The observations share stores and dates, so their frequencies are descriptive.</p>
  <p>Only stores with positive total volume in a department and period enter its service measures. Zero sales can reflect constrained availability. Sales alone cannot establish unfilled demand.</p>
</details>
</main>
<footer>
  <p><b>Input series</b> &nbsp; Historical Walmart unit sales from the <a href="https://github.com/Mcompetitions/M5-methods">M5 competition</a>, February 7, 2011 to April 24, 2016. Store codes are CA_1–4, TX_1–3 and WI_1–3. Department identifiers follow the original release. This file contains aggregate simulation results.</p>
  <p>S. Makridakis, E. Spiliotis and V. Assimakopoulos (2022), <a href="https://doi.org/10.1016/j.ijforecast.2021.11.013">M5 accuracy competition: Results, findings, and conclusions</a>, <i>International Journal of Forecasting</i> 38(4), 1346–1364.</p>
</footer>
<script>
"use strict";
const panel=@@PAIRS@@;

const $=id=>document.getElementById(id);
const fmt=n=>n.toLocaleString("en-US");
const signed=n=>n>0?"+"+fmt(n):n<0?"−"+fmt(-n):"0";
const tone=n=>n<0?"better":n>0?"worse":"";
const priceWord=n=>fmt(n)+(n===1?" point":" points");
const pct=n=>Number(n.toFixed(3))===98&&n!==98?n+"%":n.toFixed(3)+"%";
const dates=new Intl.DateTimeFormat("en-US",{timeZone:"UTC",year:"numeric",month:"short",day:"numeric"});
const dateLabel=iso=>dates.format(new Date(iso+"T00:00:00Z"));
const explanation={
  base:"Carry tracks 2% of cumulative requests at each store.",
  spare10:"Carry tracks 2% of requests. The planned shortage falls to 1.90%.",
  spare50:"Carry tracks 2% of requests. The planned shortage falls to 1.50%.",
  reverse:"The baseline priority order among stores with tied scores is reversed.",
  exact:"Carry tracks each store’s exact share of each day’s shortage."
};
const directions=["Fewer","Same","More"];
const colors=["benefit","benefit","reversal","benefit","","expense","mixed","expense","expense"];
const pairs={};
for(const [scenario,rows] of Object.entries(panel.series)){
  pairs[scenario]=rows.map(values=>{
    const row=Object.fromEntries(values.map((v,i)=>[panel.columns[i],v]));
    row.count=row.carry_failed-row.daily_failed;
    row.depth=row.carry_repair-row.daily_repair;
    row.cell=4+3*Math.sign(row.depth)+Math.sign(row.count);
    return row;
  });
}
for(const dept of panel.depts) $("dept").add(new Option(dept,dept));
panel.windows.forEach(([start,end],i)=>{
  const prefix=String(i+1).padStart(2,"0")+" · ";
  $("first").add(new Option(prefix+start,i+1));
  $("last").add(new Option(prefix+end,i+1));
});
$("last").value=panel.windows.length;
let selected=[],filtered=[],cell=null,totals={},previous=null;
const sum=key=>selected.reduce((s,p)=>s+p[key],0);
const peak=key=>Math.max(...selected.map(p=>p[key]));
const ratio=()=>Number($("ratio").value);
const difference=(pair,r)=>pair.depth+pair.count*r;

function refresh(ev){
  if(ev) previous=null;
  const scenario=$("scenario").value, dept=$("dept").value;
  if(Number($("first").value)>Number($("last").value)){
    const changedFirst=ev?.target===$("first");
    $(changedFirst?"last":"first").value=$(changedFirst?"first":"last").value;
  }
  const first=Number($("first").value), last=Number($("last").value);
  selected=pairs[scenario].filter(p=>(!dept||p.dept===dept)&&p.block>=first&&p.block<=last);
  cell=null;
  totals={daily_failed:sum("daily_failed"),daily_repair:sum("daily_repair"),
          carry_failed:sum("carry_failed"),carry_repair:sum("carry_repair"),
          count:sum("count"),depth:sum("depth")};
  $("span").textContent=fmt(selected.length)+(selected.length===1?" pair":" pairs")+"  ·  "+
    dateLabel(panel.windows[first-1][0])+" – "+dateLabel(panel.windows[last-1][1])+".";
  $("note").textContent=explanation[scenario];
  $("exposure").textContent="Each rule faces "+fmt(sum("units"))+" requested units and a shortage of "+
    fmt(sum("planned"))+" units across the selected pairs.";
  $("reserve").hidden=scenario!=="base";
  if(scenario==="base"){
    $("reserveData").innerHTML=[["Total units","_total",sum],["Sum of peaks","_peak",sum],["Largest peak","_peak",peak]]
      .map(([label,suffix,compute])=>'<tr><th scope="row">'+label+'</th>'+
        ["end","prefix","guard"].map(k=>'<td>'+fmt(compute(k+suffix))+'</td>').join("")+'</tr>').join("");
  }
  drawMatrix();
  renderLedger();
  price();
}

function drawMatrix(){
  const counts=Array(9).fill(0);
  selected.forEach(p=>counts[p.cell]++);
  const share=n=>(100*n/selected.length).toFixed(1)+"%";
  $("matrix").innerHTML=directions.map((vertical,r)=>
    '<tr><th scope="row">'+vertical+'</th>'+directions.map((horizontal,c)=>{
      const i=3*r+c, n=counts[i];
      const label=horizontal+" failures, "+vertical.toLowerCase()+" excess units, "+n+
        " of "+selected.length+" pairs, "+share(n);
      return '<td><button type="button" class="'+colors[i]+'" data-cell="'+i+
        '" aria-pressed="false" aria-label="'+label+'" aria-controls="ledger" '+
        (n?"":"disabled")+'><strong>'+n+'</strong><span>'+share(n)+'</span></button></td>';
    }).join("")+'</tr>').join("");
  $("reversal").innerHTML='Carry produces more failures and fewer excess units in <strong>'+counts[2]+
    ' of '+selected.length+(selected.length===1?' pair (':' pairs (')+share(counts[2])+
    ')</strong>. The upper-right cell excludes ties.';
  const first=selected.find(p=>p.cell===2);
  $("example").hidden=!previous&&(!first||selected.length===1);
  $("example").textContent=previous?"Restore prior selection":first?
    "Price the first such pair · "+String(first.block).padStart(2,"0")+" / "+first.dept:"";
}

function renderLedger(){
  filtered=selected.filter(p=>cell===null||p.cell===cell);
  for(const btn of $("matrix").querySelectorAll("button")){
    btn.setAttribute("aria-pressed",Number(btn.dataset.cell)===cell);
  }
  $("clear").disabled=cell===null;
  $("matrix-link").textContent=cell===null?"pair table":filtered.length+" matching "+(filtered.length===1?"pair":"pairs");
  const suffix=cell===null?"All outcomes":directions[cell%3]+" failures and "+
    directions[Math.floor(cell/3)].toLowerCase()+" excess units under Carry";
  $("pair-summary").textContent=suffix+". Showing "+filtered.length+" of "+selected.length+
    ". Fees are shown as Carry minus Daily. Worst fill is the lowest store rate in each pair.";
  $("detail").tBodies[0].innerHTML=filtered.map(p=>
    '<tr><th scope="row">'+String(p.block).padStart(2,"0")+" / "+p.dept+
    '</th><td>'+panel.windows[p.block-1][0]+'</td><td>'+p.n+'</td><td>'+fmt(p.units)+
    '</td><td>'+fmt(p.planned)+'</td>'+["daily","carry"].map(k=>
      '<td class="group">'+p[k+"_failed"]+'</td><td>'+fmt(p[k+"_repair"])+'</td><td>'+
      pct(p[k+"_worst"])+'</td>').join("")+'<td></td></tr>').join("");
  document.querySelector(".scroll").scrollTo(0,0);
  priceLedger();
}

function priceLedger(){
  const rows=$("detail").tBodies[0].rows, r=ratio();
  filtered.forEach((p,i)=>{
    const delta=difference(p,r);
    const td=rows[i].lastElementChild;
    td.textContent=signed(delta);
    td.className="group "+tone(delta);
  });
}

function crossing(){
  const {count,depth}=totals;
  if(!count) return depth===0?"Both rules tie for every fee.":"Changing the store fee cannot change the ranking because the failure counts match.";
  const cut=-depth/count;
  const low=count>0?"Carry":"Daily",high=count>0?"Daily":"Carry";
  if(cut<0) return high+" has lower fees for every nonnegative store fee.";
  if(cut===0) return "Fees tie at zero. "+high+" costs less for any positive store fee.";
  const rounded=Number(cut.toFixed(3));
  return "Break-even "+(rounded===cut?"at ":"near ")+(rounded||cut.toPrecision(2))+
    " points per failure. "+low+" costs less below it, "+high+" above.";
}

function price(){
  const r=ratio();
  $("price").textContent=priceWord(r);
  $("ratio").setAttribute("aria-valuetext",priceWord(r)+" per failure");
  const {daily_failed:f,daily_repair:x,carry_failed:g,carry_repair:y}=totals;
  const delta=difference(totals,r);
  $("charges").tBodies[0].innerHTML=[["Failures",f,g],["Excess units",x,y],["Fee points",f*r+x,g*r+y]]
    .map(([label,d,c])=>'<tr><th scope="row">'+label+'</th><td>'+fmt(d)+'</td><td>'+fmt(c)+
      '</td><td class="'+tone(c-d)+'">'+signed(c-d)+'</td></tr>').join("");
  $("verdict").textContent=delta===0?"Both rules cost the same at this fee.":
    (delta<0?"Carry":"Daily")+" costs "+priceWord(Math.abs(delta))+" less at this fee.";
  $("verdict").className=tone(delta);
  $("switch").textContent=crossing();
  drawPrice();
}

function drawPrice(){
  const chart=$("costPlot"), width=chart.clientWidth, height=chart.clientHeight;
  const a=difference(totals,0),b=difference(totals,30);
  const low=Math.min(0,a,b),high=Math.max(0,a,b);
  const left=10+7*Math.max(signed(a).length,signed(b).length);
  const x=v=>left+(width-left-11)*v/30;
  const y=v=>low===high?height*.4:12+(height-41)*(high-v)/(high-low);
  const r=ratio(), delta=difference(totals,r);
  const color=v=>v<0?"#00695d":v>0?"#a53824":"#172e35";
  let svg="";
  for(const v of new Set([0,high,low])){
    if(v!==0&&Math.abs(y(v)-y(0))<15) continue;
    svg+='<line x1="'+left+'" y1="'+y(v)+'" x2="'+x(30)+'" y2="'+y(v)+
      '" stroke="'+(v===0?"#7a8c8a":"#dce4df")+'"/>'+
      '<text font-size="11.5" text-anchor="end" fill="#526467" x="'+(left-6)+'" y="'+(y(v)+4)+'">'+signed(v)+'</text>';
  }
  for(let i=0;i<=30;i+=5){
    svg+='<text font-size="11.5" text-anchor="middle" fill="#526467" x="'+x(i)+
      '" y="'+(height-6)+'">'+i+'</text>';
  }
  const points=a*b<0?[0,-a/totals.count,30]:[0,30];
  for(let i=1;i<points.length;i++){
    const u=points[i-1],v=points[i];
    svg+='<line x1="'+x(u)+'" y1="'+y(difference(totals,u))+'" x2="'+x(v)+
      '" y2="'+y(difference(totals,v))+'" stroke="'+color(difference(totals,(u+v)/2))+'" stroke-width="2.6"/>';
  }
  svg+='<line x1="'+x(r)+'" x2="'+x(r)+'" y1="5" y2="'+(height-22)+
    '" stroke="#526467" stroke-dasharray="3 3"/><circle cx="'+x(r)+'" cy="'+y(delta)+
    '" r="5" stroke="white" stroke-width="1.5" fill="'+color(delta)+'"/>';
  chart.innerHTML=svg;
  chart.setAttribute("aria-label","Cost difference by failure fee. From "+signed(a)+
    " at zero to "+signed(b)+" at 30. At "+r+" the difference is "+signed(delta)+" points.");
}

for(const key of ["scenario","dept","first","last"]) $(key).onchange=refresh;
$("ratio").oninput=()=>{price();priceLedger();};
$("example").onclick=()=>{
  if(previous){
    for(const [key,value] of Object.entries(previous)) $(key).value=value;
    previous=null;
  }else{
    const first=selected.find(p=>p.cell===2);
    previous={dept:$("dept").value,first:$("first").value,last:$("last").value};
    $("dept").value=first.dept;
    $("first").value=$("last").value=first.block;
  }
  refresh();
};
$("matrix").onclick=ev=>{
  const button=ev.target.closest("button");
  if(button&&!button.disabled){
    const value=Number(button.dataset.cell);
    cell=cell===value?null:value;
    renderLedger();
  }
};
$("clear").onclick=()=>{
  cell=null;
  renderLedger();
  $("ledger").focus({preventScroll:true});
};
$("reset").onclick=()=>{
  previous=null;
  $("scenario").value="base";
  $("dept").value="";
  $("first").value="1";
  $("last").value=panel.windows.length;
  $("ratio").value=10;
  refresh();
};
refresh();
new ResizeObserver(drawPrice).observe($("costPlot"));
</script>
</body>
</html>
"""


if __name__ == "__main__":
    build()
