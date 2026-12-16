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

// ---- Data access: live API (python -m v4invest.web) or static JSON (GitHub Pages) -------
const STATIC = document.querySelector('meta[name="v4i-mode"]')?.content === 'static';
const AR = { 'ي': 'ی', 'ى': 'ی', 'ك': 'ک' };
const KEYS = { q: 'ض', w: 'ص', e: 'ث', r: 'ق', t: 'ف', y: 'غ', u: 'ع', i: 'ه', o: 'خ', p: 'ح', '[': 'ج', ']': 'چ', a: 'ش', s: 'س', d: 'ی', f: 'ب', g: 'ل', h: 'ا', j: 'ت', k: 'ن', l: 'م', ';': 'ک', "'": 'گ', z: 'ظ', x: 'ط', c: 'ز', v: 'ر', b: 'ذ', n: 'د', m: 'پ', ',': 'و', '\\': 'پ', H: 'آ' };
function norm(text) {
  return text.normalize('NFKC').replace(/[يىك]/g, (c) => AR[c]).replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x6f0))
    .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x660)).toLowerCase().replace(/[\u064b-\u065f\u0670]/g, '')
    .replace(/[\u200c\u200d]/g, ' ').replace(/\s+/g, ' ').trim();
}
function oneEdit(a, b) {
  if (a === b) return true; if (Math.abs(a.length - b.length) > 1) return false;
  if (a.length === b.length) {
    const d = [...a].map((c, i) => (c !== b[i] ? i : -1)).filter((i) => i >= 0);
    return d.length === 1 || (d.length === 2 && d[1] === d[0] + 1 && a[d[0]] === b[d[1]] && a[d[1]] === b[d[0]]);
  }
  const [s, l] = a.length < b.length ? [a, b] : [b, a];
  return [...l].some((_, i) => l.slice(0, i) + l.slice(i + 1) === s);
}
function rankStatic(index, term) {
  const c = term.replace(/ /g, '');
  const hits = [];
  for (const r of index) {
    const sym = r.k_symbol.replace(/ /g, ''), names = r.k_names;
    let score = 0;
    if (c === sym) score = 100; else if (r.k_isin && c === r.k_isin) score = 98;
    else if (names.some((n) => n.replace(/ /g, '') === c)) score = 95;
    else if (sym.startsWith(c)) score = 90 - Math.min(sym.length - c.length, 9);
    else if (names.some((n) => n.startsWith(term) || n.split(' ').some((w) => w.startsWith(term)))) score = 80;
    else if (sym.includes(c) || names.some((n) => n.replace(/ /g, '').includes(c))) score = 70;
    else if (c.length >= 3 && oneEdit(c, sym)) score = 65;
    if (score) hits.push({ score, r });
  }
  return hits;
}
let staticIndex = null;
async function staticSearch(query) {
  staticIndex = staticIndex || (await (await fetch('data/search.json')).json());
  const term = norm(query);
  let hits = rankStatic(staticIndex, term);
  if (/^[\x00-\x7f]+$/.test(query) && !hits.some((h) => h.score >= 90)) {
    const fixed = norm([...query.trim()].map((ch) => KEYS[ch] ?? ch).join(''));
    if (fixed !== term) hits = hits.concat(rankStatic(staticIndex, fixed).map((h) => ({ score: h.score - 5, r: h.r })));
  }
  const seen = new Set();
  return hits.sort((a, b) => b.score - a.score || a.r.symbol.localeCompare(b.r.symbol, 'fa'))
    .filter((h) => !seen.has(h.r.file) && seen.add(h.r.file)).slice(0, 8)
    .map((h) => ({ symbol: h.r.symbol, name: h.r.name, sector: h.r.sector, file: h.r.file }));
}
async function api(path) {
  if (!STATIC) { const r = await fetch(path); return { ok: r.ok, data: await r.json() }; }
  const url = new URL(path, location.origin), q = url.searchParams.get('q') || '', profile = url.searchParams.get('profile') || 'balanced';
  if (!['balanced', 'value', 'momentum'].includes(profile)) return { ok: false, data: { error: 'unknown profile' } };
  const get = async (file) => { const r = await fetch(file); return { ok: r.ok, data: r.ok ? await r.json() : { error: 'not found' } }; };
  if (url.pathname === '/api/meta') return get('data/meta.json');
  if (url.pathname === '/api/market') return get(`data/market-${profile}.json`);
  if (url.pathname === '/api/markets') return get('data/markets.json');
  if (!q.trim()) return { ok: false, data: { error: 'q is required' } };
  const results = await staticSearch(q);
  if (url.pathname === '/api/search') return { ok: true, data: results };
  if (!results.length) return { ok: true, data: { found: false } };
  return get(`data/dossier/${results[0].file}-${profile}.json`);
}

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

// ---- Markets: indices, world commodities, IME, options and the Codal feed ----------------
const faDigits = (s) => String(s ?? '').replace(/\d/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[d]);
const numOr = (v, f = fa) => (v == null || v === '' || isNaN(Number(v)) ? '—' : f.format(Number(v)));
const pctOr = (v) => (v == null || isNaN(Number(v)) ? '—' : (Number(v) > 0 ? '+' : '') + fa1.format(Number(v)) + '٪');
function rowsInto(id, rows, cells, empty = 'هنوز داده‌ای جمع نشده است.') {
  const body = $(id).tBodies[0];
  if (!rows.length) { const tr = el('tr'), td = el('td', empty); td.colSpan = 9; tr.append(td); body.replaceChildren(tr); return; }
  body.replaceChildren(...rows.map((r) => { const tr = el('tr'); tr.append(...cells(r)); return tr; }));
}
const td = (text, cls) => el('td', text, cls);
const tdNum = (text, cls) => el('td', text, `num ${cls || ''}`);
function codalItem(a) {
  const li = el('li');
  const title = el('span');
  if (typeof a.link === 'string' && a.link.startsWith('https://codal.ir/')) {
    const link = el('a', a.title); link.href = a.link; link.target = '_blank'; link.rel = 'noopener noreferrer'; title.append(link);
  } else title.textContent = a.title || '';
  li.append(el('strong', a.l18 || ''), title, el('span', `${faDigits(a.date_send)} ${faDigits((a.time_send || '').slice(0, 5))}`, 'muted'));
  return li;
}
let markets = null;
async function loadMarkets() {
  $('status').textContent = 'در حال بارگذاری بازارها…';
  try {
    const r = await api('/api/markets'); if (!r.ok) throw new Error();
    markets = r.data; $('status').textContent = ''; renderMarkets(); $('markets').hidden = false;
  } catch { $('status').textContent = 'داده‌ی بازارها هنوز جمع نشده است.'; }
}
function renderMarkets() {
  const ix = markets.indices || {}, tse = ix.tse || {}, ifb = ix.ifb || {};
  $('m-indices').replaceChildren(
    stat('شاخص کل بورس', numOr(tse.index, fa1), tone(Number(tse.index_change))),
    stat('تغییر شاخص کل', tse.index_change == null ? '—' : (Number(tse.index_change) > 0 ? '+' : '') + fa1.format(Number(tse.index_change)), tone(Number(tse.index_change))),
    stat('شاخص هم‌وزن', numOr(tse.index_equalWeight, fa1), tone(Number(tse.index_equalWeight_change))),
    stat('شاخص فرابورس', numOr(ifb.index, fa1), tone(Number(ifb.index_change))),
    stat('ارزش معاملات بورس + فرابورس (ریال)', compact.format((Number(tse.tval) || 0) + (Number(ifb.tval) || 0))));
  const hist = (ix.tse_history || []).filter((p) => p.v != null).map((p) => ({ d: p.d, c: p.v }));
  const box = $('m-tse-chart'); box.replaceChildren();
  if (hist.length > 1) chartInto(box, hist); else box.textContent = 'با جمع شدن روزها نمودار کامل می‌شود.';
  rowsInto('m-selected', ix.selected || [], (r) => [td(r.name), tdNum(numOr(r.index, fa1)), tdNum(pctOr(r.index_change_percent), tone(Number(r.index_change_percent)))]);
  const com = (markets.commodity && markets.commodity.groups) || [];
  rowsInto('m-commodity', com.flatMap((g) => g.items), (r) => [td(r.name), tdNum(numOr(r.price, fa1)), tdNum(pctOr(r.change_percent), tone(Number(r.change_percent)))]);
  const cert = markets.ime_certificate || { rows: [] };
  $('m-cert-day').textContent = cert.rows.length ? `آخرین به‌روزرسانی: ${faDigits(cert.rows[0].date_update)}` : '';
  rowsInto('m-cert', cert.rows, (r) => [td(r.commodity), td(r.contract_description, 'small'), tdNum(numOr(r.pl)), tdNum(pctOr(r.plp), tone(Number(r.plp))), tdNum(numOr(r.tval))]);
  rowsInto('m-fund', (markets.ime_fund || { rows: [] }).rows, (r) => {
    const sym = el('td', null, 'sym'); sym.append(el('strong', r.l18), el('span', r.l30 || ''));
    return [sym, tdNum(numOr(r.pc)), tdNum(pctOr(r.pcp), tone(Number(r.pcp))), tdNum(r.tval ? compact.format(Number(r.tval)) : '—'), tdNum(r.mv ? compact.format(Number(r.mv)) : '—')];
  });
  rowsInto('m-futures', (markets.ime_futures || { rows: [] }).rows, (r) => [td(r.contract_description, 'small'), tdNum(numOr(r.pl)), tdNum(pctOr(r.plp), tone(Number(r.plp))), tdNum(numOr(r.interest_open)), tdNum(numOr(r.tvol))]);
  const phys = markets.ime_physical || { rows: [] };
  $('m-phys-day').textContent = phys.rows.length ? `روز معامله: ${faDigits(phys.rows[0].date_trade)}، ${fa.format(phys.count)} عرضه` : '';
  rowsInto('m-phys', phys.rows, (r) => [td(r.l30), td(r.producer, 'small'), td(r.type_contract, 'small'), tdNum(numOr(r.pc)),
    tdNum(numOr(r.volume_offer)), tdNum(numOr(r.demand)), tdNum(numOr(r.volume_contract)), tdNum(r.tval ? compact.format(Number(r.tval)) : '—')]);
  const opt = markets.option || { rows: [] };
  $('m-opt-day').textContent = opt.contracts ? `${fa.format(opt.contracts)} قرارداد در بورس و فرابورس` : '';
  rowsInto('m-opt', opt.rows, (r) => {
    const base = el('td', null, 'sym'); const a = el('a', r.base); a.href = `#/s/${encodeURIComponent(r.base)}`; base.append(a);
    return [base, tdNum(`${fa.format(r.calls)} / ${fa.format(r.puts)}`), tdNum(compact.format(r.open_interest)), tdNum(compact.format(r.value))];
  });
  renderCodal();
}
function renderCodal() {
  const q = norm($('m-codal-q').value || '');
  const rows = ((markets && markets.codal && markets.codal.rows) || []).filter((a) => !q || norm(`${a.l18 || ''} ${a.title || ''} ${a.l30 || ''}`).includes(q));
  $('m-codal').replaceChildren(...(rows.length ? rows.slice(0, 150).map(codalItem) : [el('li', 'اطلاعیه‌ای پیدا نشد.')]));
}
$('m-codal-q').addEventListener('input', renderCodal);

const SOURCE_NAME = { brsapi: 'BrsApi.ir (برگرفته از TSETMC)' };
api('/api/meta').then((r) => {
  const m = r.data; $('demo').hidden = !m.demo; $('nav-markets').hidden = !m.markets;
  const c = m.coverage;
  if (!m.demo && c && c.last_trade_date) {
    const day = (t) => new Date(t).toLocaleDateString('fa-IR');
    // Sentences, not a dot-separated list: in Persian fonts "·" looks like a zero, and a date next
    // to a number reads as one left-to-right run.
    $('live').textContent = `داده‌ی واقعی بازار از ${SOURCE_NAME[m.price_source] || m.price_source}. آخرین روز معاملاتی ${day(c.last_trade_date)} است.`
      + (c.snapshot_days != null
        ? ` تا امروز ${fa.format(c.snapshot_days)} روز معاملاتی برای همه‌ی نمادها جمع شده و تاریخچه‌ی کامل (تعدیل‌شده) برای ${fa.format(c.instruments_with_history)} نماد دریافت شده است؛ روزانه حدود ۱۸ نماد دیگر اضافه می‌شود`
        : ` ${fa.format(c.trading_days)} روز معاملاتی از ${day(c.first_trade_date)} جمع شده است`)
      + '. این سامانه ابزار تحقیق است، نه توصیه‌ی خرید یا فروش.';
    $('live').hidden = false;
  }
}).catch(() => {});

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
      const r = await api(`/api/search?q=${encodeURIComponent(q)}`);
      if (mine === seq) renderSuggestions(r.ok ? r.data : []);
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
    const r = await api(`/api/dossier?q=${encodeURIComponent(query)}&profile=${$('profile').value}`);
    const data = r.data;
    if (!r.ok || !data.found) { $('dossier').hidden = true; $('status').textContent = data.error || 'نمادی با این نام پیدا نشد.'; return; }
    render(data); $('status').textContent = '';
  } catch { $('status').textContent = 'ارتباط با سرور برقرار نشد.'; }
}

function render(d) {
  const id = d.identity, s = d.score;
  $('d-symbol').textContent = id.symbol;
  $('d-name').textContent = id.name;
  $('d-meta').textContent = [id.sector, KIND[id.instrument_type] || id.instrument_type, `منبع: ${[...new Set(id.records.map((r) => (r.source_id.startsWith('brsapi') ? 'BrsApi' : r.source_id)))].join('، ')}`].filter(Boolean).join(' · ');
  const stance = s ? s.stance : 'insufficient_data';
  $('d-stance').textContent = STANCE[stance] + (s && s.preliminary ? ' (اولیه)' : ''); $('d-stance').className = `stance ${stance}`;
  $('d-composite').textContent = s && s.composite != null ? fa1.format(s.composite) + ' از ۱۰۰' : '—';
  $('d-confidence').textContent = s ? fa.format(s.confidence) + '٪' : '—';
  $('d-price').textContent = d.prices ? rial(d.prices.last.close) + ' ریال' : '—';
  const f = d.prices && d.prices.freshness;
  $('d-fresh').textContent = d.prices ? `آخرین روز معاملاتی: ${new Date(d.prices.last.trade_date).toLocaleDateString('fa-IR')}${f ? `، وضعیت: ${{ fresh: 'به‌روز', stale: 'قدیمی', unknown: 'نامعلوم', conflict: 'متناقض' }[f.state]}` : ''}` : '';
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
  fill('reasons', s ? s.reasons.map(reason) : []);

  const ft = $('fundamentals').tBodies[0]; ft.replaceChildren();
  Object.entries(FACT).forEach(([k, label]) => {
    const fact = d.fundamentals[k]; const tr = el('tr');
    const value = fact ? (k === 'eps' || k === 'dps' || k === 'shares_outstanding' ? fa.format(Number(fact.value)) : fa.format(Math.round(Number(fact.value) / 1e9)) + ' میلیارد ریال') : '—';
    tr.append(el('td', label), el('td', value, 'num')); ft.append(tr);
  });
  const q = d.quote;
  if (q) {
    const num = (v, f = fa) => (v == null ? '—' : f.format(Number(v)));
    [['ارزش بازار (گزارش بورس)', q.market_value == null ? '—' : fa.format(Math.round(Number(q.market_value) / 1e9)) + ' میلیارد ریال'],
      ['تعداد سهام (گزارش بورس)', num(q.shares)], ['EPS گزارش‌شده در بورس', num(q.reported_eps)],
      ['P/E گزارش‌شده در بورس', num(q.reported_pe, fa1)], ['P/E گروه', num(q.group_pe, fa1)], ['P/S', num(q.price_to_sales, fa1)],
      ['کف و سقف ۵۲ هفته', q.low_1y == null ? '—' : `${num(q.low_1y)} تا ${num(q.high_1y)} ریال`],
      ['میانگین حجم ماه', num(q.avg_volume_1m)], ['شناوری آزاد', q.free_float_pct == null ? '—' : num(q.free_float_pct, fa1) + '٪']]
      .forEach(([label, value]) => { const tr = el('tr'); tr.append(el('td', label), el('td', value, 'num')); ft.append(tr); });
  }

  const ht = $('holders').tBodies[0]; ht.replaceChildren();
  const holders = d.holders ? d.holders.holders : [];
  if (holders.length) {
    holders.slice(0, 10).forEach((h) => {
      const tr = el('tr'); tr.append(el('td', h.name), el('td', h.percent == null ? '—' : fa1.format(Number(h.percent)) + '٪', 'num'));
      ht.append(tr);
    });
  } else { const tr = el('tr'); tr.append(el('td', 'هنوز دریافت نشده است')); ht.append(tr); }

  const boards = d.boards || [];
  $('boards-card').hidden = !boards.length;
  $('boards').tBodies[0].replaceChildren(...boards.map((b) => {
    const tr = el('tr');
    tr.append(el('td', b.symbol), el('td', b.price == null ? '—' : fa.format(Number(b.price)), 'num'),
      el('td', b.value == null ? '—' : fa.format(Math.round(Number(b.value) / 1e9)) + ' میلیارد ریال', 'num'));
    return tr;
  }));

  const codalRows = d.codal || [];
  $('d-codal-card').hidden = !codalRows.length; $('d-codal').replaceChildren(...codalRows.map(codalItem));
  const options = d.options || [];
  $('d-options-card').hidden = !options.length;
  rowsInto('d-options', options, (o) => [td(o.l18), td(o.type === 'call' ? 'خرید' : 'فروش'), tdNum(numOr(o.price_strike)),
    td(`${faDigits(o.date_end)} (${fa.format(Number(o.day_remain) || 0)} روز)`, 'small'), tdNum(numOr(o.pc)), tdNum(numOr(o.interest_open)),
    tdNum(o.tval ? compact.format(Number(o.tval)) : '—')]);
  const physical = d.ime_physical || [];
  $('d-physical-card').hidden = !physical.length;
  rowsInto('d-physical', physical, (p) => [td(p.l30), td(p.type_contract, 'small'), tdNum(numOr(p.pc)),
    tdNum(`${numOr(p.volume_contract)} ${p.unit || ''}`), tdNum(p.tval ? compact.format(Number(p.tval)) : '—')]);

  const fl = $('flows'); fl.replaceChildren();
  if (d.flows) {
    fl.append(...(d.flows.individual_net_inflow != null
      ? [el('dt', 'ورود پول حقیقی'), el('dd', fa.format(Math.round(Number(d.flows.individual_net_inflow) / 1e9)) + ' میلیارد ریال')]
      : [el('dt', 'خالص خرید حقیقی (حجم)'), el('dd', fa.format(Number(d.flows.individual_net_volume)) + ' سهم')]),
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

function reason(r) {
  if (REASON[r]) return REASON[r];
  if (r.startsWith('earnings yield from exchange-reported EPS')) return 'بازده سود از EPS گزارش‌شده در بورس حساب شده، نه از صورت‌های مالی حسابرسی‌شده';
  let x = r.match(/^liquidity from (\d+) trading day\(s\)$/);
  if (x) return `نقدشوندگی از ${fa.format(Number(x[1]))} روز معاملاتی حساب شده`;
  x = r.match(/^flows from (\d+) trading day\(s\)$/);
  if (x) return `جریان پول از ${fa.format(Number(x[1]))} روز معاملاتی حساب شده`;
  if (r.startsWith('preliminary:')) return 'امتیاز اولیه: تاریخچه‌ی قیمت هنوز کامل نیست و اطمینان پایین است. با پر شدن تاریخچه دقیق‌تر می‌شود.';
  const m = r.match(/^source-adjusted prices(?:; last (\d+) day\(s\) unadjusted)?$/);
  if (m) return 'قیمت‌ها تعدیل‌شده (افزایش سرمایه و سود نقدی) از منبع' + (m[1] ? `؛ ${fa.format(Number(m[1]))} روز آخر هنوز تعدیل نشده` : '');
  return r;
}

function chart(points) { chartInto($('chart'), points); }
function chartInto(box, points) {
  box.replaceChildren();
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
let market = null, sortKey = 'rank', sortDir = 1, filter = 'all', shown = 50;
const PAGE = 50;
const KIND = { stock: 'سهم', fund: 'صندوق', bond: 'اوراق', certificate: 'گواهی', rights: 'حق تقدم' };
const compact = new Intl.NumberFormat('fa-IR', { notation: 'compact', maximumFractionDigits: 1 });
const signed = (v) => (v == null ? '—' : (v > 0 ? '+' : '') + pct.format(v));
const tone = (v) => (v == null || v === 0 ? '' : v > 0 ? 'up' : 'down');

function go(symbol) { location.hash = `#/s/${encodeURIComponent(symbol)}`; }

function route() {
  const m = location.hash.match(/^#\/s\/(.+)$/);
  $('markets').hidden = true;
  if (location.hash === '#/markets') {
    $('market').hidden = true; $('dossier').hidden = true; $('nav-sep').hidden = false; $('nav-current').textContent = 'بازارها و کدال';
    loadMarkets();
  } else if (m) {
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
    const r = await api(`/api/market?profile=${$('profile').value}`);
    market = r.data;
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
    stat('ارزش بازار سهام (ریال)', s.market_cap ? compact.format(Number(s.market_cap)) : '—'),
    stat('ارزش معاملات سهام (ریال)', (s.stock_value || s.value) ? compact.format(Number(s.stock_value || s.value)) : '—'),
    stat('سهام مثبت / منفی', `${fa.format(s.advancers)} / ${fa.format(s.decliners)}`),
    stat('کاندید خرید / فروش', `${fa.format(s.buy_candidates)} / ${fa.format(s.sell_candidates)}`),
    stat('آخرین روز معاملاتی', s.last_trade_date ? new Date(s.last_trade_date).toLocaleDateString('fa-IR') : '—'));
  moverList('gainers', market.gainers, 'change'); moverList('losers', market.losers, 'change'); moverList('traded', market.most_traded, 'value');
  const total = market.sectors.reduce((t, sec) => t + Number(sec.market_cap), 0);
  $('heatmap').replaceChildren(...market.sectors.map((sec) => {
    const b = el('button', null, 'tile'); b.type = 'button'; b.style.background = heatColor(sec.change_1d);
    const share = total ? Number(sec.market_cap) / total : 0; b.style.flexBasis = `max(110px, ${(share * 240).toFixed(1)}%)`; b.style.minHeight = `${64 + Math.round(share * 160)}px`;
    b.append(el('strong', sec.sector), el('span', signed(sec.change_1d)), el('small', `${fa.format(sec.count)} نماد`));
    b.setAttribute('aria-label', `${sec.sector}، تغییر ${signed(sec.change_1d)}، ${fa.format(sec.count)} نماد`);
    b.addEventListener('click', () => { $('sector').value = sec.sector; $('kind').value = ''; shown = PAGE; renderTable(); $('market-table').scrollIntoView({ behavior: 'smooth' }); });
    return b;
  }));
  const select = $('sector'), current = select.value;
  select.replaceChildren(el('option', 'همه‌ی صنایع'), ...market.sectors.map((sec) => { const o = el('option', sec.sector); o.value = sec.sector; return o; }));
  select.firstChild.value = ''; select.value = current;
  renderTable();
}

function renderTable() {
  const sector = $('sector').value, kind = $('kind').value;
  let rows = market.rows.filter((r) => (!sector || r.sector === sector) && (!kind || r.instrument_type === kind)
    && (filter === 'all' || (filter === 'watch' ? watch.has(r.symbol) : r.stance === filter)));
  rows = rows.slice().sort((a, b) => {
    const x = a[sortKey], y = b[sortKey];
    if (x == null) return 1; if (y == null) return -1;
    return (typeof x === 'string' && isNaN(Number(x)) ? x.localeCompare(y, 'fa') : Number(x) - Number(y)) * sortDir;
  });
  document.querySelectorAll('#market-table th[data-sort]').forEach((th) => {
    th.setAttribute('aria-sort', th.dataset.sort === sortKey ? (sortDir > 0 ? 'ascending' : 'descending') : 'none');
  });
  const body = $('market-table').tBodies[0], more = $('more-rows'), total = rows.length;
  rows = rows.slice(0, shown);
  more.hidden = total <= shown;
  more.textContent = `نمایش ${fa.format(Math.min(PAGE, total - shown))} ردیف دیگر (از ${fa.format(total)})`;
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
    const scoreCell = el('td'); scoreCell.append(el('span', `${STANCE[r.stance]}${r.preliminary ? ' (اولیه)' : ''}${r.composite != null ? '، ' + fa.format(Math.round(r.composite)) : ''}`, `badge ${r.stance}`));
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
  filter = b.dataset.filter; shown = PAGE;
  document.querySelectorAll('.tabs button').forEach((x) => x.setAttribute('aria-selected', String(x === b)));
  renderTable();
}));
$('sector').addEventListener('change', () => { shown = PAGE; renderTable(); });
$('kind').addEventListener('change', () => { shown = PAGE; renderTable(); });
$('more-rows').addEventListener('click', () => { shown += PAGE; renderTable(); });
window.addEventListener('hashchange', route);
const legacy = new URLSearchParams(location.search).get('q');
if (legacy) { history.replaceState(null, '', location.pathname + `#/s/${encodeURIComponent(legacy)}`); }
route();
