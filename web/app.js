'use strict';
// V4Invest web UI. All server text is inserted with textContent, never as HTML.
const $ = (id) => document.getElementById(id);
const fa = new Intl.NumberFormat('fa-IR');
const fa1 = new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 1 });
const pct = new Intl.NumberFormat('fa-IR', { style: 'percent', maximumFractionDigits: 1 });

const STANCE = { buy_candidate: 'کاندید خرید', hold: 'نگه‌داری', sell_candidate: 'کاندید فروش', insufficient_data: 'داده‌ی ناکافی' };
const DIM = { momentum: 'روند', risk: 'ریسک (کمتر بهتر)', liquidity: 'نقدشوندگی', valuation: 'ارزش‌گذاری', quality: 'کیفیت', flow: 'جریان پول' };
const METRIC = {
  return_20d: ['بازده ۲۰ روزه', 'pct'], return_60d: ['بازده ۶۰ روزه', 'pct'], return_120d: ['بازده ۱۲۰ روزه', 'pct'],
  above_sma50: ['فاصله از میانگین ۵۰', 'pct'], sma50_over_sma200: ['میانگین ۵۰ به ۲۰۰', 'pct'],
  volatility_60d: ['نوسان سالانه', 'pct'], max_drawdown_240d: ['بیشترین افت یک‌ساله', 'pct'],
  median_value_60d: ['ارزش معاملات روزانه (ریال)', 'num'], earnings_yield: ['بازده سود (E/P)', 'pct'],
  book_to_price: ['ارزش دفتری به قیمت', 'ratio'], dividend_yield: ['بازده نقدی', 'pct'], roe: ['بازده حقوق صاحبان سهام', 'pct'],
  net_margin: ['حاشیه سود خالص', 'pct'], operating_cash_conversion: ['جریان نقد به سود', 'ratio'],
  buyer_power_20d: ['قدرت خریدار حقیقی', 'ratio'], net_inflow_ratio_20d: ['ورود پول به ارزش معاملات', 'pct'],
};
const MISSING = {
  'corporate-action source': 'منبع رویدادهای شرکتی (افزایش سرمایه و سود نقدی)',
  'individual/institutional flows': 'جریان پول حقیقی و حقوقی',
};
const FACT_EXTRA = { gross_profit: 'سود ناخالص', operating_income: 'سود عملیاتی', total_assets: 'جمع دارایی‌ها', total_liabilities: 'جمع بدهی‌ها' };
const FACT = { revenue: 'درآمد', net_income: 'سود خالص', eps: 'سود هر سهم (EPS)', dps: 'سود نقدی هر سهم', total_equity: 'حقوق صاحبان سهام', operating_cash_flow: 'جریان نقد عملیاتی', shares_outstanding: 'تعداد سهام' };
const REASON = {
  'no corporate-action source; unadjusted prices used': 'منبع رویدادهای شرکتی ندارد؛ قیمت‌ها تعدیل نشده‌اند',
  'loss-making on trailing earnings': 'زیان‌ده در دوازده ماه اخیر',
  'capped at hold: low liquidity': 'به‌دلیل نقدشوندگی کم حداکثر «نگه‌داری»',
  'capped at hold: loss-making': 'به‌دلیل زیان‌دهی حداکثر «نگه‌داری»',
};

function el(tag, text, cls) { const n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n; }
function fmt(value, kind) {
  if (value == null) return '—';
  const v = Number(value);
  if (kind === 'pct') return pct.format(v);
  if (kind === 'ratio') return fa1.format(v);
  return fa.format(Math.round(v));
}
function rial(text) { return text == null ? '—' : fa.format(Number(text)); }

// Theme: stored choice, otherwise the system setting.
const saved = localStorage.getItem('v4i-theme');
if (saved) document.documentElement.dataset.theme = saved;
$('theme').addEventListener('click', () => {
  const dark = getComputedStyle(document.documentElement).colorScheme === 'dark';
  document.documentElement.dataset.theme = dark ? 'light' : 'dark';
  localStorage.setItem('v4i-theme', document.documentElement.dataset.theme);
});

fetch('/api/meta').then((r) => r.json()).then((m) => { $('demo').hidden = !m.demo; }).catch(() => {});

// Search with suggestions and keyboard navigation.
const input = $('q'), list = $('suggestions');
let timer = null, active = -1, items = [], seq = 0;
function closeList() { list.hidden = true; input.setAttribute('aria-expanded', 'false'); active = -1; }
function renderSuggestions(results) {
  items = results; list.replaceChildren();
  results.forEach((r, i) => {
    const li = el('li'); li.id = `opt-${i}`; li.setAttribute('role', 'option');
    li.append(el('strong', r.symbol), el('span', `${r.name}${r.sector ? ' · ' + r.sector : ''}`, 'muted small'));
    li.addEventListener('mousedown', (e) => { e.preventDefault(); choose(i); });
    list.append(li);
  });
  list.hidden = results.length === 0; input.setAttribute('aria-expanded', String(!list.hidden));
  $('status').textContent = results.length ? '' : 'نتیجه‌ای پیدا نشد.';
}
function highlight(i) {
  [...list.children].forEach((li, j) => li.setAttribute('aria-selected', String(j === i)));
  active = i; input.setAttribute('aria-activedescendant', i >= 0 ? `opt-${i}` : '');
}
function choose(i) { const r = items[i]; if (!r) return; input.value = ''; closeList(); go(r.symbol); }
input.addEventListener('input', () => {
  clearTimeout(timer);
  const q = input.value.trim();
  if (!q) { closeList(); return; }
  timer = setTimeout(async () => {
    const mine = ++seq;
    try {
      const r = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
      if (mine === seq) renderSuggestions(r.ok ? await r.json() : []);
    } catch { $('status').textContent = 'ارتباط با سرور برقرار نشد.'; }
  }, 180);
});
input.addEventListener('keydown', (e) => {
  if (e.key === 'ArrowDown' && items.length) { e.preventDefault(); list.hidden = false; highlight((active + 1) % items.length); }
  else if (e.key === 'ArrowUp' && items.length) { e.preventDefault(); highlight((active - 1 + items.length) % items.length); }
  else if (e.key === 'Enter') { e.preventDefault(); if (active >= 0) choose(active); else if (input.value.trim()) { closeList(); go(input.value.trim()); input.value = ''; } }
  else if (e.key === 'Escape') closeList();
});
input.addEventListener('blur', () => setTimeout(closeList, 100));
$('profile').addEventListener('change', route);

async function load(query) {
  $('status').textContent = 'در حال بارگذاری…';
  try {
    const r = await fetch(`/api/dossier?q=${encodeURIComponent(query)}&profile=${$('profile').value}`);
    const data = await r.json();
    if (!r.ok || !data.found) { $('dossier').hidden = true; $('status').textContent = data.error || 'نمادی با این نام پیدا نشد.'; return; }
    render(data); $('status').textContent = '';
  } catch { $('status').textContent = 'ارتباط با سرور برقرار نشد.'; }
}

function render(d) {
  const id = d.identity, s = d.score;
  $('d-symbol').textContent = id.symbol;
  $('d-name').textContent = id.name;
  $('d-meta').textContent = [id.sector, id.instrument_type === 'stock' ? 'سهم' : id.instrument_type, `منبع: ${id.records.map((r) => r.source_id).join('، ')}`].filter(Boolean).join(' · ');
  const stance = s ? s.stance : 'insufficient_data';
  $('d-stance').textContent = STANCE[stance]; $('d-stance').className = `stance ${stance}`;
  $('d-composite').textContent = s && s.composite != null ? fa1.format(s.composite) + ' از ۱۰۰' : '—';
  $('d-confidence').textContent = s ? fa.format(s.confidence) + '٪' : '—';
  $('d-price').textContent = d.prices ? rial(d.prices.last.close) + ' ریال' : '—';
  const f = d.prices && d.prices.freshness;
  $('d-fresh').textContent = d.prices ? `آخرین روز معاملاتی: ${new Date(d.prices.last.trade_date).toLocaleDateString('fa-IR')}${f ? ` · وضعیت: ${{ fresh: 'به‌روز', stale: 'قدیمی', unknown: 'نامعلوم', conflict: 'متناقض' }[f.state]}` : ''}` : '';
  chart(d.chart || []);

  const dims = $('dimensions'); dims.replaceChildren();
  Object.entries(DIM).forEach(([key, label]) => {
    const v = s && s.dimensions[key].score;
    const row = el('li', null, 'bar-row'), bar = el('div', null, 'bar'), fill = el('span');
    fill.style.width = `${v == null ? 0 : v}%`; bar.append(fill);
    bar.setAttribute('role', 'meter'); bar.setAttribute('aria-valuemin', '0'); bar.setAttribute('aria-valuemax', '100');
    bar.setAttribute('aria-valuenow', String(v ?? 0)); bar.setAttribute('aria-label', label);
    row.append(el('span', label), bar, el('span', v == null ? '—' : fa.format(Math.round(v)), 'small'));
    dims.append(row);
  });

  const name = (k) => (METRIC[k] ? METRIC[k][0] : k);
  const fill = (target, entries) => { $(target).replaceChildren(...(entries.length ? entries : ['—']).map((t) => el('li', t))); };
  fill('strengths', s ? s.strengths.map((t) => { const [k, v] = t.split(' '); return `${name(k)} (${fa.format(v)})`; }) : []);
  fill('weaknesses', s ? s.weaknesses.map((t) => { const [k, v] = t.split(' '); return `${name(k)} (${fa.format(v)})`; }) : []);
  fill('reasons', s ? s.reasons.map((r) => REASON[r] || r) : []);

  const ft = $('fundamentals').tBodies[0]; ft.replaceChildren();
  Object.entries(FACT).forEach(([k, label]) => {
    const fact = d.fundamentals[k]; const tr = el('tr');
    const value = fact ? (k === 'eps' || k === 'dps' || k === 'shares_outstanding' ? fa.format(Number(fact.value)) : fa.format(Math.round(Number(fact.value) / 1e9)) + ' میلیارد ریال') : '—';
    tr.append(el('td', label), el('td', value, 'num')); ft.append(tr);
  });

  const fl = $('flows'); fl.replaceChildren();
  if (d.flows) {
    fl.append(el('dt', 'ورود پول حقیقی'), el('dd', fa.format(Math.round(Number(d.flows.individual_net_inflow) / 1e9)) + ' میلیارد ریال'),
      el('dt', 'سرانه خرید به فروش'), el('dd', d.flows.buyer_power == null ? '—' : fa1.format(Number(d.flows.buyer_power))),
      el('dt', 'تعداد روز'), el('dd', fa.format(d.flows.days)));
  } else fl.append(el('dt', 'داده‌ای ثبت نشده است'));

  const mt = $('metrics').tBodies[0]; mt.replaceChildren();
  Object.entries(METRIC).forEach(([k, [label, kind]]) => {
    const m = s && s.metrics[k]; const tr = el('tr');
    tr.append(el('td', label), el('td', m ? fmt(m.value, kind) : '—', 'num'), el('td', m ? fa.format(Math.round(m.score)) : '—', 'num'));
    mt.append(tr);
  });

  $('d-complete').textContent = pct.format(d.completeness);
  fill('missing', d.missing.map((m) => {
    if (MISSING[m]) return MISSING[m];
    if (m.startsWith('financial facts: ')) return 'صورت‌های مالی: ' + m.slice(17).split(', ').map((k) => FACT[k] || FACT_EXTRA[k] || k).join('، ');
    if (m.startsWith('daily prices from ')) return 'قیمت روزانه از ' + m.slice(18);
    return m;
  }));
  $('dossier').hidden = false;
}

function chart(points) {
  const box = $('chart'); box.replaceChildren();
  if (points.length < 2) { box.textContent = 'داده‌ی کافی برای نمودار نیست.'; return; }
  const values = points.map((p) => Number(p.c)), min = Math.min(...values), max = Math.max(...values);
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'), line = document.createElementNS(ns, 'polyline');
  svg.setAttribute('viewBox', '0 0 100 40'); svg.setAttribute('preserveAspectRatio', 'none');
  line.setAttribute('points', values.map((v, i) => `${(i / (values.length - 1)) * 100},${38 - ((v - min) / (max - min || 1)) * 36}`).join(' '));
  svg.append(line); box.append(svg);
  const change = values[values.length - 1] / values[0] - 1;
  box.setAttribute('aria-label', `نمودار قیمت؛ تغییر ${pct.format(change)} در ${fa.format(points.length)} روز`);
  box.style.direction = 'ltr';
}

// ---- Market overview -------------------------------------------------------------------
const WATCH_KEY = 'v4i-watch';
const watch = new Set(JSON.parse(localStorage.getItem(WATCH_KEY) || '[]'));
let market = null, sortKey = 'rank', sortDir = 1, filter = 'all';
const compact = new Intl.NumberFormat('fa-IR', { notation: 'compact', maximumFractionDigits: 1 });
const signed = (v) => (v == null ? '—' : (v > 0 ? '+' : '') + pct.format(v));
const tone = (v) => (v == null || v === 0 ? '' : v > 0 ? 'up' : 'down');

function go(symbol) { location.hash = `#/s/${encodeURIComponent(symbol)}`; }

function route() {
  const m = location.hash.match(/^#\/s\/(.+)$/);
  if (m) {
    const symbol = decodeURIComponent(m[1]);
    $('market').hidden = true; $('nav-sep').hidden = false; $('nav-current').textContent = symbol;
    load(symbol);
  } else {
    $('dossier').hidden = true; $('nav-sep').hidden = true; $('nav-current').textContent = '';
    $('market').hidden = false; loadMarket();
  }
  window.scrollTo(0, 0);
}

async function loadMarket() {
  $('status').textContent = 'در حال بارگذاری بازار…';
  try {
    const r = await fetch(`/api/market?profile=${$('profile').value}`);
    market = await r.json();
    if (!r.ok) throw new Error(market.error);
    $('status').textContent = '';
    renderMarket();
  } catch { $('status').textContent = 'بارگذاری بازار ممکن نشد.'; }
}

function stat(label, value, cls) { const d = el('div', null, 'stat'); d.append(el('span', label), el('strong', value, cls)); return d; }
function moverList(target, rows, key) {
  $(target).replaceChildren(...rows.map((r) => {
    const li = el('li'); li.tabIndex = 0;
    const v = key === 'value' ? compact.format(Number(r.value)) : signed(r.change_1d);
    li.append(el('strong', r.symbol), el('span', v, key === 'value' ? 'muted' : tone(r.change_1d)));
    li.addEventListener('click', () => go(r.symbol));
    li.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(r.symbol); });
    return li;
  }));
}
function heatColor(v) {
  if (v == null) return '#7b8794';
  const t = Math.min(1, Math.abs(v) / 0.03);
  return v >= 0 ? `hsl(152 55% ${44 - t * 16}%)` : `hsl(4 62% ${52 - t * 14}%)`;
}
function sparkline(values) {
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'), line = document.createElementNS(ns, 'polyline');
  const nums = values.map(Number), min = Math.min(...nums), max = Math.max(...nums);
  svg.setAttribute('viewBox', '0 0 100 30'); svg.setAttribute('preserveAspectRatio', 'none');
  svg.setAttribute('class', `spark ${nums[nums.length - 1] >= nums[0] ? 'up' : 'down'}`); svg.setAttribute('aria-hidden', 'true');
  line.setAttribute('points', nums.map((v, i) => `${(i / Math.max(1, nums.length - 1)) * 100},${28 - ((v - min) / (max - min || 1)) * 26}`).join(' '));
  svg.append(line); return svg;
}

function renderMarket() {
  const s = market.summary;
  $('stats').replaceChildren(
    stat('ارزش کل بازار (ریال)', s.market_cap ? compact.format(Number(s.market_cap)) : '—'),
    stat('ارزش معاملات روز (ریال)', s.value ? compact.format(Number(s.value)) : '—'),
    stat('مثبت / منفی', `${fa.format(s.advancers)} / ${fa.format(s.decliners)}`),
    stat('کاندید خرید / فروش', `${fa.format(s.buy_candidates)} / ${fa.format(s.sell_candidates)}`),
    stat('آخرین روز معاملاتی', s.last_trade_date ? new Date(s.last_trade_date).toLocaleDateString('fa-IR') : '—'));
  moverList('gainers', market.gainers, 'change'); moverList('losers', market.losers, 'change'); moverList('traded', market.most_traded, 'value');
  const total = market.sectors.reduce((t, sec) => t + Number(sec.market_cap), 0);
  $('heatmap').replaceChildren(...market.sectors.map((sec) => {
    const b = el('button', null, 'tile'); b.type = 'button'; b.style.background = heatColor(sec.change_1d);
    const share = total ? Number(sec.market_cap) / total : 0; b.style.flexBasis = `max(110px, ${(share * 240).toFixed(1)}%)`; b.style.minHeight = `${64 + Math.round(share * 160)}px`;
    b.append(el('strong', sec.sector), el('span', signed(sec.change_1d)), el('small', `${fa.format(sec.count)} نماد`));
    b.setAttribute('aria-label', `${sec.sector}، تغییر ${signed(sec.change_1d)}، ${fa.format(sec.count)} نماد`);
    b.addEventListener('click', () => { $('sector').value = sec.sector; renderTable(); $('market-table').scrollIntoView({ behavior: 'smooth' }); });
    return b;
  }));
  const select = $('sector'), current = select.value;
  select.replaceChildren(el('option', 'همه‌ی صنایع'), ...market.sectors.map((sec) => { const o = el('option', sec.sector); o.value = sec.sector; return o; }));
  select.firstChild.value = ''; select.value = current;
  renderTable();
}

function renderTable() {
  const sector = $('sector').value;
  let rows = market.rows.filter((r) => (!sector || r.sector === sector)
    && (filter === 'all' || (filter === 'watch' ? watch.has(r.symbol) : r.stance === filter)));
  rows = rows.slice().sort((a, b) => {
    const x = a[sortKey], y = b[sortKey];
    if (x == null) return 1; if (y == null) return -1;
    return (typeof x === 'string' && isNaN(Number(x)) ? x.localeCompare(y, 'fa') : Number(x) - Number(y)) * sortDir;
  });
  document.querySelectorAll('#market-table th[data-sort]').forEach((th) => {
    th.setAttribute('aria-sort', th.dataset.sort === sortKey ? (sortDir > 0 ? 'ascending' : 'descending') : 'none');
  });
  const body = $('market-table').tBodies[0];
  if (!rows.length) { const tr = el('tr'), td = el('td', filter === 'watch' ? 'واچ‌لیست خالی است؛ با ستاره اضافه کنید.' : 'موردی نیست.'); td.colSpan = 12; tr.append(td); body.replaceChildren(tr); return; }
  body.replaceChildren(...rows.map((r) => {
    const tr = el('tr'); tr.tabIndex = 0;
    const star = el('button', '★', 'star'); star.type = 'button';
    star.setAttribute('aria-pressed', String(watch.has(r.symbol))); star.setAttribute('aria-label', `واچ‌لیست ${r.symbol}`);
    star.addEventListener('click', (e) => {
      e.stopPropagation(); watch.has(r.symbol) ? watch.delete(r.symbol) : watch.add(r.symbol);
      localStorage.setItem(WATCH_KEY, JSON.stringify([...watch])); renderTable();
    });
    const sym = el('td', null, 'sym'); sym.append(el('strong', r.symbol), el('span', r.name || ''));
    const scoreCell = el('td'); scoreCell.append(el('span', `${STANCE[r.stance]}${r.composite != null ? ' · ' + fa.format(Math.round(r.composite)) : ''}`, `badge ${r.stance}`));
    const sparkCell = el('td'); if (r.spark.length > 1) sparkCell.append(sparkline(r.spark));
    const cell = (text, cls) => el('td', text, `num ${cls || ''}`);
    const starCell = el('td'); starCell.append(star);
    tr.append(starCell, cell(fa.format(r.rank)), sym, cell(rial(r.price)),
      cell(signed(r.change_1d), tone(r.change_1d)), cell(signed(r.change_7d), tone(r.change_7d)), cell(signed(r.change_30d), tone(r.change_30d)),
      cell(r.market_cap ? compact.format(Number(r.market_cap)) : '—'), cell(r.value ? compact.format(Number(r.value)) : '—'),
      cell(r.pe == null ? '—' : fa1.format(r.pe)), scoreCell, sparkCell);
    tr.addEventListener('click', () => go(r.symbol));
    tr.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(r.symbol); });
    return tr;
  }));
}

document.querySelectorAll('#market-table th[data-sort]').forEach((th) => {
  th.tabIndex = 0;
  const sort = () => { const k = th.dataset.sort; sortDir = sortKey === k ? -sortDir : (['rank', 'symbol'].includes(k) ? 1 : -1); sortKey = k; renderTable(); };
  th.addEventListener('click', sort); th.addEventListener('keydown', (e) => { if (e.key === 'Enter') sort(); });
});
document.querySelectorAll('.tabs button').forEach((b) => b.addEventListener('click', () => {
  filter = b.dataset.filter;
  document.querySelectorAll('.tabs button').forEach((x) => x.setAttribute('aria-selected', String(x === b)));
  renderTable();
}));
$('sector').addEventListener('change', () => renderTable());
window.addEventListener('hashchange', route);
const legacy = new URLSearchParams(location.search).get('q');
if (legacy) { history.replaceState(null, '', location.pathname + `#/s/${encodeURIComponent(legacy)}`); }
route();
