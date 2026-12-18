import {showNetwork} from './network.js'
import {showSchedule} from './schedule.js'
import {showHistory} from './history.js'
import {startImport, editPlan, clearDraft, pendingEdits} from './imports.js'
export {startImport}

export const $ = sel => document.querySelector(sel)
export const initial = JSON.parse($('#initial').textContent)
export const state = {data:initial.input, result:initial.result, origin:'Example · simulated orders & charges', demo:true}
export const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[c])
export const num = (n, digits=0) => n == null ? '—' :
  Number(n).toLocaleString('en-US', {minimumFractionDigits:digits, maximumFractionDigits:digits})
export const money = (cents, currency=state.data.currency) => cents == null ? '—' :
  (cents/100).toLocaleString('en-US',{style:'currency',currency,minimumFractionDigits:cents%100 ? 2 : 0})
const undo = [], baseline=()=>state.result.plans[0], chosen=()=>state.result.plans.find(p=>p.id===state.result.selected)
let view='dispatch', page=0, filter='All', lastRun='', working=0, toastTimer
const label = (key,n) => '<span>'+esc(key)+'</span><strong>'+esc(n)+'</strong>'
const pct = n=>num(n*100,1)+'%'
const duration = s => {
  if(s==null) return '—'
  s=Math.round(s)
  const t=Math.abs(s)
  return (s<0?'−':'')+([Math.floor(t/3600)+'h',Math.floor(t/60)%60+'m',t%60+'s'].filter(x=>x[0]!=='0').join(' ')||'0s')
}
let time, date
function stamp(t, full=false){
  if(t==null) return '—'
  const dt=new Date(t*1000), day=date.format(dt), now=date.format(new Date(state.result.as_of*1000))
  return (full||now!==day ? day+' ' : '')+time.format(dt).replace(/:00$/,'')
}
function status(s){return '<span class="pill '+(s==='On time'?'good':s==='Late'?'bad':'warn')+'">'+esc(s)+'</span>'}
export function toast(message){
  const n=$('#toast')
  clearTimeout(toastTimer)
  n.textContent=message
  n.hidden=false
  toastTimer=setTimeout(()=>{n.hidden=true},5500)
}
export function report(error){
  const host=Array.from(document.querySelectorAll('dialog[open]')).findLast(n=>n.matches(':modal')&&n.id==='mapping')
    || $('#networkEditor[open]') || $('#editor[open]') || $('#detail[open]') || $('#workspace')
  let node=host.querySelector('.failure')
  if(!node){
    node=document.createElement('div')
    node.className='failure notice bad'
    node.setAttribute('role','alert')
    if(host.tagName==='DIALOG') host.querySelector('.cap').after(node)
    else host.prepend(node)
  }
  node.textContent=error.message||String(error)
  node.scrollIntoView({block:'nearest'})
}
function clearErrors(){document.querySelectorAll('.failure').forEach(n=>n.remove())}
export async function api(endpoint,body,download=false){
  clearErrors()
  working++
  const busy=$('#progress')
  busy.hidden=false
  document.body.setAttribute('aria-busy','true')
  try {
    const binary=body instanceof Blob
    const response=await fetch('/api/ops/'+endpoint,{
      method:'POST',headers:{'Content-Type':binary&&!['read-json','network-json'].includes(endpoint)?'application/octet-stream':'application/json'},
      body:binary?body:JSON.stringify(body)
    })
    if(!response.ok){
      const err=await response.json().catch(()=>({detail:'Check the local server and retry.'}))
      throw new Error(Array.isArray(err.detail)?err.detail.map(s=>s.msg||s).join('\n'):err.detail)
    }
    return await (download?response.blob():response.json())
  } finally{
    if(!--working){busy.hidden=true; document.body.setAttribute('aria-busy','false')}
  }
}
export function save(name,blob) {
  const a=document.createElement('a')
  a.href=URL.createObjectURL(blob); a.download=name; a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),30000)
}
export function csv(name,records,columns){
  if(!records.length&&!columns) return toast('No rows in this selection.')
  const keys=columns||Object.keys(records[0])
  const quote=v=>{
    let s=String(v??'')
    if(typeof v==='string' && /^\s*[-+=@]/.test(s)) s="'"+s
    return '"'+s.replaceAll('"','""')+'"'
  }
  const lines=[keys.map(quote).join(','),...records.map(r=>keys.map(k=>quote(r[k])).join(','))]
  save(name,new Blob(['\uFEFF',lines.join('\r\n'),'\r\n'],{type:'text/csv;charset=utf-8'}))
}
export function panel(title,html){
  clearErrors()
  $('#detailTitle').textContent=title
  $('#detailBody').innerHTML=html
  $('#detail').showModal()
  $('#detail').scrollTop=0
}
document.querySelectorAll('dialog').forEach(d=>{
  d.querySelector('[data-close]').onclick=()=>d.close()
  d.addEventListener('close',()=>d.querySelector('.failure')?.remove())
})
function navigate(key){
  clearErrors()
  view=key
  document.querySelectorAll('[data-view]').forEach(n=>n.setAttribute('aria-current',key===n.dataset.view?'page':'false'))
  $('#dispatch').hidden=key!=='dispatch'
  $('#history').hidden=!['production','deliveries'].includes(key)
  $('#network').hidden=key!=='network'
  if(location.hash!=='#'+key) history.replaceState(null,'','#'+key)
  document.title=$('[data-view="'+key+'"]').textContent+' · '+$('.brand').textContent.trim()
  if(key==='network') showNetwork().catch(report)
  else if(key!=='dispatch') Promise.resolve(showHistory(key)).catch(report)
  window.scrollTo(0,0)
}
document.querySelectorAll('[data-view]').forEach(n=>n.onclick=()=>navigate(n.dataset.view))
$('#rates').onclick=()=>navigate('production')
export function stale(){
  const dirty=pendingEdits() || $('#buffer').value!==String(state.data.buffer_min??0)
  $('#banner').hidden=!dirty
  $('#banner').textContent=dirty?'Unapplied changes. Results and downloads still reflect the previous run. Reopen the editor or rerun the buffer to update.':lastRun
  if(!dirty && lastRun) $('#banner').hidden=false
  $('#undo').disabled=!undo.length||dirty
  return dirty
}
function replace(data,result,origin,demo){
  const prev=chosen()
  const p=result.plans.find(x=>x.id===result.selected)
  lastRun=prev && data.orders.length===state.data.orders.length && data.orders.every((o,i)=>o.id===state.data.orders[i].id) && data.currency===state.data.currency
    ? 'Previous selection → current plan   ·   '+prev.label+' → '+p.label+'   ·   '+prev.on_time+' → '+p.on_time+' on time   ·   '+money(prev.total_cents)+' → '+money(p.total_cents) : ''
  Object.assign(state,{data,result,origin,demo})
  clearDraft()
  document.querySelectorAll('dialog[open]').forEach(n=>n.close())
  $('#buffer').value=data.buffer_min??0
  $('#find').value=''
  filter='All'; page=0
  navigate('dispatch')
  render()
}
export async function applyPlan(data,origin,demo=state.demo,fromEditor=false){
  if(!fromEditor && pendingEdits()) throw new Error('You have a planning draft. Apply or discard it in Dispatch first.')
  if(!fromEditor && view!=='dispatch' && stale()) throw new Error('Rerun the edited buffer in Dispatch first.')
  const result=await api('dispatch?compact=true',data)
  undo.push({...state})
  if(undo.length>5) undo.shift()
  replace(data,result,origin,demo)
}
$('#undo').onclick=()=>{const old=undo.pop(); if(old) replace(old.data,old.result,old.origin,old.demo)}
$('#edit').onclick=()=>editPlan()
$('#quick').onsubmit=async e=>{
  e.preventDefault()
  try{await applyPlan({...state.data,buffer_min:$('#buffer').value},state.origin)}
  catch(err){report(err)}
}
$('#buffer').oninput=stale
const chosenURL=task=>task+'?selected='+encodeURIComponent(state.result.selected)
async function select(id){
  if(working || id===state.result.selected) return
  const p=state.result.plans.find(x=>x.id===id)
  try {
    if(p.orders) state.result={...state.result,selected:id}
    else state.result=await api('dispatch?compact=true&selected='+encodeURIComponent(id),state.data)
    page=0; lastRun=''; render()
    $('[data-plan="'+id+'"]').focus({preventScroll:true})
  } catch(err){report(err)}
}
function decision(){
  const r=state.result,p=chosen(),b=baseline(),best=r.best_id===p.id,n=state.data.orders.length
  const gained=p.on_time-b.on_time
  const diff=b.total_cents==null||p.total_cents==null?null:p.total_cents-b.total_cents
  const direction=diff==null?'Some freight charges are unknown.':diff===0?'Same total charge as requested.':
    money(Math.abs(diff))+(diff>0?' more':' less')+' than requested.'
  const line=p.id==='requested'?'First in, first out with the requested services.':(gained>0?gained+' more on time. ':gained<0?-gained+' fewer on time. ':'')+direction
  const headline=p.id==='requested'?'Keep requested services':p.policy==='EDD'?'Run earliest due first':'Keep FIFO sequencing'
  const change=p.change?'Use '+p.change.servers+' servers at '+p.change.station+'. ':''
  const switched=p.orders.filter((o,i)=>o.service!==b.orders[i].service)
  const action=switched.length===1 && switched[0].service ? 'Switch '+switched[0].id+' to '+switched[0].service+'.':
    switched.length?num(switched.length)+' service changes.':p.change?'Keep services.':''
  $('#decision').innerHTML='<div class="eyebrow">'+(best?(r.feasible?'Best among tested plans':'No feasible plan · nearest tested'):'Inspecting alternative')+'</div>'+
    '<h2>'+headline+'</h2><p>'+esc(change+action+' '+line)+'</p>'+
    '<div class="heroStats">'+labelBox('On time',p.on_time+' / '+n)+labelBox(p.open?'Known charges':'Plan charge',money(p.freight_cents+p.capacity_cents))+labelBox('Total lateness',duration(p.late_seconds))+'</div>'+
    '<div class="footnote">'+esc(p.open?p.open+' open orders excluded from lateness and freight.':diff!=null&&gained>0?money(Math.round(diff/gained))+' net change per additional on-time order.':p.on_time<n?(n-p.on_time)+' orders arrive late.':'All promises met in this forecast.')+'</div>'
  $('#matrix').innerHTML=r.plans.map(q=>'<tr class="'+(p.id===q.id?'active':'')+'"><td><button class="link" data-plan="'+q.id+'" aria-pressed="'+(p.id===q.id)+'">'+esc(q.label)+'</button> '+
    (q.id===r.best_id?'<span class="pill good">'+(r.feasible?'Best':'Nearest')+'</span>':'')+'</td><td>'+q.on_time+'/'+n+'</td><td>'+q.open+'</td><td>'+money(q.total_cents)+'</td></tr>').join('')
  document.querySelectorAll('[data-plan]').forEach(btn=>btn.onclick=()=>select(btn.dataset.plan))
  $('#price').textContent=p.label+'  ·  '+money(p.freight_cents)+' known freight + '+money(p.capacity_cents)+' capacity'+(p.open?' · incomplete':'')
  $('#changeLine').textContent=state.demo?'Try a '+(Number(state.data.buffer_min)===9?'10':'9')+' min buffer. Check WO-4626 before relying on a narrow margin.':'Margin is time remaining after packing and the buffer.'
}
function labelBox(k,v){return '<div>'+label(k,v)+'</div>'}
function orderRows(){
  const b=baseline()
  return chosen().orders.map((o,i)=>{
    const source=state.data.orders[i], prev=b.orders[i]
    const changed=o.service!==prev.service,tight=o.slack!=null&&o.slack<=900
    return {i,o,source,prev,changed,tight,priority:o.status!=='On time'?0:changed?1:tight?2:prev.status!=='On time'?3:4}
  })
}
function orders(){
  const rows=orderRows(), q=$('#find').value.trim().toLowerCase()
  const sets={'All':()=>true,'Late or open':r=>r.o.status!=='On time','Service change':r=>r.changed,
    '≤ 15m margin':r=>r.tight,'Recovered':r=>r.prev.status!=='On time'&&r.o.status==='On time'}
  $('#total').textContent=num(rows.length)
  $('#filters').innerHTML=Object.entries(sets).map(([k,f])=>'<button aria-pressed="'+(filter===k)+'">'+k+' <b>'+rows.filter(f).length+'</b></button>').join('')
  $('#filters').querySelectorAll('button').forEach((btn,i)=>btn.onclick=()=>{
    filter=Object.keys(sets)[i]; page=0; orders(); $('#filters').children[i].focus({preventScroll:true})
  })
  const list=rows.filter(r=>sets[filter](r)&&[r.o.id,r.o.service,r.source.sku,r.source.lane].join(' ').toLowerCase().includes(q))
  const k=$('#sort').value
  const by=(a,b,key)=>(a.o[key]??Infinity)-(b.o[key]??Infinity)
  list.sort((a,b)=>k==='id'?a.o.id.localeCompare(b.o.id):k==='priority'?a.priority-b.priority||by(a,b,'cutoff'):by(a,b,k))
  $('#orders').innerHTML=list.slice(page*12,page*12+12).map(({i,o,source,prev,changed,tight})=>{
    const action=o.status==='Pending'?'Review WIP':o.status==='Late'?'Review promise':o.status==='Unserved'?'Get a quote':changed?'Switch service':tight?'Protect pickup':prev.status!=='On time'?'Resequence':'Confirm pickup'
    return '<tr><td><button class="link" data-order="'+i+'">'+esc(o.id)+' ↗</button><small>'+esc(source.sku||'Packed')+' · '+num(source.quantity)+'</small></td>'+
    '<td>'+esc(source.lane)+'<small>'+(changed?esc(prev.service||'—')+' → ':'')+esc(o.service||'—')+'</small></td><td>'+stamp(o.ready)+'</td>'+
    '<td>'+stamp(o.cutoff)+'<small class="'+(tight?'amber':'')+'">'+duration(o.slack)+'</small></td><td>'+stamp(o.arrival)+'<small>Due '+stamp(o.promise)+'</small></td>'+
    '<td>'+status(o.status)+(o.late_seconds?'<small>'+duration(o.late_seconds)+' late</small>':'')+'</td><td>'+action+'</td><td>'+money(o.freight_cents)+'</td></tr>'
  }).join('') || '<tr><td colspan="8">No orders match. Clear the search or choose All.</td></tr>'
  document.querySelectorAll('[data-order]').forEach(btn=>btn.onclick=()=>inspect(+btn.dataset.order))
  $('#pager').innerHTML='<span>'+num(list.length)+' orders · Times in '+esc(state.data.timezone)+' · Select an ID for the schedule and quotes.</span><div class="row"><button id="prev">Previous</button>'+(page+1)+' / '+Math.max(1,Math.ceil(list.length/12))+'<button id="next">Next</button></div>'
  $('#prev').disabled=!page; $('#next').disabled=(page+1)*12>=list.length
  $('#prev').onclick=()=>{page--;orders()}; $('#next').onclick=()=>{page++;orders()}
}
$('#find').oninput=$('#sort').onchange=()=>{page=0;orders()}

function table(cols,body){
  return '<div class="scroll"><table><thead><tr>'+cols.map(k=>'<th>'+esc(k)+'</th>').join('')+'</tr></thead><tbody>'+body+'</tbody></table></div>'
}
function tr(...cols){return '<tr>'+cols.map(k=>'<td>'+esc(k??'—')+'</td>').join('')+'</tr>'}
async function inspect(i){
  const {o,source,prev}=orderRows()[i], r=state.result, p=chosen()
  const gate=o.ready==null?null:Math.max(r.as_of,o.ready)+r.buffer
  const trace=o.trace.map(t=>{
    const route=state.data.routes.find(q=>String(q.sku).trim()===String(source.sku).trim()&&Number(q.step)===t.step)
    return tr(t.step,t.station,t.server,stamp(t.ready),stamp(t.start),stamp(t.finish),
      (route?.setup_sec||0)+' + '+source.quantity+' × '+route?.unit_sec,
      t.earned_seconds+' / '+t.service_seconds)
  }).join('')
  panel(o.id+' · '+(source.sku||'Packed stock')+' × '+num(source.quantity),
    '<div class="row">'+status(o.status)+'<b>'+esc(p.label+' · '+source.lane+' · '+(o.service||'No pickup'))+'</b></div>'+
    '<p>'+esc(o.reason+' '+o.action)+'</p><div class="metrics">'+
    [['Packed',o.ready],['With buffer',gate],['Cutoff',o.cutoff],['Pickup',o.departure],['Arrival',o.arrival],['Promise',o.promise]].map(([k,t])=>labelBox(k,stamp(t,true))).join('')+'</div>'+
    '<div class="notice">Requested plan · '+esc(prev.service||'—')+' · '+esc(prev.status)+' · '+stamp(prev.arrival,true)+' · '+money(prev.freight_cents)+'</div>'+
    '<h3>Carrier options</h3><div id="offers">Checking lane quotes…</div>'+
    '<h3>Production trace</h3>'+(trace?table(['Step','Station','Server','Queued','Start','Finish','Setup + run (s)','Worked / need (s)'],trace)+
    '<p class="sub">Release '+stamp(o.release,true)+' · Pack '+esc(source.pack_min||0)+' min · Round up each operation to whole seconds. A blank finish means work remains at the horizon.</p>':'<p>Fixed packed time. This order bypasses production.</p>')+
    '<p class="small muted">'+esc(state.data.timezone)+' · '+esc(state.data.currency)+' · Forecasts use fixed durations. Small margins may disappear under normal variation.</p>')
  const host=$('#offers')
  try {
    const {offers}=await api(chosenURL('offers'),{...state.data,order:o.id})
    host.innerHTML=offers.length?table(['Service','Last missed cutoff','By','Next cutoff','Pickup','Arrival','Charge','Outcome'],offers.map(x=>tr(
      x.service+(o.service===x.service?' ✓':''),stamp(x.missed_cutoff),x.missed?duration(gate-x.missed_cutoff):'—',
      stamp(x.cutoff),stamp(x.departure),stamp(x.arrival),money(x.freight_cents),
      gate==null?'Pending':x.arrival==null?'No pickup':x.late_seconds?duration(x.late_seconds)+' late':'On time'
    )).join(''))+'<small>Earliest eligible departure on each service. Exact cutoff equality qualifies. “By” shows how far the buffered time passed the earlier cutoff.</small>':'No quoted service matches this lane.'
  } catch(e){host.textContent=e.message}
}
function loads(){
  const p=chosen(),r=state.result, n=p.stations.length
  $('#load').innerHTML='<div class="row between"><h2>Production load</h2><button class="link small" id="schedule">Download schedule ↓</button></div>'+
    '<p>'+num(p.produced_units)+' units finished · '+num(p.fixed_units)+' fixed packed units · '+num(p.wip)+' units still in production at '+stamp(r.horizon,true)+'</p>'+
    (n?table(['Station','Servers','Busy / available','Use','Peak queue','End queue','In service','WIP units'],p.stations.map(s=>
      '<tr><td>'+esc(s.station)+'</td><td>'+s.servers+'</td><td>'+num(s.busy_seconds/3600,2)+' / '+num(s.budget_seconds/3600,2)+' h</td><td><meter aria-label="Utilization" value="'+s.utilization+'"></meter> '+(s.budget_seconds?pct(s.utilization):'Closed')+'</td><td>'+s.peak_queue+'</td><td>'+s.final_queue+'</td><td>'+s.in_service+'</td><td>'+num(s.wip)+'</td></tr>').join(''))+
    '<div class="small sub">Queues and jobs in service count lots. Available time excludes planned stops. Each lot occupies one server at a time.</div>':'<div class="sub">All orders have fixed packed times. No production steps scheduled.</div>')
  $('#schedule').disabled=!n
  $('#schedule').onclick=()=>download('schedule')
  const a=r.observed
  $('#observed').innerHTML='<div class="row between"><h2>Check against actuals</h2><button class="link small" id="record">Edit actuals →</button></div>'+
    (a.rows.length?'<div class="metrics">'+[['Packing','ready_error'],['Delivery','arrival_error'],['Freight','freight_error']].map(([title,k])=>
      labelBox(title+' · '+a[k].count+' paired',k==='freight_error'?money(a[k].mae):duration(a[k].mae))).join('')+labelBox('Unexpected late',a.rows.filter(x=>x.missed).length)+'</div>'+
      '<p class="sub">Mean absolute errors against Requested only. Unexpected late counts promises projected on time that arrived late. Blank observations are excluded.</p><button id="errorsCsv">Export order errors ↓</button>':
      '<p class="sub">Add recorded packed times, deliveries or freight by order ID. Check the requested plan’s forecast errors without changing the schedule.</p>')
  $('#record').onclick=()=>editPlan('actuals')
  if($('#errorsCsv')) $('#errorsCsv').onclick=()=>csv('forecast-errors.csv',a.rows.map(x=>({...x,currency:r.currency,units:r.units,input_sha256:r.fingerprint})))
}
function render(){
  const r=state.result,d=state.data
  time=new Intl.DateTimeFormat('en-GB',{timeZone:d.timezone,hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'})
  date=new Intl.DateTimeFormat('en-GB',{timeZone:d.timezone,day:'numeric',month:'short',year:'numeric'})
  $('#context').innerHTML='<span class="pill '+(state.demo?'warn':'good')+'">'+esc(state.origin)+'</span><span>'+stamp(r.as_of,true)+' · '+esc(d.timezone)+' · '+esc(d.currency)+'</span>'
  $('#scope').innerHTML=(state.demo?'Example orders, quoted charges and capacity are simulated. Starting rates are medians from 59 elapsed bottling windows including stops. Held-out lot errors averaged 83 min (3L) and 41 min (5L). <a href="https://doi.org/10.5281/zenodo.18146866" rel="noopener" target="_blank">David et al. · CC BY 4.0 ↗</a><br>':'')+esc(r.scope)+' · '+esc(r.model_version)+' · Input SHA-256 '+esc(r.fingerprint)
  decision(); orders(); loads(); stale(); showSchedule(chosen(),baseline(),state.data,r,stamp,duration,inspect)
}
$('#method').onclick=()=>panel('What the comparison assumes',
  '<h3>What is tested</h3><p>Requested follows release and queue arrival order (FIFO) and the service on each order. A blank service uses the cheapest eligible quote. FIFO and Earliest due (EDD) reconsider freight at every tested capacity. EDD prioritizes waiting lots by delivery deadline. Each added capacity option is tested separately.</p>'+
  '<h3>How the choice is made</h3><p>Each service uses its earliest departure with cutoff at or after the later of snapshot and packed time, plus buffer. Pick the lowest late time, then price, then prefer the requested service. Each shipment pays once. All orders on a lane can use every quoted service. Truck space is unlimited.</p>'+
  '<p>Maximize the on-time count, then minimize open orders, total lateness and known freight plus the one-time capacity charge. Ties keep the first row. Open orders have no projected delivery or price. A dash in Charge means the total is unknown.</p>'+
  '<h3>Before committing</h3><p>One indivisible lot per order, no transfer time or queue limits. Set the first remaining step for work in progress. Enter any remaining setup explicitly. Fixed packed times bypass production. Production stops at the horizon, packing and delivery can extend beyond it. Transit is elapsed time, including weekends. Check quotes, stock, staffing and cutoff risk with your team. No shipment is booked.</p>'+
  '<p class="sub">For individual units flowing between stations, see the <a href="/lab">teaching lab</a>.</p>')
async function download(kind){
  try{
    if(kind==='json') save('dispatch.json',new Blob([JSON.stringify(state.data,null,2)],{type:'application/json'}))
    else if(kind==='comparison'){
      const r=state.result
      csv('plan-costs.csv',r.plans.map(({orders,stations,change,...p})=>({...p,order_count:state.data.orders.length,
        selected:r.selected===p.id,recommended:r.best_id===p.id,model:r.model_version,currency:r.currency,input_sha256:r.fingerprint})))
    } else if(kind==='print'){ $('#detail').close();window.print();return }
    else save(kind+(kind==='workbook'?'.xlsx':'.csv'),await api(chosenURL(kind),state.data,true))
    $('#detail').close()
  } catch(e){report(e)}
}
$('#export').onclick=()=>{
  panel('Export · '+chosen().label,'<p>'+esc(state.origin)+' · '+esc(state.result.model_version)+'</p>'+
    (stale()?'<div class="notice warn">Pending edits excluded. Exports use the previous validated inputs.</div>':'')+
    '<div class="grid2">'+Object.entries({manifest:'Dispatch manifest · CSV',schedule:'Station schedule · CSV',comparison:'Plan costs · CSV',workbook:'Editable inputs · Excel',json:'Replay inputs · JSON',print:'Print decision memo'}).map(([k,title])=>'<button data-file="'+k+'">'+title+' ↓</button>').join('')+'</div>'+
    '<p class="sub">Reopen Excel or JSON under Import or edit data to reproduce the comparison. CSV files report seconds and currency in hundredths. The capacity charge applies once per plan. Keep exports private.</p>')
  document.querySelectorAll('[data-file]').forEach(n=>n.onclick=()=>download(n.dataset.file))
}
$('#buffer').value=state.data.buffer_min
render()


function fromHash(){
  const target=location.hash.slice(1)
  navigate(['network','dispatch','production','deliveries'].includes(target)?target:'network')
}
window.addEventListener('hashchange',fromHash)
fromHash()
