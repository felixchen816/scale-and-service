import {$,esc,num,api,initial,state,applyPlan,report,stale,csv} from './workspace.js'

const specs=key=>initial.fields[key].split(' ')
const fields=key=>specs(key).map(k=>k.replace('*',''))
export const titles={
  depots:'Depots',supply:'Production',lanes:'Lanes',outlets:'Outlets',demand:'Demand',
  orders:'Orders',routes:'Routes',stations:'Stations',stops:'Stops',quotes:'Quotes',
  changes:'Capacity',actuals:'Actuals',production:'Production',deliveries:'Deliveries'
}
export const help={
  depots:'One distribution center per row. Daily fixed overhead and end-of-day holding per case in the selected currency.',
  supply:'One row per DC and SKU. Daily production capacity in cases, opening stock and production cost per new case. Optional tier cost applies to every case produced on a qualifying day.',
  lanes:'Assign each lane to one DC. Enter cases per truck, transit in days, cost per truck and per delivery stop. Group only stores that can share a truck.',
  outlets:'One row per outlet and SKU. Use cases for opening stock, safety target and base daily sales. Enter holding cost per case per day. Each outlet uses one lane.',
  demand:'Optional dated sales or forecast overrides, in cases. Enter a row for each outlet, SKU and date that differs from daily_cases. Missing days use the base rate. Use YYYY-MM-DD.',
  orders:'One row per complete order. Enter SKU and release to produce, or a fixed ready time for packed stock. Step is the first remaining operation. Service is the requested carrier option.',
  routes:'One operation per SKU and step, starting at 1. Each lot requires setup seconds plus quantity × unit seconds on one server. Enter up to three decimals for unit seconds.',
  stations:'One row per work center. Servers is the number of identical parallel machines or crews.',
  stops:'Optional closures. All servers at this station pause together and resume at end. Enter each off-shift period as a stop. Windows may touch but must not overlap.',
  quotes:'One row per departure, lane and service. All orders on a lane can take any service on it. Transit is elapsed minutes. Price is per shipment in the selected currency, without symbols.',
  changes:'Optional. Test up to two separate changes. Enter the higher total server count and the entire incremental charge per run.',
  actuals:'Observed outcomes only. Match order IDs to the original snapshot. Enter the packed time, delivered time or actual freight cost. Empty cells stay unknown.',
  production:'One completed observation per batch ID and station. Use elapsed start and end times and finished quantity. Consistently include or omit UTC offsets.',
  deliveries:'Repeat an ID only for lines of the same shipment. Use delivery dates, e.g. 2025-02-20. Leave delivered blank if still pending. Enter total shipment freight in USD.'
}
const aliases={
  outlet:['store','storeid','outletid','location','shop','branch'], dc:['depot','warehouse','dcid','distributioncenter'],
  date:['salesdate','day','orderdate'], cases:['sales','demand','units','quantity','qty','unitsold','unitssold'],
  holding:['holdingcost','carryingcost'],on_hand:['inventory','stock','openingstock','onhandqty'],safety:['safetystock'],
  lead_days:['leadtime','leadtimedays','transitdays'],daily_cases:['dailyvolume','dailydemand','basecases'],
  id:['orderid','ordernumber','orderno','workorder','workorderid','shipmentid','asndn','salesorder','wo'],
  sku:['item','product','productid','itemnumber','material','itemcode','partnumber','partno'],
  batch_id:['lot','lotid','batch','batchnumber','runid','orderid'],
  station:['machine','resource','workcenter','workcentre','line','operationname'],
  servers:['machines','capacity','machinecount'],lane:['routeid','destination','country','route','shipto','region'],
  service:['mode','shipmentmode','shippingmethod','carrier','requestedservice','shipvia'],
  release:['released','releasedat','releasetime','releasedate','availableat'],
  quantity:['qty','units','goodunits','pieces','orderqty','orderquantity','count','output'],
  promise:['due','duedate','dueat','promisedat','promiseddate','promiseddelivery','scheduleddeliverydate','deliverydeadline'],
  ready:['packed','packedat','readyat','packtime','actualready'],
  delivered:['deliveredat','deliverydate','actualdelivery','deliveredtoclientdate','actualdeliverydate'],
  price:['rate','freight','freightcost','amount','charge','cost'],cost:['price','charge','freight','actualcost','freightcost'],
  freight:['freightcostusd','freightcost','freightusd','charge','cost','price'],
  start:['starttime','startedat','begin'],end:['endtime','finishedat','finishtime','finish','endedat'],
  step:['sequence','op','operation','operationnumber','nextstep'],unit_sec:['secondsperunit','cyclesec','cycletimesec'],
  setup_sec:['setupseconds','setupsecs'],pack_min:['packingminutes','packminutes'],
  transit_min:['transitminutes','minutesintransit'],departure:['pickup','pickupat','departat','pickuptime'],
  cutoff:['cutofftime','bookingdeadline','cutoffat']
}
const slug=s=>s.toLowerCase().replace(/[^a-z0-9]/g,'')
function decodeTable(raw,delimiter){
  // RFC 4180 quoting with TSV and semicolon variants. Fail on malformed records.
  const text=raw.replace(/^\uFEFF/,'').replace(/\r\n?/g,'\n')
  if(text.length>8*1024*1024) throw Error('Use up to 8 MiB of text.')
  if(!delimiter){
    const header=text.split('\n',1)[0].replace(/"(?:[^"]|"")*"/g,'')
    delimiter=[',','\t',';'].sort((a,b)=>header.split(b).length-header.split(a).length)[0]
  }
  const rows=[]
  let row=[],value='',quoted=false,after=false
  for(let i=0;i<=text.length;i++){
    const c=text[i]??'\n'
    if(quoted){
      if(c!=='"') value+=c
      else if(text[i+1]==='"'){value+='"'; i++}
      else {quoted=false; after=true}
    }else if(c===delimiter||c==='\n'){
      row.push(value.trim());value='';after=false
      if(row.length>128) throw Error('Limit text files to 128 columns.')
      if(c==='\n'){
        if(row.some(Boolean)) rows.push(row)
        row=[]
        if(rows.length>25001) throw Error('Limit input to 25,000 records plus headers.')
      }
    }else if(after && /\s/.test(c)) continue
    else if(c==='"'&&!value&&!after) quoted=true
    else if(after||c==='"') throw Error('Check quoting in record '+(rows.length+1)+'.')
    else value+=c
  }
  if(quoted) throw Error('Unclosed quote at end of file.')
  return rows
}
export function startImport(key,commit){
  const host=$('#mapBody'), dialog=$('#mapping')
  dialog.querySelector('.failure')?.remove()
  $('#mapTitle').textContent='Import '+titles[key].toLowerCase()
  host.innerHTML='<p>'+esc(help[key])+'</p><div class="row"><input aria-label="Choose a table" id="sourceFile" type="file" accept=".csv,.tsv,.txt,.xlsx">'+
    '<button id="template" class="link">CSV headers ↓</button></div><div id="sheets"></div>'+
    '<details id="pasteBox" open><summary>Paste CSV or tab-separated rows with headers</summary><textarea rows="4" id="paste" aria-label="Paste data"></textarea>'+
    '<div class="row"><button id="parse">Preview columns</button><select id="delim" aria-label="Delimiter"><option value="">Auto detect</option><option value=",">Comma</option><option value="tab">Tab</option><option value=";">Semicolon</option></select></div></details>'+
    '<div id="match"></div><p class="small sub">Up to '+num(initial.limits[key])+' rows. Use UTF-8 text up to 8 MiB or values-only .xlsx up to 4 MiB. Keep IDs as text. Only mapped columns enter the analysis. Excel files are processed on the local server.</p>'
  dialog.showModal(); dialog.scrollTop=0
  $('#template').onclick=()=>csv(key+'.csv',[],fields(key))
  function clear(){dialog.querySelector('.failure')?.remove();$('#match').replaceChildren()}
  function preview(rows){
    clear()
    const [names,...body]=rows
    if(!body.length||body.length>initial.limits[key]) throw Error('Supply headers and 1–'+num(initial.limits[key])+' data rows.')
    const ix=body.findIndex(r=>r.length!==names.length)
    if(ix>=0) throw Error('Record '+(ix+2)+' has '+body[ix].length+' cells. Expected '+names.length+'. Check delimiters and quotes.')
    const norm=names.map(slug)
    $('#pasteBox').open=false
    $('#match').innerHTML='<div class="stack"><div class="row between"><h3>'+num(body.length)+' records · match columns</h3><span class="sub small">* Required header</span></div>'+
      '<div class="scroll"><table><thead><tr><th>Field</th><th>Input column</th><th>First value</th></tr></thead><tbody>'+
      specs(key).map(title=>{
        const k=title.replace('*','')
        let i=norm.indexOf(slug(k))
        if(i<0) i=norm.findIndex(n=>aliases[k]?.includes(n))
        if(key==='deliveries'&&k==='id'&&norm.includes('asndn')) i=norm.indexOf('asndn')
        return '<tr><td><label for="col_'+k+'">'+esc(title)+'</label></td><td><select id="col_'+k+'"><option value="">Skip</option>'+
          names.map((name,j)=>'<option value="'+j+'" '+(i===j?'selected':'')+'>'+esc((j+1)+' · '+name)+'</option>').join('')+'</select></td><td id="ex_'+k+'"></td></tr>'
      }).join('')+'</tbody></table></div><div class="row"><button class="primary" id="accept">Use '+num(body.length)+' rows</button>'+
      '<span class="small sub">Replaces this table only. Review the mapping before use.</span></div></div>'
    for(const k of fields(key)){
      const col=$('#col_'+k)
      col.onchange=()=>{$('#ex_'+k).textContent=body[0][col.value]||'—'}
      col.onchange()
    }
    $('#accept').onclick=async()=>{
      try{
        const chosen=new Set(),mapping=[]
        for(const title of specs(key)){
          const k=title.replace('*',''), value=$('#col_'+k).value
          if(!value&&title.endsWith('*')) throw Error('Choose a column for '+k+'.')
          if(value&&chosen.has(value)) throw Error('A source column has been mapped twice. Check '+k+'.')
          if(value){mapping.push([k,+value]);chosen.add(value)}
        }
        const data=body.map(row=>Object.fromEntries(mapping.map(([k,j])=>[k,String(row[j]).trim()])))
        dialog.close();await commit(data)
      }catch(err){report(err)}
    }
  }
  function parse(){
    clear()
    try{preview(decodeTable($('#paste').value,$('#delim').value==='tab'?'\t':$('#delim').value))}
    catch(err){report(err)}
  }
  $('#parse').onclick=parse
  $('#paste').oninput=$('#delim').onchange=clear
  $('#sourceFile').onchange=async e=>{
    const f=e.target.files[0];if(!f) return
    clear();$('#sheets').replaceChildren();$('#paste').value=''
    async function readSheet(name=''){
      clear()
      try{
        const info=await api('sheet?sheet='+encodeURIComponent(name),f)
        if(!dialog.open)return
        $('#sheets').innerHTML='<label>Sheet <select id="sheet">'+info.sheets.map(s=>'<option '+(s===info.sheet?'selected':'')+'>'+esc(s)+'</option>').join('')+'</select></label>'
        $('#sheet').onchange=()=>readSheet($('#sheet').value)
        preview(info.rows)
      }catch(err){report(err)}
    }
    try{
      if(f.size>8388608) throw Error('File exceeds 8 MiB.')
      if(/\.xlsx$/i.test(f.name)) return await readSheet()
      $('#paste').value=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer());parse()
    }catch(err){report(err)}
  }
}

let draft,origin,dirty=false,demo,tab,offset
export const pendingEdits=()=>dirty
export function clearDraft(){draft=null;dirty=false}
function changed(){
  dirty=true
  $('#draftState').textContent='Draft · previous results stay unchanged until you run.'
  stale()
}
function blank(){
  const local=d=>new Date(d-d.getTimezoneOffset()*60000).toISOString().slice(0,16)
  const now=new Date()
  now.setMinutes(0,0,0)
  return {version:2,as_of:local(now),horizon:local(new Date(+now+86400000)),
    timezone:Intl.DateTimeFormat().resolvedOptions().timeZone,currency:'USD',buffer_min:0,
    ...Object.fromEntries(initial.tables.map(k=>[k,[]]))}
}
function setDraft(data,label,isDemo=false){
  draft=structuredClone(data); origin=label; demo=isDemo
  for(const key of initial.tables) draft[key]??=[]
  tab='orders';offset=0;changed();editor()
}
function editor(){
  $('#editor').querySelector('.failure')?.remove()
  $('#draft').innerHTML='<div class="row"><button id="new">New empty plan</button><button id="open">Open Excel or JSON plan</button><input id="planFile" hidden type="file" accept=".xlsx,.json"><button id="demo">Load example</button><button class="link" id="discard">Discard draft</button></div>'+
    '<p class="notice '+(demo?'warn':'')+'">'+esc(origin)+'. '+(demo?'Start with New empty plan for your data. Replacing a table here keeps the other example rows. ':'')+
    'For packed orders, fill Orders and Quotes. To schedule production, add Stations and Routes. Use YYYY-MM-DD HH:MM[:SS] in the plant time zone or supply an offset.</p>'+
    '<div class="row settings">'+Object.entries({as_of:'Snapshot',horizon:'Production end',timezone:'IANA time zone',currency:'Currency',buffer_min:'Buffer (min)'}).map(([k,title])=>
      '<label>'+title+(k==='currency'?'<select id="setting_currency">'+initial.currencies.map(c=>'<option '+(c===draft.currency?'selected':'')+'>'+c+'</option>').join('')+'</select>':
      '<input id="setting_'+k+'" value="'+esc(draft[k]??0)+'">')+'</label>').join('')+'</div><div id="grid" class="stack"></div>'+
      '<div class="small muted">Drafts stay in this tab. The server validates and calculates in memory. Export your validated plan to keep a copy.</div>'
  $('#new').onclick=()=>setDraft(blank(),'Custom plan')
  $('#demo').onclick=()=>setDraft(initial.input,'Example · simulated orders & charges',true)
  $('#discard').onclick=()=>{clearDraft();$('#editor').close();stale()}
  $('#open').onclick=()=>$('#planFile').click()
  $('#planFile').onchange=async e=>{
    const f=e.target.files[0];if(!f)return
    try{
      if(f.size>8388608) throw Error('File exceeds 8 MiB.')
      const data=await api(/\.xlsx$/i.test(f.name)?'read-plan':'read-json',f)
      const sample=data.orders?.some(row=>initial.input.orders.some(o=>o.id===row.id))
      setDraft(data,sample?'Imported · contains example order IDs':'Imported plan',sample)
    }catch(err){report(err)}
  }
  document.querySelectorAll('.settings input,.settings select').forEach(el=>el.oninput=()=>{
    draft[el.id.slice(8)]=el.value;changed()
  })
  grid()
}
function grid(){
  const rows=draft[tab],size=8,cols=fields(tab)
  offset=Math.min(offset,Math.max(0,Math.floor((rows.length-1)/size)*size))
  $('#grid').innerHTML='<div class="row tabs">'+initial.tables.map(k=>'<button data-tab="'+k+'" aria-pressed="'+(k===tab)+'">'+titles[k]+' <b>'+num(draft[k].length)+'</b></button>').join('')+'</div>'+
    '<p class="sub">'+esc(help[tab])+'</p><div class="row"><button class="primary" id="import">Import '+titles[tab].toLowerCase()+'</button><button id="add">+ Add row</button><button id="sourceCSV">Download table ↓</button>'+
    '<button class="link" id="clearTable">Clear rows</button></div>'+
    '<div class="scroll dataGrid"><table><thead><tr><th>Row</th>'+specs(tab).map(k=>'<th>'+esc(k)+'</th>').join('')+'<th></th></tr></thead><tbody>'+
    (rows.slice(offset,offset+size).map((row,idx)=>{
      const i=idx+offset
      return '<tr><td>'+(i+2)+'</td>'+cols.map(k=>'<td><input aria-label="'+k+' row '+(i+2)+'" data-row="'+i+'" data-field="'+k+'" value="'+esc(row[k])+'" class="'+(['start','end','ready','release','promise','departure','cutoff','delivered'].includes(k)?'dateCell':'')+'"></td>').join('')+
        '<td><button class="link" data-delete="'+i+'">Remove</button></td></tr>'
    }).join('')||'<tr><td colspan="'+(cols.length+2)+'">No rows. Import a table, paste records or add a row.</td></tr>')+
    '</tbody></table></div><div class="row between small"><span>* Required · '+num(rows.length)+' of '+num(initial.limits[tab])+' rows · Header is row 1</span>'+
    '<div class="row"><button id="backRows">Previous</button><label>Page <input id="jump" type="number" min="1" max="'+Math.max(1,Math.ceil(rows.length/size))+'" value="'+(offset/size+1)+'"></label><button id="moreRows">Next</button></div></div>'
  document.querySelectorAll('[data-tab]').forEach(n=>n.onclick=()=>{tab=n.dataset.tab;offset=0;grid()})
  document.querySelectorAll('[data-row]').forEach(n=>n.oninput=()=>{rows[+n.dataset.row][n.dataset.field]=n.value;changed()})
  document.querySelectorAll('[data-delete]').forEach(n=>n.onclick=()=>{rows.splice(+n.dataset.delete,1);changed();grid()})
  $('#import').onclick=()=>startImport(tab,data=>{draft[tab]=data;offset=0;changed();grid()})
  $('#sourceCSV').onclick=()=>csv(tab+'.csv',rows,cols)
  $('#add').disabled=rows.length>=initial.limits[tab]
  $('#add').onclick=()=>{offset=Math.floor(rows.length/size)*size;rows.push(Object.fromEntries(cols.map(k=>[k,''])));changed();grid();$('[data-row="'+(rows.length-1)+'"]').focus()}
  $('#clearTable').onclick=()=>{draft[tab]=[];changed();grid()}
  $('#backRows').disabled=offset===0;$('#moreRows').disabled=offset+size>=rows.length
  $('#backRows').onclick=()=>{offset-=size;grid()};$('#moreRows').onclick=()=>{offset+=size;grid()}
  $('#jump').onchange=e=>{if(e.target.value&&e.target.checkValidity()){offset=(Number(e.target.value)-1)*size;grid()}}
}
export function editPlan(key='orders'){
  if(!dirty){
    draft=structuredClone(state.data)
    for(const k of initial.tables) draft[k]??=[]
    origin=state.origin;demo=state.demo
    draft.buffer_min=$('#buffer').value
  }
  tab=key;offset=0
  $('#draftState').textContent=dirty?'Unapplied draft':'Editing a copy of the current plan'
  editor()
  $('#editor').showModal()
  $('#editor').scrollTop=0
}
document.getElementById('run').onclick=async()=>{
  try{
    $('#draft').inert=true;$('#run').disabled=true
    await applyPlan(draft,demo?'Example-based · check simulated inputs':origin,demo,true)
  }catch(err){report(err)}
  finally{$('#draft').inert=false;$('#run').disabled=false}
}
