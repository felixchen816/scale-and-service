/** Store replenishment and scale economics. All policy arithmetic comes from scale.py. */
import {$,esc,num,money,initial,api,csv,save,panel,report} from './workspace.js'
import {startImport,titles,help} from './imports.js'

const examples={tea:'Beverage shops',kitchen:'Quick-service restaurants',retail:'Supermarkets',sales:'Recorded footwear sales'}
const tables={stockouts:'Stockouts',production:'Production',loads:'Truck loads',manifest:'Store deliveries',stores:'Store totals',timeline:'Daily stock'}
const costs=[['consumed_cents','Product used'],['fixed_cents','DC overhead'],['truck_cents','Trucks'],['drop_cents','Drops'],['holding_cents','Holding']]
const pct=v=>v==null?'—':num(v,2)+'%'
const cost=v=>money(v,data.currency)
const unit=v=>v==null?'—':money(Math.round(v),data.currency)
const chosen=()=>result.plans.find(p=>p.id===result.selected)
const metric=(label,value)=>'<div><span>'+esc(label)+'</span><strong>'+esc(value)+'</strong></div>'
const storeCount=d=>new Set(d.outlets.map(o=>String(o.outlet).trim())).size
const options=(items,selected)=>Object.entries(items).map(([v,k])=>'<option value="'+esc(v)+'" '+(v===selected?' selected':'')+'>'+esc(k)+'</option>').join('')
const sourced=()=>['sales','derived'].includes(profile)
const source='Adapted from <a target="_blank" rel="noopener" href="https://doi.org/10.17632/27x8mjm8k4.1">Jimmy Smith (2026), Retail Transactions and Stocks Data · Mendeley Data, V1 ↗</a> · <a target="_blank" rel="noopener" href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Gross footwear sales exclude returns. A zero means no recorded sale. Each item is modeled as a one-unit case. Sales can be limited by stock on hand. Dec 10 stock is used as Dec 11 opening inventory. DC stock, lanes, capacity and prices are simulated.'
let data,result,profile,previous,display,ledgerPage,query,draft,dirty=false,table,page,loading=false
let draftProfile
const canResize=()=>['tea','retail','kitchen'].includes(profile)

export async function showNetwork(){
  if(!result && !loading) await loadExample('tea')
}
async function loadExample(name){
  if(loading) return
  try{
    loading=true
    const response=await fetch('/api/ops/networks/'+name)
    if(!response.ok) throw Error('Could not open this example. Retry or choose a different network.')
    const next=await response.json()
    loading=false
    await run(next,name)
  }catch(err){
    if(!result) $('#network').innerHTML='<button id="retry">Retry network comparison</button>'
    if($('#retry')) $('#retry').onclick=showNetwork
    if($('#profile')) $('#profile').value=profile
    report(err)
  }finally{loading=false}
}
function busy(value){
  loading=value
  if($('#network')) $('#network').inert=value
  $('#networkDraft').inert=value
  $('#netRun').disabled=value
  $('#netRun').textContent=value?'Comparing plans…':'Run network'
}
async function run(next,name,selected=''){
  if(loading)return
  busy(true)
  try{
    const response=await api('network?selected='+encodeURIComponent(selected),next)
    if(!selected){
      previous=result?{data,result,profile}:null
      draft=null; dirty=false
      $('#networkEditor').close()
    }
    data=next;profile=name;result=response
    display=response.stockouts.length?'stockouts':'production'
    query='';ledgerPage=0
    draw()
  } finally{busy(false)}
}
function draw(){
  const p=chosen(), d=data, r=result
  const stores=storeCount(d), n=d.depots.length, basis=r.plans.find(x=>x.id==='daily')
  const fallback=!examples[profile]?{[profile]:'Imported or edited network'}:{}
  const priceDiff=basis.cost_per_case_cents!=null&&p.cost_per_case_cents!=null?p.cost_per_case_cents-basis.cost_per_case_cents:null
  const delta=p.id!=='daily'&&priceDiff!=null&&Math.abs(priceDiff)>=.5?
    unit(Math.abs(priceDiff))+(priceDiff<0?' less':' more')+' per filled case than daily pooling. ':''
  const warning=p.lost?num(p.lost)+' cases short across '+num(p.affected_outlets)+' stores.':'No unfilled demand in this run.'
  const selected=r.best_id===p.id?(r.feasible?'Lowest unit cost meeting target':'No policy meets target · closest tested'):'Selected alternative'
  const price=p.cost_per_case_cents
  const comparison=previous&&previous.profile===profile&&previous.data.currency===d.currency?
    previous.result.plans.find(x=>x.id===previous.result.selected):null
  $('#network').innerHTML='<div class="row heading"><div><h1>Store replenishment</h1><div class="row small muted"><span class="pill warn">'+
    (profile==='sales'?'Recorded sales · simulated network':profile==='derived'?'Edited retail replay · simulated network':profile==='custom'?'Custom inputs · projection':'Simulated chain & costs')+'</span>'+
    '<span>'+num(stores)+' stores · '+n+' distribution center'+(n===1?'':'s')+' · '+d.days+' days from '+esc(d.start_date)+' · '+esc(d.currency)+'</span></div></div>'+
    '<div class="row tools"><select id="profile" aria-label="Network example">'+options({...fallback,...examples},profile)+'</select>'+
    '<button id="netUndo" '+(!previous?'disabled':'')+'>↶ Undo</button><button id="netExport">Export ↓</button><button id="netEdit" class="primary">Import or edit network</button></div></div>'+
    '<p class="printNetwork">Policy comparison · '+esc(examples[profile]||'Edited inputs')+' · '+r.scale_pct+'% demand · minimum fill '+r.target_pct+'% · '+esc(p.label)+'</p>'+
    '<form class="row card nControls" id="assumptions">'+
    (canResize()?'<label>Stores <input id="dStores" inputmode="numeric" value="'+stores+'" required title="Scale a simulated network from 1 to 1,000 stores with fixed distribution centers."></label>':'')+
    '<label>Demand <input id="dScale" inputmode="numeric" value="'+r.scale_pct+'" required> %</label>'+
    '<label>Minimum fill <input id="dTarget" inputmode="decimal" value="'+r.target_pct+'" required> %</label>'+
    '<label>Also test every <input id="dCadence" inputmode="numeric" value="'+esc(d.cadence_days??3)+'" required> days</label>'+
    '<button class="primary">Compare</button><button type="button" id="stress">Try '+(r.scale_pct===150?'100':'150')+'% demand</button>'+
    '<button type="button" id="growth">Test capacity ↗</button><button type="button" class="link small" id="networkHelp">How costs work</button></form>'+
    '<div id="netStale" class="notice warn" hidden>Unapplied changes. Results and exports reflect the last completed run.</div>'+
    (comparison?'<div class="notice" id="nCompare">Previous → current · '+storeCount(previous.data)+' → '+stores+' stores · '+previous.result.scale_pct+'% → '+r.scale_pct+'% volume · '+esc(comparison.label)+' → '+esc(p.label)+' · '+pct(comparison.fill_pct)+' → '+pct(p.fill_pct)+' fill · '+unit(comparison.cost_per_case_cents)+' → '+unit(price)+' per filled case · '+num(comparison.lost)+' → '+num(p.lost)+' unfilled</div>':'')+
    (sourced()?'<p class="notice small">'+source+'</p>':'')+
    '<div class="nOverview"><section class="card hero netHero" aria-live="polite"><div class="eyebrow">'+selected+'</div><h2>'+esc(p.label)+'</h2>'+
      '<p>'+esc(delta+warning)+'</p><div class="heroStats">'+metric('Cost / filled case',unit(price))+metric('Case fill',pct(p.fill_pct))+metric('Truck trips',num(p.trucks))+'</div>'+
      '<div class="footnote">'+num(p.filled)+' of '+num(p.demand)+' cases filled · '+pct(p.load_pct)+' of dispatched truck capacity used</div></section>'+
    '<section class="card matrix"><div class="row between"><h2>Delivery policies</h2><span class="sub small">Target ≥ '+r.target_pct+'%</span></div>'+
    '<div class="scroll"><table><thead><tr><th>Frequency</th><th>Trips</th><th>Unfilled</th><th>Fill</th><th>Cost / case</th></tr></thead><tbody id="policies">'+r.plans.map(q=>
      '<tr class="'+(p.id===q.id?'active':'')+'"><td><button class="link" data-policy="'+q.id+'" aria-pressed="'+(q.id===p.id)+'">'+esc(q.label)+'</button> '+
      (q.id===r.best_id?'<span class="pill good">'+(r.feasible?'Best':'Closest')+'</span>':'')+'</td><td>'+num(q.trucks)+'</td><td>'+num(q.lost)+'</td><td class="'+(q.eligible?'':'amber')+'">'+
      (q.eligible?'':'↓ ')+pct(q.fill_pct)+'</td><td>'+unit(q.cost_per_case_cents)+'</td></tr>').join('')+
    '</tbody></table></div><div class="small sub">↓ Below target. Select any policy to inspect production, truck loads and stockouts.</div></section></div>'+
    '<div class="nDetail"><section class="card stack"><div class="row between"><h2>Cost of scale</h2><button class="link small" id="scaleCsv">Export analysis ↓</button></div>'+
    '<div id="volume" class="scroll"></div><p class="small sub" id="scaleNote"></p></section>'+
    '<section class="card stack"><div class="row between"><h2>Cost per filled case</h2><button class="link small" id="costDetail">Reconcile →</button></div><div id="mix"></div><p class="small sub" id="pooling"></p></section></div>'+
    '<section class="card stack" id="ledger"><div class="row between"><h2>Operating plan</h2><div class="row"><input type="search" id="netFind" placeholder="Store, SKU, lane or date" aria-label="Search operating plan"><button id="ledgerExport">Export selection ↓</button></div></div>'+
    '<div class="row tabs" id="nTabs"></div><div class="small sub" id="nGuide"></div><div class="scroll" id="nRows"></div><div class="row between" id="nPage"></div></section>'+
    '<div class="small sub audit">'+esc(r.model_version)+' · Input SHA-256 '+esc(r.fingerprint)+'<br>Assumes known demand and interchangeable case space on each lane. Check capacity, shelf life, routing and contract terms before booking. '+(sourced()?'':profile==='custom'?'Review imported assumptions.':'Fictional operating assumptions. No company-specific prices or performance.')+'</div>'
  $('#profile').onchange=e=>{if(hasEdits()){e.target.value=profile;return warn()}loadExample(e.target.value)}
  $('#netEdit').onclick=editNetwork
  $('#netUndo').onclick=()=>{
    if(hasEdits())return warn()
    ;({data,result,profile}=previous)
    previous=null;display='production';ledgerPage=0;query='';draw()
  }
  $('#netExport').onclick=exportsPanel
  $('#assumptions').oninput=()=>{$('#netStale').hidden=!hasEdits()}
  $('#assumptions').onsubmit=async e=>{
    e.preventDefault()
    if(dirty)return warn()
    let model=d
    if($('#dStores')&&$('#dStores').value!==String(stores)){
      if(!/^[1-9][0-9]{0,3}$/.test($('#dStores').value)||Number($('#dStores').value)>1000)
        return report(Error('Set Stores between 1 and 1,000.'))
      busy(true)
      try{
        const response=await fetch('/api/ops/networks/'+profile+'?count='+$('#dStores').value)
        if(!response.ok) throw Error('Could not resize the network.')
        model=await response.json()
      }catch(err){report(err);return}finally{busy(false)}
    }
    run({...model,scale_pct:$('#dScale').value,target_pct:$('#dTarget').value,cadence_days:$('#dCadence').value},profile).catch(report)
  }
  $('#stress').onclick=()=>{$('#dScale').value=r.scale_pct===150?'100':'150';$('#assumptions').requestSubmit()}
  $('#growth').onclick=growth
  $('#networkHelp').onclick=method
  $('#costDetail').onclick=reconcile
  document.querySelectorAll('[data-policy]').forEach(n=>n.onclick=()=>{
    if(hasEdits())return warn()
    if(n.dataset.policy!==p.id) run(d,profile,n.dataset.policy).catch(report)
  })
  $('#scaleCsv').onclick=()=>download('volume')
  $('#netFind').oninput=e=>{query=e.target.value;ledgerPage=0;ledger()}
  const max=Math.max(...r.volume.map(x=>x.cost_per_case_cents||0),1)
  $('#volume').innerHTML='<table><thead><tr><th>Demand</th><th>Best tested policy</th><th>Cost / case</th><th>Fixed / case</th><th>Fill</th></tr></thead><tbody>'+
    r.volume.map(v=>'<tr class="'+(v.scale_pct===r.scale_pct?'active':'')+'"><td><button class="link" data-volume="'+v.scale_pct+'">'+v.scale_pct+'%</button></td><td>'+esc(v.label)+'</td><td><span class="miniBar"><i style="width:'+(v.cost_per_case_cents||0)*100/max+'%"></i></span>'+unit(v.cost_per_case_cents)+'</td>'+
      '<td>'+unit(v.filled?v.fixed_cents/v.filled:null)+'</td><td class="'+(v.eligible?'':'amber')+'">'+(v.eligible?'':'↓ ')+pct(v.fill_pct)+'</td></tr>').join('')+'</tbody></table>'
  document.querySelectorAll('[data-volume]').forEach(n=>n.onclick=()=>{
    if(hasEdits())return warn()
    $('#dScale').value=n.dataset.volume;$('#assumptions').requestSubmit()
  })
  const fail=r.volume.find(v=>!v.eligible&&v.demand)
  $('#scaleNote').textContent=(fail?'At '+fail.scale_pct+'% demand, even the highest-fill option misses '+num(fail.lost)+' cases. ':'')+
    'Each row reselects the policy with the same stores and production capacity. Fixed cost is DC overhead per filled case. Select a demand level to rerun.'
  $('#mix').innerHTML='<div class="mix">'+costs.map(([k],i)=>'<i class="c'+i+'" style="width:'+(p.adjusted_total_cents?p[k]/p.adjusted_total_cents*100:0)+'%"></i>').join('')+'</div>'+
    costs.map(([k,title],i)=>'<div class="row costLine"><i class="c'+i+'"></i>'+title+'<span class="muted">'+cost(p[k])+'</span><b>'+unit(p.filled?p[k]/p.filled:null)+'</b></div>').join('')+
    '<div class="row costLine totalLine">Adjusted total<span>'+cost(p.adjusted_total_cents)+'</span><b>'+unit(price)+'</b></div>'
  $('#pooling').textContent=p.id==='dedicated'?'One outlet per truck trip. Pooling can combine stores on the same lane.':
    num(p.trucks_saved)+' fewer trips than sending the same loads separately on the same dates. Modeled truck charge difference '+cost(p.truck_savings_cents)+'.'
  ledger()
}
function hasEdits(){
  return dirty||($('#dStores')&&$('#dStores').value!==String(storeCount(data)))||$('#dScale').value!==String(result.scale_pct)||$('#dTarget').value!==String(result.target_pct)||$('#dCadence').value!==String(data.cadence_days??3)
}
function warn(){report(Error(dirty?'Run or discard the draft in Import or edit network first.':'Run the changed assumptions first or restore the previous values.'))}
function method(){
  panel('How to read the comparison',
  '<p>Stores resizes the simulated chain while holding DC count and capacity fixed. New stores use the same opening stock rules and fixed route group sizes. Demand scales consumption at each store. Applying table edits locks the store list to your data.</p>'+
  '<h3>Which delivery pattern works at this volume?</h3><p>Dedicated trucks serve one outlet. Pooled trucks combine outlets on one lane and day. One charge applies per truck and a drop fee per outlet served. Multiple SKUs can share a truck. The model splits shipments when needed and has no fleet limit.</p>'+
  '<h3>Fill rate comes first</h3><p>Fill is cases supplied from store stock on the requested day divided by demand. Shortfalls are lost sales. Among policies meeting your target, choose the lowest inventory-adjusted cost per filled case. Otherwise minimize missed cases first. Ties favor lower unit cost, fewer missed cases, then lower spend.</p>'+
  '<h3>Where scale helps</h3><p>More volume spreads fixed distribution center (DC) costs. A daily production tier can reduce the price of every case made for that SKU at that DC. A fuller truck spreads each trip charge. Longer intervals require more inventory, and constrained supply can leave stores short.</p>'+
  '<p class="notice">This is a deterministic replay with known demand. Daily production capacity is separate from the machine-level Factory dispatch plan. Lead time, safety stock, opening balances and off-day coverage matter. No expiry, route optimization, substitutions, lost margin, tax or capital investment is included.</p>')
}
function reconcile(){
  const p=chosen()
  const rows=[['Production spend',p.production_cents],['DC fixed overhead',p.fixed_cents],['Truck charges',p.truck_cents],['Store drops',p.drop_cents],['DC holding',p.dc_holding_cents],['Store holding',p.store_holding_cents],['Period spend',p.total_cents],['Add opening stock',p.opening_value_cents],['Subtract closing stock',-p.ending_value_cents],['Adjusted cost',p.adjusted_total_cents]]
  panel('Reconcile · '+p.label,'<div class="metrics">'+metric('Made',num(p.made))+metric('Made at tier price',num(p.tier_cases))+metric('Filled',num(p.filled))+'</div>'+
    '<table><tbody>'+rows.map(([k,v])=>'<tr><td>'+k+'</td><td>'+cost(v)+'</td></tr>').join('')+'</tbody></table><b>'+cost(p.adjusted_total_cents)+' ÷ '+num(p.filled)+' filled = '+unit(p.cost_per_case_cents)+' per filled case</b>'+
    '<p class="sub">Opening inventory uses the base cost. Each DC and SKU uses a period weighted average for remaining stock. This adjustment prevents using up opening inventory from looking free. Rounded components may differ by a cent.</p>')
}
const guides={
  stockouts:'Shortfalls by store and day. Select a store to inspect its replenishment history.',
  stores:'Review the lowest fill rates first, including each SKU’s first shortfall.',
  manifest:'Planned allocations, including unfilled requests. Truck numbers restart on each lane and day.',
  loads:'Pool only stops that can share a vehicle. Charges below are in currency hundredths.',
  production:'Cases to make by facility and SKU. Unit costs below are in currency hundredths. Tier pricing depends on daily output.',
  timeline:'Opening balances, inbound receipts, production and demand determine ending inventory. Unfilled cases are lost that day.'
}
function ledger(){
  const rows=display==='stores'?[...result.stores].sort((a,b)=>(a.fill_pct??101)-(b.fill_pct??101)||b.lost-a.lost):result[display], step=10, q=query.trim().toLowerCase()
  const filtered=q?rows.filter(x=>['outlet','dc','sku','lane','date','arrival'].some(k=>String(x[k]??'').toLowerCase().includes(q))):rows
  const items=filtered.slice(ledgerPage*step,ledgerPage*step+step)
  $('#nTabs').innerHTML=Object.entries(tables).map(([k,title])=>'<button data-rows="'+k+'" aria-pressed="'+(display===k)+'">'+title+' <b>'+num(result[k].length)+'</b></button>').join('')
  document.querySelectorAll('[data-rows]').forEach(btn=>btn.onclick=()=>{display=btn.dataset.rows;ledgerPage=0;query='';$('#netFind').value='';ledger()})
  $('#nGuide').textContent=guides[display]
  $('#nRows').innerHTML=items.length?grid(items,true):'<p class="notice">'+(q?'No matching rows.':display==='stockouts'?'No store shortages for this policy.':'No activity in this period.')+'</p>'
  document.querySelectorAll('[data-store]').forEach(btn=>btn.onclick=()=>storeDetail(items[+btn.dataset.store]))
  $('#nPage').innerHTML='<span class="small muted">'+num(filtered.length)+' matching records</span><div class="row"><button id="nPrev">Previous</button>'+(ledgerPage+1)+' / '+Math.max(1,Math.ceil(filtered.length/step))+'<button id="nNext">Next</button></div>'
  $('#nPrev').disabled=ledgerPage===0;$('#nNext').disabled=(ledgerPage+1)*step>=filtered.length
  $('#nPrev').onclick=()=>{ledgerPage--;ledger()};$('#nNext').onclick=()=>{ledgerPage++;ledger()}
  $('#ledgerExport').disabled=!items.length
  $('#ledgerExport').onclick=()=>download(display,filtered)
}
function grid(rows,inspect=false){
  if(!rows.length)return '<p>No matching activity.</p>'
  const keys=Object.keys(rows[0])
  return '<table><thead><tr>'+keys.map(k=>'<th>'+esc(k.replaceAll('_',' '))+'</th>').join('')+'</tr></thead><tbody>'+
    rows.map((row,i)=>'<tr>'+keys.map(k=>{
      const v=row[k]
      return (k==='lost'&&v>0?'<td class="shortage">':'<td>')+(k==='outlet'&&inspect?'<button class="link" data-store="'+i+'">'+esc(v)+' ↗</button>':
        k.endsWith('_pct')?pct(v):v==null?'—':typeof v==='number'?num(v):typeof v==='boolean'?(v?'Yes':'No'):esc(v))+'</td>'
    }).join('')+'</tr>').join('')+'</tbody></table>'
}
async function storeDetail(item){
  const match=x=>x.outlet===item.outlet&&x.sku===item.sku
  const s=result.stores.find(match), history=result.manifest.filter(match).map(({date,arrival,requested,cases})=>({date,arrival,requested,cases}))
  panel(item.outlet+' · '+item.sku,'<div class="metrics">'+metric('Demand',num(s.demand))+metric('Fill',pct(s.fill_pct))+metric('First shortage',s.first_stockout||'None')+
    '</div><div class="row between"><h3>Daily inventory</h3><button class="link small" id="cardCsv" disabled>Export stock card ↓</button></div><div id="stockCard" class="scroll">Checking balances…</div>'+
    '<p class="small sub">Receipts arrive before sales. Each row reconciles opening stock + receipts − filled cases = closing stock. Holding charges use currency hundredths.</p>'+
    '<h3>Store deliveries · '+esc(s.lane)+'</h3><div class="scroll">'+grid(history)+'</div>')
  const host=$('#stockCard')
  try{
    const {rows}=await api('stock-card?selected='+result.selected,{...data,outlet:item.outlet,sku:item.sku})
    if(!host.isConnected)return
    host.innerHTML=grid(rows)
    $('#cardCsv').disabled=false
    $('#cardCsv').onclick=()=>download('stock-card',rows.map(r=>({outlet:item.outlet,sku:item.sku,...r})))
  }catch(err){host.textContent=err.message}
}
async function download(key,records){
  try{
    if(key==='print'){$('#detail').close();window.print();return}
    if(key==='json') save('network.json',new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
    else if(key==='excel')save('network.xlsx',await api('network-workbook',data,true))
    else csv(key+'.csv',(records||result[key]).map(row=>({...row,selected_policy:result.selected,
      demand_pct:row.scale_pct??result.scale_pct,currency:data.currency,model:result.model_version,input_sha256:result.fingerprint})))
    $('#detail').close()
  } catch(err){report(err)}
}
function exportsPanel(){
  panel('Export network · '+chosen().label,'<p>'+esc(examples[profile]||'Custom inputs')+' · '+result.scale_pct+'% demand · '+esc(data.currency)+'</p>'+
    (hasEdits()?'<p class="notice warn">Pending edits excluded.</p>':'')+
    '<div class="grid2">'+Object.entries({excel:'Excel inputs',json:'JSON inputs',plans:'Policy costs',volume:'Scale analysis',print:'Print decision memo',...tables}).map(([k,title])=>'<button data-nfile="'+k+'" '+(result[k]?.length===0?'disabled':'')+'>'+title+(k==='excel'||k==='json'||k==='print'?'':' · CSV')+' ↓</button>').join('')+'</div>'+
    '<p class="sub">Inputs reproduce the comparison. CSV files include all rows for the selected policy, with monetary fields in hundredths. Keep records private.</p>'+(sourced()?'<p class="small sub">'+source+'</p>':''))
  document.querySelectorAll('[data-nfile]').forEach(n=>n.onclick=()=>download(n.dataset.nfile))
}

function changed(){
  dirty=true
  $('#netHint').textContent='Draft · apply changes to update results.'
  $('#netStale').hidden=false
}
function editNetwork(){
  if($('#dStores')&&$('#dStores').value!==String(storeCount(data)))return warn()
  if(!dirty){
    draft=structuredClone(data)
    for(const k of initial.networkTables) draft[k]??=[]
    draft.version=1
    draft.scale_pct=$('#dScale').value
    draft.target_pct=$('#dTarget').value
    draft.cadence_days=$('#dCadence').value
    draftProfile=profile
    table='depots';page=0
  }
  $('#networkEditor').showModal()
  drawDraft()
}
function drawDraft(){
  $('#networkEditor .failure')?.remove()
  $('#networkDraft').innerHTML='<div class="row"><button id="emptyNet">New empty network</button><button id="openNet">Open Excel or JSON network</button><input id="networkFile" type="file" accept=".xlsx,.json" hidden><button class="link" id="discardNet">Discard draft</button></div>'+
  '<div class="notice small '+(draftProfile==='custom'?'':'warn')+'">'+
  (draftProfile==='custom'?'Review all imported assumptions.':'Editing an example. Use New empty network for your own data. Replacing a table keeps the other example rows. ')+
  ' Enter cases and one currency throughout. Every outlet needs a lane. Every lane needs a distribution center (DC) with a production row for each SKU.</div>'+
  '<div class="row settings">'+Object.entries({start_date:'Start date',days:'Days (1–90)',currency:'Currency',scale_pct:'Demand %',target_pct:'Minimum fill %',cadence_days:'Extra interval (days)'}).map(([k,title])=>
    '<label>'+title+(k==='currency'?'<select id="n_currency">'+options(Object.fromEntries(initial.currencies.map(c=>[c,c])),draft.currency)+'</select>':
      '<input id="n_'+k+'" value="'+esc(draft[k])+'">')+'</label>').join('')+'</div><div class="stack" id="nInput"></div>'+
    '<p class="small sub">Keep dates within the study period. Up to 60,000 combined outlet and supply rows × days. The local server processes your files in memory. Export your work before leaving.</p>'
  $('#networkDraft').querySelectorAll('.settings input,.settings select').forEach(el=>el.oninput=()=>{
    draft[el.id.slice(2)]=el.value;changed()
  })
  $('#emptyNet').onclick=()=>{
    draft={version:1,start_date:new Date().toISOString().slice(0,10),days:21,scale_pct:100,target_pct:98,cadence_days:4,currency:data.currency,
      ...Object.fromEntries(initial.networkTables.map(k=>[k,[]]))}
    draftProfile='custom';table='depots';page=0;changed();drawDraft()
  }
  $('#discardNet').onclick=()=>{draft=null;dirty=false;$('#networkEditor').close();$('#netStale').hidden=!hasEdits()}
  $('#openNet').onclick=()=>$('#networkFile').click()
  $('#networkFile').onchange=async e=>{
    const f=e.target.files[0]
    if(!f)return
    try{
      if(f.size>8388608) throw Error('File exceeds 8 MiB.')
      const input=await api(/\.xlsx$/i.test(f.name)?'read-network':'network-json',f)
      draft={version:1,scale_pct:100,cadence_days:3,target_pct:95,...input}
      draftProfile=draft.outlets.some(x=>x.sku==='PROD-140871')&&draft.start_date==='2025-12-11'?'derived':
        draft.outlets.some(x=>x.outlet==='Store-0001')&&draft.start_date==='2027-01-04'?'edited':'custom'
      table='depots';page=0;changed();drawDraft()
    }catch(err){report(err)}
  }
  $('#netRun').onclick=()=>{
    const label=dirty&&draftProfile===profile?(canResize()?'edited':sourced()?'derived':draftProfile):draftProfile
    run(draft,label).catch(report)
  }
  $('#netHint').textContent=dirty?'Unapplied network draft':'Editing a copy of the active network.'
  drawTable()
}
function drawTable(){
  const rows=draft[table],size=8,cols=initial.fields[table].split(' '), keys=cols.map(k=>k.replace('*',''))
  const pages=Math.max(1,Math.ceil(rows.length/size))
  page=Math.min(page,pages-1)
  $('#nInput').innerHTML='<div class="row tabs">'+initial.networkTables.map(k=>'<button data-ntab="'+k+'" aria-pressed="'+(k===table)+'">'+titles[k]+' <b>'+num(draft[k].length)+'</b></button>').join('')+'</div>'+
    '<p class="sub">'+esc(help[table])+'</p><div class="row"><button id="nImport" class="primary">Import '+titles[table].toLowerCase()+'</button><button id="nAdd">+ Add row</button><button id="nSource">Download table ↓</button><button class="link" id="nClear">Clear rows</button></div>'+
    '<div class="scroll dataGrid"><table><thead><tr><th>Row</th>'+cols.map(k=>'<th>'+esc(k)+'</th>').join('')+'<th></th></tr></thead><tbody>'+
    (rows.slice(page*size,(page+1)*size).map((row,idx)=>{
      const i=idx+page*size
      return '<tr><td>'+(i+2)+'</td>'+keys.map(k=>'<td><input aria-label="'+k+' row '+(i+2)+'" data-nrow="'+i+'" data-key="'+k+'" value="'+esc(row[k])+'"></td>').join('')+
        '<td><button class="link" data-ndel="'+i+'">Remove</button></td></tr>'
    }).join('')||'<tr><td colspan="'+(cols.length+2)+'">No rows. Import a spreadsheet, paste records or add a row.</td></tr>')+
    '</tbody></table></div><div class="row between small"><span>* Required · '+num(rows.length)+' of '+num(initial.limits[table])+' rows · Header is row 1</span>'+
    '<div class="row"><button id="nBack">Previous</button><label>Page <input id="nJump" type="number" min="1" max="'+pages+'" value="'+(page+1)+'"> / '+pages+'</label><button id="nMore">Next</button></div></div>'
  document.querySelectorAll('[data-ntab]').forEach(n=>n.onclick=()=>{table=n.dataset.ntab;page=0;drawTable()})
  document.querySelectorAll('[data-nrow]').forEach(n=>n.oninput=()=>{rows[+n.dataset.nrow][n.dataset.key]=n.value;changed()})
  document.querySelectorAll('[data-ndel]').forEach(n=>n.onclick=()=>{rows.splice(+n.dataset.ndel,1);changed();drawTable()})
  $('#nImport').onclick=()=>startImport(table,records=>{draft[table]=records;page=0;changed();drawTable()})
  $('#nSource').onclick=()=>csv(table+'.csv',rows,keys)
  $('#nAdd').disabled=rows.length>=initial.limits[table]
  $('#nAdd').onclick=()=>{page=Math.floor(rows.length/size);rows.push(Object.fromEntries(keys.map(k=>[k,''])));changed();drawTable();$('[data-nrow="'+(rows.length-1)+'"]').focus()}
  $('#nClear').onclick=()=>{draft[table]=[];changed();drawTable()}
  $('#nBack').disabled=page===0;$('#nMore').disabled=page+1>=pages
  $('#nBack').onclick=()=>{page--;drawTable()};$('#nMore').onclick=()=>{page++;drawTable()}
  $('#nJump').onchange=e=>{if(e.target.value&&e.target.checkValidity()){page=Number(e.target.value)-1;drawTable()}}
}

function growth(){
  if(hasEdits())return warn()
  panel('Test production capacity',
    '<p>Hold store demand and shipping lanes fixed. Increase every DC and SKU’s daily capacity by the same percentage. Compare the best tested policy before and after the increase.</p>'+
    '<form id="growthTest" class="row"><label>Extra capacity (%) <input id="addCapacity" value="50" required inputmode="numeric"></label>'+
    '<label>Added daily cost per DC ('+esc(data.currency)+') <input id="addCost" value="250" required inputmode="decimal"></label>'+
    '<button class="primary">Test increase</button></form><p class="sub small">Illustrative inputs. Include daily staffing and equipment charges. Capacity rounds down by SKU. Opening stocks and truck rates stay unchanged.</p><div id="growthResult" class="stack"></div>')
  const host=$('#growthResult')
  $('#growthTest').oninput=()=>{host.textContent='Inputs changed. Test again to refresh.'}
  $('#growthTest').onsubmit=async e=>{
    e.preventDefault()
    const form=e.target
    form.inert=true
    host.textContent='Comparing…'
    try{
      const g=await api('expansion',{data,added_pct:$('#addCapacity').value,daily_cost:$('#addCost').value})
      if(!host.isConnected)return
      const {before,after}=g
      const threshold=g.break_even_cents==null?'No additional cases were served.':unit(g.break_even_cents)+' revenue per additional filled case covers the modeled increase.'
      host.innerHTML='<div class="scroll"><table><thead><tr><th>Plan</th><th>Policy</th><th>Filled</th><th>Unfilled</th><th>Fill</th><th>Adjusted cost</th></tr></thead><tbody>'+
        [before,after].map((p,i)=>'<tr><td>'+(i?'Expanded':'Current')+'</td><td>'+esc(p.label)+'</td><td>'+num(p.filled)+'</td><td>'+num(p.lost)+'</td><td>'+pct(p.fill_pct)+'</td><td>'+cost(p.adjusted_total_cents)+'</td></tr>').join('')+'</tbody></table></div>'+
        '<div class="metrics">'+metric('Added capacity / day',num(g.added_capacity))+metric('Additional filled cases',num(g.incremental_filled))+metric('Adjusted cost change',cost(g.incremental_cost_cents))+'</div>'+
        '<p class="notice">'+esc(threshold)+' '+(after.eligible?'The expanded policy meets the fill target.':'The expanded policy still misses the fill target.')+'</p>'+
        '<p class="small sub">Break-even uses inventory-adjusted cost change over this period. Revenue must also cover any unmodeled selling costs. Check demand, staffing, margins and contract terms before acting.</p>'+
        '<div class="row"><button id="useExpansion" class="primary">Apply expanded network</button><button id="saveExpansion">Export comparison ↓</button></div>'
      $('#useExpansion').onclick=async()=>{
        try{await run(g.data,profile==='custom'?'custom':sourced()?'derived':'edited');$('#detail').close()}
        catch(err){report(err)}
      }
      $('#saveExpansion').onclick=()=>csv('capacity-test.csv',[before,after].map((p,i)=>({...p,network:i?'expanded':'current',currency:data.currency,base_sha256:result.fingerprint,
         added_pct:g.added_pct,daily_cost_cents_per_dc:g.daily_cost_cents_per_dc,break_even_cents:g.break_even_cents})))
    }catch(err){host.replaceChildren();report(err)}finally{form.inert=false}
  }
}
