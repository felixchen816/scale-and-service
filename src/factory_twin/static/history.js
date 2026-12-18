/** Review historical evidence separately from the forward dispatch plan. */
import {initial, $, esc, num, money, api, panel, csv, state, applyPlan, startImport, toast, report} from './workspace.js'

const sources = {
  production: {
    title: 'Industrial Production Time-Series Dataset from a Beverage Bottling Line',
    by: 'David, Monson & Soares Junior (2026) · Zenodo',
    url: 'https://doi.org/10.5281/zenodo.18146866',
    license: 'CC BY 4.0', terms: 'https://creativecommons.org/licenses/by/4.0/',
    note: 'Adapted daily windows. Product size labels the SKU. Workbook row numbers identify windows. Times use the original unzoned clock, rounded to seconds.',
  },
  deliveries: {
    title: 'Supply Chain Shipment Pricing Dataset',
    by: 'Doby (2023) · USAID, Bureau for Global Health',
    url: 'https://web.archive.org/web/20241217023901id_/https://data.usaid.gov/api/views/a3rc-nmf6',
    license: 'CC BY-ND 4.0', terms: 'https://creativecommons.org/licenses/by-nd/4.0/',
    note: 'Original SCMS file. Destination represents the lane and mode represents service. The scheduled date may have changed. Share the original with attribution. CSV export covers aggregate analysis only.',
  }
}
const views = new Map()
const pageSize = 12
const stamp = value => value ? esc(value.replace('T', ' ').replace('+00:00', ' UTC')) : '—'
const fmt = (n, digits = 0) => n == null ? '—' : num(n, digits)
const pct = n => n == null ? '—' : num(n, 1) + '%'
const usd = cents => cents == null ? 'Unknown' : money(cents, 'USD')
const mins = seconds => seconds == null ? '—' : num(seconds / 60, 1)
const textMatch = (text, query) => text.toLowerCase().includes(query.trim().toLowerCase())
const empty = text => `<p class="notice">${esc(text)}</p>`
let active

function credit(key) {
  const s = sources[key]
  return `<div class="small sub h-credit">Source · <a href="${s.url}" target="_blank" rel="noopener noreferrer">${s.title} ↗</a>
    · ${s.by} · <a href="${s.terms}" target="_blank" rel="noopener noreferrer">${s.license} ↗</a>
    <div>${s.note} No endorsement is implied.</div></div>`
}

function fresh(key, rows = null) {
  const production = key === 'production'
  const utc = production && !!rows?.some(row => /(Z|[+-]\d\d:\d\d)$/.test(String(row.end).trim()))
  const today = new Date()
  // Fresh imports default to today instead of inheriting the historical demonstration cutoff.
  if (!utc) today.setMinutes(today.getMinutes() - today.getTimezoneOffset())
  const cutoff = rows ? today.toISOString().slice(0, production ? 19 : 10) : initial.dates[key]
  return {key, production, rows, cutoff, utc, result: null, busy: false, error: '',
    groupPage: 0, page: 0, query: '', groupQuery: '', monthly: false, focus: null, filter: ''}
}

export async function showHistory(key) {
  if (!views.has(key)) views.set(key, fresh(key))
  active = views.get(key)
  if (!active.result && !active.busy && !active.error) await run(active)
  else render(active)
}

async function run(v) {
  if (v.busy) return
  const body = {as_of: v.cutoff + (v.utc ? 'Z' : '')}
  if (v.rows) body.rows = v.rows
  v.busy = true
  v.error = ''
  if (v === active) render(v)
  try {
    v.result = await api(v.key, body)
    v.applied = body.as_of
    v.page = v.groupPage = 0
    v.focus = null
    v.query = v.groupQuery = v.filter = ''
  } catch (e) {
    v.error = e.message || 'Analysis failed. Check the mapped values and retry.'
    if (v === active) report(e)
  } finally {
    v.busy = false
    if (v === active) render(v)
  }
}

function render(v) {
  const kind = v.production ? 'Production' : 'Delivery'
  const disabled = v.busy ? 'disabled' : ''
  $('#history').innerHTML = `
    <div class="row heading">
      <div><h1>${kind} history</h1>
        <div class="small muted">${v.rows ? 'Imported records' : v.production ? 'Observed bottling runs · Zenodo' : 'Recorded shipments · USAID SCMS'}</div>
      </div>
      <div class="row tools">
        ${v.rows ? `<button id="h-reset" ${disabled}>Load public example</button>` : ''}
        <button id="h-import" class="primary" ${disabled}>Import ${v.key}</button>
      </div>
    </div>
    <form class="card row h-controls" id="h-form">
      <label for="h-date">As of</label>
      <input id="h-date" type="${v.production ? 'datetime-local' : 'date'}" step="1" value="${esc(v.cutoff)}" required ${disabled}>
      ${v.production && v.rows ? `<select id="h-clock" aria-label="Timestamp convention" ${disabled}>
        <option value="local">Unzoned records</option>
        <option value="utc" ${v.utc ? 'selected' : ''}>With offsets · cutoff in UTC</option></select>` : ''}
      <button ${disabled}>Run analysis</button>
      <span class="small muted">${v.production ? 'Only windows finished by this time count.' : 'Only shipments due and delivered by this day count toward lateness.'}</span>
    </form>
    <div id="h-message" role="status"></div>
    <div class="stack" id="h-results"></div>
    ${v.rows ? '' : credit(v.key)}`
  $('#h-import').onclick = () => startImport(v.key, async rows => {
    const next = fresh(v.key, rows)
    views.set(v.key, next)
    active = next
    await run(next)
  })
  if ($('#h-reset')) $('#h-reset').onclick = () => {
    views.delete(v.key)
    showHistory(v.key)
  }
  const readCutoff = () => {
    v.cutoff = $('#h-date').value
    v.utc = $('#h-clock')?.value === 'utc'
  }
  $('#h-form').oninput = () => {
    readCutoff()
    $('#h-message').innerHTML = empty('Cutoff changed. Run analysis to update the results.')
    $('#h-results').hidden = true
  }
  $('#h-form').onsubmit = e => { e.preventDefault(); readCutoff(); run(v) }
  if (v.busy || v.error || v.applied !== v.cutoff + (v.utc ? 'Z' : '')) {
    $('#h-message').innerHTML = empty(v.busy ? 'Checking records…' : v.error || 'Run analysis for this cutoff.')
    return
  }
  const r = v.result
  $('#h-results').innerHTML = `
    ${overview(v)}
    <section class="card h-section">
      <div class="row between h-tools">
        <h2>${v.production ? 'Elapsed seconds per unit' : 'Late deliveries'}</h2>
        <div class="row">
          <input type="search" id="h-group-query" placeholder="${v.production ? 'Find SKU or station' : 'Find lane, mode or month'}"
             aria-label="Search comparison groups" value="${esc(v.groupQuery)}">
          ${v.production ? '<button id="h-preview" class="primary">Preview rates</button>' :
            `<select id="h-mode" aria-label="Compare by"><option>Lane and service</option>
             <option ${v.monthly ? 'selected' : ''}>Scheduled month</option></select>`}
          <button id="h-summary">Export summary CSV</button>
        </div>
      </div>
      <div id="h-chart"></div>
      <details class="h-notes"><summary>Method and limitations</summary>
        <ul>${methods(v).map(s => `<li>${esc(s)}</li>`).join('')}</ul>
        <div class="small muted">Input SHA-256 · ${esc(r.fingerprint)}</div>
      </details>
    </section>
    <section class="card h-section">
      <div class="row between h-tools"><h2 id="h-ledger-title" tabindex="-1">${v.production ? 'Production windows' : 'Shipment records'}</h2>
        <div class="row">
          <input type="search" id="h-query" placeholder="${v.production ? 'Find batch, SKU or station' : 'Find ID, lane or mode'}" aria-label="Search historical records" value="${esc(v.query)}">
          <select id="h-filter" aria-label="Filter historical records">
            <option value="">All ${v.production ? 'accepted windows' : 'shipments'}</option>
            ${(v.production ? ['Train', 'Holdout', 'Crossing'] : ['On time', 'Late', 'Pending', 'Overdue', 'Excluded', 'Unpriced']).map(f =>
              `<option ${f === v.filter ? 'selected' : ''}>${f}</option>`).join('')}
            <option value="issues" ${v.filter === 'issues' ? 'selected' : ''}>Data issues (${num(r.exceptions.length)})</option>
          </select>
          ${v.production || v.rows ? '<button id="h-export">Export CSV</button>' : ''}
        </div>
      </div>
      <div id="h-ledger"></div>
    </section>`
  $('#h-group-query').oninput = e => { v.groupQuery = e.target.value; v.groupPage = 0; chart(v) }
  if ($('#h-mode')) $('#h-mode').onchange = e => {
    v.monthly = !!e.target.selectedIndex
    v.groupPage = 0
    v.groupQuery = $('#h-group-query').value = ''
    v.focus = null
    chart(v)
    ledger(v)
  }
  if (v.production) $('#h-preview').onclick = () => preview(v)
  $('#h-query').oninput = e => { v.query = e.target.value; v.page = 0; ledger(v) }
  $('#h-filter').onchange = e => {
    v.filter = e.target.value
    v.page = 0
    if (v.filter === 'issues') v.focus = null
    ledger(v)
  }
  chart(v)
  ledger(v)
}

function overview(v) {
  const r = v.result, m = r.overall
  const numbers = v.production ? [
    ['Accepted windows', num(m.accepted), `of ${num(m.rows)} rows · ${num(m.excluded)} excluded`],
    ['Station / SKU groups', num(r.groups.length), `${num(m.stations)} stations · ${num(m.skus)} SKUs`],
    ['Held out for review', num(r.groups.reduce((n,g) => n + g.holdout_samples, 0)), 'Latest windows per group'],
    ['Last finish', m.end?.slice(0, 10) || '—', `From ${m.start?.slice(0, 10) || '—'}`]
  ] : [
    ['Late share', pct(m.late_pct), `${num(m.late)} late / ${num(m.eligible)} measured`],
    ['Coverage', pct(m.coverage_pct), `${num(m.shipments)} shipment IDs · ${num(m.excluded)} excluded`],
    ['Pending', num(m.pending), `${num(m.overdue)} already due`],
    ['Known freight · USD', usd(m.freight_cents), `${num(m.priced)} of ${num(m.eligible)} measured shipments priced`]
  ]
  return `<div class="metrics h-metrics">${numbers.map(([label, value, note]) =>
    `<div><span class="small muted">${label}</span><strong>${value}</strong><span class="small sub">${note}</span></div>`).join('')}</div>`
}

function methods(v) {
  return v.production ? [...v.result.assumptions,
    'One visit per batch, SKU and station. Exact repeats count once. Conflicting records are excluded.',
    'Training uses only windows complete when the test period begins. Crossing windows count only in descriptive rates.'
  ] : [
    'Each shipment ID counts once. A delivery on the scheduled day is on time. Pending and excluded shipments are outside the late-share denominator.',
    'Overdue means due by the end of the selected day with no observed delivery. A backlog can make measured lateness look too low.',
    'A known shipment charge counts once in USD. Missing and conflicting charges remain unknown. Data issues include price warnings on otherwise usable shipments.',
    'Scheduled months include only promises through the selected day. Comparing modes does not establish a causal effect, a future transit time or a quote.',
    'These records are independent of the production history and dispatch orders.'
  ]
}

function table(headings, rows) {
  return `<div class="scroll" tabindex="0" role="region" aria-label="${headings[0]} table">
    <table><thead><tr>${headings.map((label,i) => `<th scope="col" class="${i ? 'right' : ''}">${label}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(cells => `<tr>${cells.map((cell,i) => `<td class="${i ? 'right' : ''}">${cell}</td>`).join('')}</tr>`).join('')}</tbody></table>
  </div>`
}

function paginate(root, v, field, rows, size, draw, pageContents) {
  const page = Math.min(v[field], Math.max(0, Math.ceil(rows.length / size) - 1))
  const start = page * size
  const stop = Math.min(start + size, rows.length)
  const label = field === 'page' ? 'records' : 'groups'
  root.innerHTML = rows.length ? pageContents(rows.slice(start, stop)) + `
    <div class="row between h-page small muted">
      <span aria-live="polite">${num(start+1)}–${num(stop)} of ${num(rows.length)} ${label}</span>
      ${rows.length > size ? `<div class="row">
        <button data-page="-1" aria-label="Previous ${label}" ${start ? '' : 'disabled'}>← Previous</button>
        <button data-page="1" aria-label="Next ${label}" ${stop < rows.length ? '' : 'disabled'}>Next →</button>
      </div>` : ''}
    </div>` : empty(`No ${label} for this cutoff and filter. Try another date or clear the search.`)
  for (const button of root.querySelectorAll('[data-page]')) button.onclick = () => {
    v[field] = page + Number(button.dataset.page)
    draw(v)
    const next = root.querySelector(`[data-page="${button.dataset.page}"]:enabled`) || root.querySelector('[data-page]:enabled')
    next?.focus({preventScroll:true})
  }
}

function download(v, label, rows) {
  if (!rows.length) return
  const source = sources[v.key]
  const metadata = {as_of:v.applied, input_sha256:v.result.fingerprint,
    source:v.rows ? 'Imported history' : `${source.by} · ${source.title} · ${source.url}`,
    license:v.rows ? '' : source.terms,
    scope:v.production ? 'Analysis of production windows. Includes any stops within each interval.' :
      'Late share uses due and observed shipments. Freight in USD cents. Missing amounts unknown.'}
  // Keep the header stable even when only some observations have forecast errors.
  csv(`${v.key}-${label}.csv`, rows.map(row => {
    const extra = v.production && label === 'windows' ? {predicted_lot_seconds:'',error_seconds:''} : {}
    return {...extra, ...row, ...metadata}
  }))
}

function groupName(g) {
  return g.month || (g.station ? `${g.station} · ${g.sku}` : `${g.lane} · ${g.service}`)
}

function bar(value, high, label, color = '') {
  if (value == null) return '—'
  return `<span class="h-bar ${color}"><span aria-hidden="true"><i style="width:${100 * value / high}%"></i></span>${label}</span>`
}

function chart(v) {
  const root = $('#h-chart')
  const rows = (v.monthly ? v.result.monthly : v.result.groups)
    .filter(g => textMatch(groupName(g), v.groupQuery))
    .sort((a,b) => v.monthly ? b.month.localeCompare(a.month) :
      v.production ? b.samples - a.samples : b.eligible - a.eligible)
  const explanation = v.production ?
    'Each window counts once. P50 is typical. P90 is slower. Both include any stops. Error is the mean absolute difference in minutes per held-out window.' :
    `${num(v.result.input_rows)} source lines · ${num(v.result.duplicate_lines)} additional lines under repeated IDs · ${num(v.result.unidentified)} without usable IDs. Late share uses only measured shipments.`
  $('#h-summary').disabled = !rows.length
  $('#h-summary').onclick = () => download(v, v.monthly ? 'months' : 'groups', rows)
  const scale = v.production ? Math.max(...rows.map(g => g.p90_seconds)) : 100
  const headers = v.production ?
    ['Station / SKU', 'Windows', 'Units', 'P50 · s/unit', 'P90 · s/unit', 'Median lot · min', 'Test size', 'Error · min'] :
    [v.monthly ? 'Scheduled month' : 'Lane / service', 'Measured', 'On time', 'Late', 'Late share', 'Pending', 'Coverage', 'Priced', 'Freight · USD']
  let visible
  paginate(root,v,'groupPage',rows,7,chart, slice => {
    visible = slice
    return `<p class="small sub">${explanation}</p>` + table(headers, slice.map((g,i) => {
      const button = `<button class="link" data-group="${i}">${esc(groupName(g))}</button>`
      return v.production ?
        [button, num(g.samples), num(g.units), bar(g.p50_seconds,scale,fmt(g.p50_seconds,3)),
          bar(g.p90_seconds,scale,fmt(g.p90_seconds,3),'h-slow'), mins(g.median_lot_seconds),
          num(g.holdout_samples), mins(g.mae_seconds)] :
        [button, num(g.eligible), num(g.on_time), num(g.late),
          bar(g.late_pct,scale,pct(g.late_pct),'h-slow'), num(g.pending), pct(g.coverage_pct),
          num(g.priced), usd(g.freight_cents)]
    }))
  })
  for (const button of root.querySelectorAll('[data-group]')) button.onclick = () => {
    v.focus = visible[button.dataset.group]
    v.filter = $('#h-filter').value = ''
    v.query = $('#h-query').value = ''
    v.page = 0
    ledger(v)
    $('#h-ledger-title').focus()
  }
}

function matches(item, v) {
  const f = v.focus
  if (f && (f.month ? !item.promise.startsWith(f.month) || item.promise > v.applied
    : v.production ? item.sku !== f.sku || item.station !== f.station
    : item.lane !== f.lane || item.service !== f.service)) return false
  if (v.filter === 'Overdue') return item.overdue
  if (v.filter === 'Unpriced') return item.late_days != null && item.freight_cents == null
  return !v.filter || item.status === v.filter || item.split === v.filter.toLowerCase()
}

function ledger(v) {
  const root = $('#h-ledger')
  const issues = v.filter === 'issues'
  const source = issues ? v.result.exceptions : v.production ? v.result.observations : v.result.shipments
  const rows = source.filter(item => {
    if (!issues && !matches(item,v)) return false
    return textMatch([item.id,item.batch_id,item.sku,item.station,item.lane,item.service,
      item.reason,item.field,item.row].join(' '),v.query)
  })
  if ($('#h-export')) {
    $('#h-export').disabled = !rows.length
    $('#h-export').onclick = () => download(v, issues ? 'issues' : v.production ? 'windows' : 'shipments', rows)
  }
  root.innerHTML = `${v.focus ? `<button class="h-clear" id="h-clear">Clear group · ${esc(groupName(v.focus))} ×</button>` : ''}
    <div id="h-pages"></div>`
  if ($('#h-clear')) $('#h-clear').onclick = () => { v.focus = null; v.page = 0; ledger(v); $('#h-query').focus() }
  const headers = issues ? ['Input row', v.production ? 'Field' : 'Shipment ID', 'Issue'] :
    v.production ? ['Batch / window', 'Station', 'SKU', 'Start', 'End', 'Units', 's/unit', 'Test split'] :
      ['Shipment ID', 'Lane', 'Service', 'Scheduled', 'Delivered', 'Outcome', 'Days late', 'Freight · USD']
  let visible
  paginate($('#h-pages'), v,'page',rows,pageSize,ledger, slice => {
    visible = slice
    return table(headers, slice.map((item,i) => {
      const link = text => `<button data-record="${i}" class="link">${esc(text)}</button>`
      if (issues) return [num(item.row), item.id ? link(item.id) : esc(item.field || '—'), esc(item.reason)]
      if (v.production) return [link(item.batch_id),esc(item.station),esc(item.sku),
        stamp(item.start),stamp(item.end),num(item.quantity),num(item.seconds_per_unit,3),esc(item.split)]
      const tone = item.status === 'On time' ? 'good' : item.status === 'Late' ? 'bad' : 'warn'
      return [link(item.id), esc(item.lane),esc(item.service),stamp(item.promise),stamp(item.delivered),
        `<span class="pill ${tone}">${item.overdue ? 'Overdue' : esc(item.status)}</span>`,
        fmt(item.late_days),usd(item.freight_cents)]
    }))
  })
  for (const button of root.querySelectorAll('[data-record]')) button.onclick = () => {
    const item = visible[button.dataset.record]
    const entry = issues ? v.result.shipments.find(x => x.id === item.id) : item
    if (v.production) productionDetail(v,entry)
    else shipmentDetail(entry)
  }
}

function facts(pairs) {
  return `<dl class="h-facts">${pairs.map(([label,html]) =>
    `<dt class="muted small">${label}</dt><dd>${html}</dd>`).join('')}</dl>`
}

function productionDetail(v, item) {
  const g = v.result.groups.find(g => g.sku === item.sku && g.station === item.station)
  const pairs = [
    ['Batch / window',esc(item.batch_id)], ['Input row',num(item.row)],
    ['Station / SKU',esc(groupName(g))], ['Start',stamp(item.start)], ['End',stamp(item.end)],
    ['Observed pace', `${num(item.lot_seconds)} s ÷ ${num(item.quantity)} = ${num(item.seconds_per_unit,3)} s/unit`],
    ['Group span',`${stamp(g.start)} – ${stamp(g.end)}`],
    ['Group split',`${num(g.train_samples)} train · ${num(g.crossing_samples)} crossing · ${num(g.holdout_samples)} holdout`],
    ['This window',esc(item.split)], ['Mean error · signed',`${mins(g.bias_seconds)} min/window`]
  ]
  if (item.error_seconds != null) {
    pairs.push(['Estimated lot',`${num(g.training_p50_seconds,3)} s/unit × ${num(item.quantity)} ≈ ${mins(item.predicted_lot_seconds)} min`],
      ['Estimate − actual',`${mins(item.error_seconds)} min`])
  }
  panel('Production window', facts(pairs) +
    '<p class="small sub">Only earlier completed windows train the held-out estimate. Positive errors mean the estimate was too long.</p>')
}

function shipmentDetail(item) {
  panel('Shipment record', facts([
    ['Shipment ID',esc(item.id)], ['Lane / service',esc(groupName(item))],
    ['Item lines',num(item.lines)], ['Scheduled',stamp(item.promise)], ['Delivered by cutoff',stamp(item.delivered)],
    ['Outcome',esc(item.overdue ? 'Pending · overdue' : item.status)],
    ['Days late',fmt(item.late_days)], ['Shipment freight',usd(item.freight_cents)]
  ]) + (item.reason ? empty(item.reason) : '') +
    '<p class="small sub">Count each shipment once. Only due, delivered records contribute to the late fraction and known freight total.</p>')
}

// Review all matching routes, independent of any chart filter. Only unit_sec changes.
function preview(v) {
  const snapshot = state.data
  const key = row => JSON.stringify([String(row.station).trim(), String(row.sku).trim()])
  const groups = new Map(v.result.groups.map(g => [key(g),g]))
  const stops = new Set((snapshot.stops || []).map(s => String(s.station).trim()))
  const routes = snapshot.routes || []
  const matches = []
  routes.forEach((route,index) => {
    const group = groups.get(key(route))
    if (group) matches.push({route,index,group})
  })
  if (!matches.length) {
    panel('Review route rates', empty('No route matches both station and SKU. Check spelling and case, then import matching production records.'))
    return
  }
  const changedAt = (match, quantile) => {
    const seconds = match.group[quantile + '_seconds']
    return seconds.toFixed(3)
  }
  const origin = v.rows ? 'Imported history' : 'Zenodo bottling history'
  panel('Review route rates', `
    <div><div class="eyebrow">${origin}</div>
      <p class="small sub">${num(matches.length)} of ${num(routes.length)} route steps match both station and SKU across all groups.
      History through ${stamp(v.applied)} · Result ${esc(v.result.fingerprint.slice(0,12))}</p></div>
    <div class="notice warn">These are elapsed seconds per unit. They include any setup or stops within each window. Existing setup, stops and server counts stay unchanged. Check for double counting before applying.</div>
    <p class="small sub">Use only comparable products, volumes and equipment. For a retrospective run, check that production windows ended before the dispatch snapshot (${stamp(snapshot.as_of)}, ${esc(snapshot.timezone)}).</p>
    <div class="row between">
      <label for="h-quantile">Rate to use</label>
      <select id="h-quantile"><option value="p50">P50 · median pace</option><option value="p90">P90 · slower pace</option></select>
    </div>
    <div id="h-diff"></div>
    <div class="row between">
      <span class="small muted" id="h-count" role="status"></span>
      <button class="primary" id="h-apply">Apply rates and rerun</button>
    </div>`)
  const choice = $('#h-quantile')
  const apply = $('#h-apply')
  const display = () => {
    const selected = choice.value
    const changes = []
    const displayRows = matches.map(m => {
      const {route,group} = m
      const next = changedAt(m,selected)
      const valid = +next > 0 && +next <= 1000000
      const changed = valid && +next !== Number(route.unit_sec)
      if (changed) changes.push({index:m.index, next})
      const flags = []
      if (!valid) flags.push('Outside limits')
      if (valid && !changed) flags.push('Unchanged')
      if (+route.setup_sec) flags.push('Setup')
      if (stops.has(String(route.station).trim())) flags.push('Stops')
      if (group.mae_seconds == null) flags.push('No error test')
      return [esc(groupName(group)),esc(route.step),num(group.samples),num(route.unit_sec,3),
        valid ? num(next,3) : '—',flags.join(' · ') || 'Change']
    })
    $('#h-diff').innerHTML = table(['Station / SKU','Step','Windows','Now · s','New · s','Review'],displayRows)
    $('#h-count').textContent = changes.length ? `${num(changes.length)} rate changes · three decimal places` : 'No rates would change.'
    apply.disabled = !changes.length
    apply.onclick = async () => {
      if (snapshot !== state.data) return report(new Error('Dispatch changed. Reopen this preview.'))
      const edited = structuredClone(snapshot)
      for (const {index,next} of changes) edited.routes[index].unit_sec = next
      apply.disabled = choice.disabled = true
      try {
        const name = `${state.demo ? 'Example · simulated orders & charges' : 'Dispatch'} · ${origin} ${selected.toUpperCase()} · ${v.applied}`
        await applyPlan(edited,name,state.demo)
        toast(`Updated ${num(changes.length)} route steps. Undo restores the previous plan.`)
      } catch (e) {
        report(e)
      } finally {
        apply.disabled = choice.disabled = false
      }
    }
  }
  choice.value = matches.some(m => Number(m.route.unit_sec) !== +changedAt(m,'p50')) ? 'p50' : 'p90'
  choice.onchange = display
  display()
}
