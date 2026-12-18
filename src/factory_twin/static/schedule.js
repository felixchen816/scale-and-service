/** Display the scheduler's actual trace. Paused work holds its assigned server. */
import {esc, num, $} from './workspace.js'

const laneCount = 6, rowCount = 10
const sortAt = t => t.start ?? t.ready
const overlaps = (a,b,left,right) => a < right && b > left
const waiting = (op,horizon) => (op.start ?? horizon) - op.ready
const shown = (start,end,total) => `${num(start+1)}–${num(end)} of ${num(total)}`

// A single path per queue keeps the chart small even for thousands of lots.
// Apply all changes at the same instant together, as in the dispatch engine.
function queue(operations, left, right, horizon, x) {
  const events = new Map()
  const add = (t, count) => events.set(t, (events.get(t) || 0) + count)
  for (const op of operations) {
    const end = op.start ?? horizon
    if (op.ready < end && overlaps(op.ready,end,left,right)) {
      add(Math.max(left,op.ready),1)
      add(Math.min(right,end),-1)
    }
  }
  let path = 'M0 0', peak = 0, depth = 0
  for (const [t,change] of [...events].sort((a,b) => a[0]-b[0])) {
    depth += change
    path += `H${x(t)}V${-depth}`
    peak = Math.max(peak,depth)
  }
  return {peak, path:path+'Z'}
}

export function showSchedule(plan, base, data, result, stamp, duration, inspect) {
  const host = $('#gantt')
  const {as_of: first, horizon, stops=[]} = result
  const size = horizon - first
  const ops = plan.orders.flatMap((o,i) => o.trace.map((t,k) =>
    ({...t, i, id:o.id, original:base.orders[i].trace[k]?.finish})))
  host.hidden = !ops.length
  if (!ops.length) { host.replaceChildren(); return }
  const slots = plan.stations.flatMap(s => Array.from({length:s.servers},(_,i) =>
    ({station:s.station,server:i+1})))
  const prefix = ops[0].id.match(/^.+[-_]/)?.[0]
  const compact = prefix && ops.every(t=>t.id.startsWith(prefix) && t.id.length>prefix.length)
  const ranges = [[86400,'24 hours'],[28800,'8 hours'],[7200,'2 hours'],[1800,'30 minutes'],[300,'5 minutes']]
  let page = 0, start = first, span = size, end = horizon
  const when = t => t == null ? '—' : esc(stamp(t,true))
  const elapsed = n => esc(duration(n))
  host.innerHTML = `
    <div class="row between g-tools">
      <h2>Production schedule</h2>
      <div class="row">
        <select id="g-station" aria-label="Schedule station"><option value="">All stations</option>
          ${plan.stations.map(s=>`<option>${esc(s.station)}</option>`).join('')}</select>
        <select id="g-range" aria-label="Schedule time window"><option value="${size}">Full horizon</option>
          ${ranges.filter(([seconds])=>seconds<size).map(([seconds,title])=>`<option value="${seconds}">${title}</option>`).join('')}</select>
        <select id="g-mode" aria-label="Schedule view">
          <option value="chart">Timeline</option><option value="list">Operations table</option>
          <option value="queue">Waited in queue</option><option value="open">Unfinished at horizon</option>
        </select>
      </div>
    </div>
    <div class="row between small muted g-context">
      <span id="g-period" aria-live="polite"></span>
      <div class="row" id="g-shift" hidden>
        <button id="g-back" aria-label="Earlier window">←</button>
        <input id="g-slide" type="range" min="0" aria-label="Window start">
        <button id="g-next" aria-label="Later window">→</button>
      </div>
    </div>
    <div id="g-body"></div>
    <div class="row between small sub g-nav" hidden>
      <span id="g-position"></span>
      <div class="row"><button id="g-prev-page">← Previous</button><button id="g-next-page">Next →</button></div>
    </div>`

  const station = $('#g-station'), mode = $('#g-mode'), slider = $('#g-slide')
  // An integer SVG axis avoids pixel rounding errors while zooming.
  const x = t => Math.round(Math.max(0, Math.min(10000,(t-start)*10000/(end-start)))*1000)/1000
  const clipped = t => overlaps(t.ready,t.finish ?? horizon,start,end)
    || (t.ready === end && end === horizon)
  const atStation = t => !station.value || station.value === t.station
  const pick = (name, view) => {
    station.value = name
    mode.value = view
    draw(0)
    mode.focus()
  }
  function pager(total, width, label) {
    page = Math.min(page,Math.max(0,Math.ceil(total/width)-1))
    $('.g-nav').hidden = total <= width
    const a = page*width, b = Math.min(total,a+width)
    $('#g-position').textContent = label + ' ' + shown(a,b,total)
    $('#g-prev-page').disabled = page === 0
    $('#g-next-page').disabled = b === total
    return [a,b]
  }
  function timeline(records, closures) {
    const lanes = slots.filter(atStation)
    const slice = lanes.slice(...pager(lanes.length,laneCount,'Servers'))
    const count = Math.min(4,end-start)
    const ticks = Array.from({length:count+1},(_,i) => Math.round(start+(end-start)*i/count))
    const clock = new Intl.DateTimeFormat('en-GB',{timeZone:data.timezone,hourCycle:'h23',
      hour:'2-digit',minute:'2-digit',second:start%60||(end-start)%240?'2-digit':undefined,
      ...(end-start >= 86400 ? {month:'short',day:'numeric'} : {})})
    const labels = ticks.map(t=>`<span style="left:${x(t)/100}%" title="${when(t)}">${esc(clock.format(t*1000))}</span>`).join('')
    let body = `<div class="g-line"><div class="g-name">Server</div><div class="g-axis">${labels}</div></div>`
    let dense = false
    for (const name of new Set(slice.map(t=>t.station))) {
      const group = records.filter(t => t.station === name)
      const stops = closures.filter(t => t.station === name)
      const closed = stops.map(t=>`M${x(t.start)} 0H${x(t.end)}V1H${x(t.start)}Z`).join('')
      const info = queue(group,start,end,horizon,x)
      const caption = `${name} · peak queue of ${num(info.peak)} lots · view waits`
      body += `<div class="g-line g-queue">
        <div class="g-name" title="${esc(name)}">${esc(name)}</div>
        <button data-wait="${esc(name)}" class="g-profile" title="${esc(caption)}" aria-label="${esc(caption)}">
          <svg aria-hidden="true" viewBox="0 -${info.peak||1} 10000 ${info.peak||1}" preserveAspectRatio="none"><path d="${info.path}"/></svg>
          <span>Queue peak · ${num(info.peak)}</span>
        </button></div>`
      for (const lane of slice.filter(t => t.station === name)) {
        const jobs = group.filter(t => t.server===lane.server && t.start<end && (t.finish??horizon)>start)
          .sort((a,b) => a.start-b.start)
        const box = t => `M${x(t.start)} 0H${x(t.finish??horizon)}V1H${x(t.start)}Z`
        let marks = ''
        if (jobs.length > 100) {
          dense = true
          marks = `<button data-list="${esc(name)}" class="g-dense" aria-label="View operations for ${esc(name)}">
            <svg aria-hidden="true" viewBox="0 0 10000 1" preserveAspectRatio="none">
              <path d="${jobs.filter(t=>t.finish!=null).map(box).join('')}"/>
              <path class="g-open" d="${jobs.filter(t=>t.finish==null).map(box).join('')}"/>
            </svg></button>`
        } else {
          marks = jobs.map((t,j) => {
            const width = (x(t.finish??horizon)-x(t.start))/100
            const label = `${esc(t.id)} · ${esc(name)} #${lane.server} · step ${t.step} · ${when(t.start)} – ${t.finish==null?'unfinished':when(t.finish)} · waited ${elapsed(waiting(t,horizon))}`
            const title = compact ? `<span>${esc(prefix)}</span>${esc(t.id.slice(prefix.length))}` : esc(t.id)
            return `<button class="g-job ${t.finish==null?'g-open':j%2?'g-alt':''}"
              style="left:${x(t.start)/100}%;width:${width}%" title="${label}" aria-label="${label}" data-job="${t.i}"><bdi>${title}</bdi></button>`
          }).join('')
        }
        body += `<div class="g-line"><div class="g-name">#${lane.server} · ${num(jobs.length)} lots</div>
          <div class="g-track">${marks}${closed ? `<svg class="g-stop" aria-hidden="true" viewBox="0 0 10000 1" preserveAspectRatio="none"><path d="${closed}"/></svg>` : ''}</div>
        </div>`
      }
    }
    const waitingCount = records.filter(t=>t.start==null).length
    return `<div class="g-scroll" role="region" aria-label="Server timeline" tabindex="0">
      <div class="g-chart" style="--step:${100/count}%">${body}</div></div>
      <div class="row small sub g-legend"><span>Completed</span><span>Unfinished</span><span>Closed · ${num(closures.length)} stops</span>
      <button class="link" data-open>${num(records.filter(t=>t.finish==null).length)} unfinished · ${num(waitingCount)} queued at horizon</button></div>
      <div class="small sub">${dense?'Rows above 100 lots open the operations table. ':''}Open a lot to review pickup options. Select a queue to see waits. Closed time pauses work on every server.</div>`
  }

  function table(records, closures) {
    const waitingHere = t => waiting(t,horizon)>0 && overlaps(t.ready,t.start??horizon,start,end)
    const list = (mode.value==='queue' ? records.filter(waitingHere) :
      mode.value==='open' ? records.filter(t=>t.finish==null) : [...records,...closures])
      .sort((a,b)=> mode.value==='queue' ? a.ready-b.ready : sortAt(a)-sortAt(b))
    const rows = list.slice(...pager(list.length,rowCount,'Entries'))
    if (!rows.length) return '<p class="notice">No matching steps in this window. Try another date range or station.</p>'
    const row = t => {
      if (t.i==null) return `<tr><td>Closed</td><td>${esc(t.station)} · all</td><td>—</td><td>—</td>
        <td>${when(t.start)}</td><td>${when(t.end)}</td><td colspan="3">${elapsed(t.end-t.start)} closed</td></tr>`
      const diff = t.finish!=null && t.original!=null ? t.finish-t.original : null
      return `<tr><td><button class="link" data-job="${t.i}">${esc(t.id)}</button></td>
        <td>${esc(t.station)} · ${t.server==null?'Queued':'#'+t.server}</td><td>${t.step}</td>
        <td>${when(t.ready)}</td><td>${when(t.start)}</td><td>${t.finish==null?'Unfinished':when(t.finish)}</td>
        <td>${elapsed(waiting(t,horizon))}</td><td>${num(t.earned_seconds)} / ${num(t.service_seconds)}</td>
        <td>${diff==null?'—':diff===0?'Same':elapsed(Math.abs(diff))+(diff>0?' later':' earlier')}</td></tr>`
    }
    return `<div class="scroll" tabindex="0" role="region" aria-label="Operations">
      <table><thead><tr>${['Order','Station / server','Step','Queued','Start','Finish','Wait','Worked / need · s','Finish vs requested'].map(k=>`<th scope="col">${k}</th>`).join('')}</tr></thead>
      <tbody>${rows.map(row).join('')}</tbody></table></div>
      <div class="small sub">Full steps overlapping this window. Wait starts at queue entry and stops at assignment or the horizon. Work excludes stops.</div>`
  }

  function draw(target) {
    page = target
    start = Math.max(first,Math.min(start,horizon-span))
    end = start+span
    $('#g-period').textContent = `${plan.label} · ${stamp(start,true)} – ${stamp(end,true)} · ${data.timezone}`
    $('#g-shift').hidden = span === size
    $('#g-back').disabled = start===first
    $('#g-next').disabled = end===horizon
    slider.max = size-span
    slider.value = start-first
    slider.setAttribute('aria-valuetext',stamp(start,true))
    const records = ops.filter(t=>atStation(t)&&clipped(t))
    const closures = stops.filter(t=>atStation(t)&&overlaps(t.start,t.end,start,end))
    $('#g-body').innerHTML = mode.value==='chart' ? timeline(records,closures) : table(records,closures)
  }
  station.onchange = mode.onchange = () => draw(0)
  $('#g-range').onchange = e => { span = +e.target.value; draw(0) }
  $('#g-back').onclick = () => { start -= span; draw(0) }
  $('#g-next').onclick = () => { start += span; draw(0) }
  slider.oninput = () => { start = first + Number(slider.value); draw(0) }
  $('#g-prev-page').onclick = () => draw(page-1)
  $('#g-next-page').onclick = () => draw(page+1)
  $('#g-body').onclick = e => {
    const button = e.target.closest('button')
    if (!button) return
    if (button.hasAttribute('data-job')) return inspect(+button.dataset.job)
    if (button.hasAttribute('data-open')) return pick(station.value,'open')
    if (button.hasAttribute('data-wait')) return pick(button.dataset.wait,'queue')
    if (button.hasAttribute('data-list')) pick(button.dataset.list,'list')
  }
  draw(0)
}
