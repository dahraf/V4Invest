'use strict';
// Gold, funds, bonds, options, futures and the calendar. Loaded before app.js; it uses that file's
// helpers, which exist by the time a page is drawn.

const getMore = (name) => json(`data/${name}.json`);
const none = () => h('p', { class: 'lead' }, 'برای این بخش هنوز داده‌ای جمع نشده است.');
const grid = (heads, rows, cls = '') => (rows.length ? h('div', { class: 'table-box' }, h('table', { class: `mini ${cls}` },
  h('thead', null, h('tr', null, heads.map((t, i) => h('th', { class: i ? 'num' : '' }, t)))),
  h('tbody', null, rows.map((r) => h('tr', null, r.map((c, i) => h('td', { class: i ? 'num' : '' }, c))))))) : none());
const pair = (a, b, href) => h(href ? 'a' : 'span', { class: 'who', href }, h('b', null, clean(a)), b ? h('span', null, clean(b)) : null);
const usd = (x) => (num(x) == null ? null : N2.format(x));
const yearly = (x) => (num(x) == null ? null : `${N1.format(x * 100)}%`);
const jalali = (iso) => day(iso, 'full');
const chipRow = (label, options, value, change) => h('div', { class: 'chips scroll', role: 'group', 'aria-label': label },
  Object.entries(options).map(([k, t]) => h('button', { type: 'button', 'aria-pressed': String(k === value), on: { click: () => change(k) } }, t)));

// A bubble is neither good nor bad news, so it has its own two colours: dear and cheap.
const dear = (x) => (num(x) == null ? '' : Math.abs(x) < 0.0005 ? 'fair' : x > 0 ? 'dear' : 'cheap');
const bubbleText = (x) => (num(x) == null ? '–' : Math.abs(x) < 0.0005 ? 'برابر' : `${N1.format(Math.abs(x) * 100)}% ${x > 0 ? 'گران‌تر' : 'ارزان‌تر'}`);
const bubbleBar = (x, full = 0.05) => h('span', { class: `bubble ${dear(x)}` }, h('i', { 'aria-hidden': 'true' }, num(x) == null ? null : h('b', { style: { width: `${Math.min(1, Math.abs(x) / full) * 50}%` } })), q(bubbleText(x)));

// Lines over one time axis: series = [{ name, cls, points: [{ d, v }] }].
function lineChart(series, { format, height = 260, label = 'نمودار' }) {
  const box = h('div', { class: 'chart short', style: { height: `${height}px` } }), info = h('p', { class: 'chart-info', role: 'status' });
  const live = series.map((s) => ({ ...s, points: s.points.filter((p) => num(p.v) != null) })).filter((s) => s.points.length);
  const all = live.flatMap((s) => s.points), stamp = (d) => Date.parse(d);
  if (all.length < 2) return h('p', { class: 'lead' }, 'نمودار پس از دو روز معاملاتی کامل می‌شود.');
  const days = [...new Set(all.map((p) => p.d))].sort(), from = stamp(days[0]), to = stamp(days.at(-1));
  const say = (d) => fill(info, h('span', null, d ? jalali(d) : `از ${jalali(days[0])}`), live.map((s) => { const p = d ? s.points.filter((x) => x.d <= d).at(-1) : s.points.at(-1);
    return p ? h('span', { class: `legend ${s.cls}` }, h('i', { 'aria-hidden': 'true' }), s.name, ' ', n(format(p.v), 'strong')) : null; }));
  observe(box, (width) => {
    const plot = width - 80, floor = height - 26, lo = Math.min(...all.map((p) => p.v)), hi = Math.max(...all.map((p) => p.v)), pad = (hi - lo) * 0.08 || hi * 0.02;
    const x = (d) => 6 + ((stamp(d) - from) / (to - from || 1)) * (plot - 12), y = (value) => 8 + (1 - (value - lo + pad) / (hi - lo + 2 * pad)) * (floor - 8);
    const marks = [0, 1, 2, 3].flatMap((i) => { const value = lo + ((hi - lo) * i) / 3; return [v('line', { class: 'rule', x1: 0, x2: plot, y1: y(value), y2: y(value) }), v('text', { x: plot + 8, y: y(value) + 4 }, format(value))]; });
    const count = Math.min(days.length, plot > 420 ? 4 : 3), far = to - from > 1.6e10; let used = -99;
    for (let i = 0; i < count; i++) { const d = days[Math.round((i * (days.length - 1)) / (count - 1 || 1))]; if (i && i < count - 1 && (x(d) - used < 90 || x(days.at(-1)) - x(d) < 90)) continue; used = x(d); marks.push(v('text', { x: x(d), y: height - 6, 'text-anchor': i === 0 ? 'end' : i === count - 1 ? 'start' : 'middle', direction: 'rtl' }, day(d, far ? 'month' : 'long'))); }
    for (const s of live) { marks.push(v('polyline', { class: `path ${s.cls}`, points: s.points.map((p) => `${x(p.d).toFixed(1)},${y(p.v).toFixed(1)}`).join(' ') })); if (s.points.length < 12) marks.push(s.points.map((p) => v('circle', { class: `dot ${s.cls}`, cx: x(p.d), cy: y(p.v), r: 3.5 }))); }
    const cross = v('line', { class: 'cross-line', y1: 0, y2: floor, visibility: 'hidden' });
    const svg = v('svg', { width, height, viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': label }, marks, cross);
    const at = (e) => { const t = from + ((e.clientX - svg.getBoundingClientRect().left - 6) / (plot - 12)) * (to - from), d = days.reduce((a, b) => (Math.abs(stamp(b) - t) < Math.abs(stamp(a) - t) ? b : a)); cross.setAttribute('x1', x(d)); cross.setAttribute('x2', x(d)); cross.setAttribute('visibility', 'visible'); say(d); };
    svg.addEventListener('pointermove', at); svg.addEventListener('pointerdown', at); svg.addEventListener('pointerleave', () => { cross.setAttribute('visibility', 'hidden'); say(null); });
    fill(box, svg);
  });
  say(null);
  return h('div', null, info, box);
}

// ---- Gold ------------------------------------------------------------------------------------------------
async function goldTab(item) {
  const g = await getMore('gold'), all = [...g.exchange.map((x) => ({ ...x, exchange: true })), ...g.street];
  if (!all.length) return none();
  const out = h('div'); let chosen = all.find((x) => x.code === item) || all[0], span = 92;
  const show = (x, value) => (x.dollars ? usd(value) : price(value)), money = (x) => (x.dollars ? 'دلار' : unitName());
  const body = (x) => {
    const past = (rows) => { const last = Date.parse(rows.at(-1).d); return rows.filter((p) => (last - Date.parse(p.d)) / 864e5 <= span); };
    const lines = x.exchange ? [{ name: 'قیمت بورس', cls: 'main', points: x.history }, { name: 'ارزش جهانی', cls: 'other', points: x.history.map((p) => ({ d: p.d, v: p.f })) }]
      : [{ name: x.title, cls: 'main', points: past(x.history) }];
    return h('div', { class: 'panel' },
      h('div', { class: 'gold-head' }, h('div', null, h('h2', null, x.title, h('small', null, x.exchange ? `بورس کالا، ${x.unit}` : x.unit)), h('p', { class: 'd-now' }, n(show(x, x.price)), h('small', null, money(x))), h('p', null, move(x.change, 'pill'), h('span', { class: 'dim small' }, ` ${day(x.day, 'full')}`))),
        x.exchange && x.fair ? h('div', { class: `verdict-line ${dear(x.bubble)}` }, h('b', null, q(bubbleText(x.bubble)), ' از ارزش جهانی'), h('p', null, `با انس `, n(usd(x.ounce)), ' دلار و دلار آزاد ', n(price(x.usd)), ' ', unitName(), '، ارزشش ', n(price(x.fair)), ' است.'), h('p', null, 'در این قیمت، دلار ', n(price(x.implied_usd)), ' ', unitName(), ' حساب شده.')) : null),
      x.exchange ? null : segment('بازه', { 31: '1 ماه', 92: '3 ماه', 400: '1 سال' }, String(span), (k) => { span = Number(k); draw(); }),
      lineChart(lines, { format: (value) => show(x, value), label: `نمودار ${x.title}` }),
      x.street ? h('p', { class: 'lead' }, 'همین سکه در بازار آزاد ', n(price(x.street)), ' ', unitName(), ' است، ', q(bubbleText(x.price / x.street - 1)), ' در بورس.') : null,
      x.exchange ? h('details', null, h('summary', null, 'ارزش جهانی چطور حساب می‌شود؟'), h('ul', { class: 'notes' }, h('li', null, 'قیمت انس تقسیم بر 31.1035 گرم، ضرب در وزن خالص فلز و دلار بازار آزاد همان روز. هزینه‌ی ضرب، نگهداری و کارمزد در آن نیست.'), h('li', null, 'ارزان‌تر بودن یعنی بورس دلار را پایین‌تر از بازار آزاد حساب کرده است. به‌تنهایی نشانه‌ی خرید نیست.'))) : null);
  };
  const draw = () => {
    observers.forEach((o) => o.disconnect()); observers = [];
    const tile = (x) => h('button', { type: 'button', class: 'gold-tile', 'aria-pressed': String(x === chosen), on: { click: () => { chosen = x; history.replaceState(null, '', `#/markets/gold/${x.code}`); draw(); } } },
      h('span', { class: 'who' }, h('b', null, x.title), h('span', null, x.exchange ? 'بورس کالا' : x.dollars ? 'جهانی' : 'بازار آزاد')), h('span', { class: 'end' }, n(show(x, x.price), 'strong'), move(x.change)));
    fill(out, h('div', { class: 'gold' }, h('div', { class: 'gold-list' }, all.map(tile)), body(chosen)));
    out.querySelector('.gold-tile[aria-pressed="true"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  };
  draw();
  const funds = await fundRows(), best = funds.filter((r) => r.fund_type === 'commodity' && r.nav).sort((a, b) => b.cap - a.cap).slice(0, 8);
  return [out, best.length ? section('صندوق‌های طلا و کالا', h('a', { href: '#/markets/funds' }, 'همه‌ی صندوق‌ها'), h('p', { class: 'lead' }, 'حباب یعنی قیمت معامله چقدر از ارزش دارایی‌های صندوق (NAV ابطال) فاصله دارد.'), h('div', { class: 'panel' }, fundTable(best))) : null,
    h('p', { class: 'dim small source-note' }, 'قیمت بازار آزاد و انس از ', h('a', { href: 'https://priceto.day', target: '_blank', rel: 'noopener noreferrer' }, 'priceto.day'), ' که داده‌ی tgju.org را منتشر می‌کند.')];
}

// ---- Funds -------------------------------------------------------------------------------------------------
async function fundRows() {
  const [market, g] = await Promise.all([getMarket(), getMore('gold')]);
  return market.rows.filter((r) => r.instrument_type === 'fund').map((r) => ({ ...r, nav: g.nav[norm(r.symbol)] || null }));
}
const fundTable = (rows) => grid(['صندوق', 'حباب', 'قیمت', 'روز', 'NAV ابطال', 'اندازه'], rows.map((r) => [pair(r.symbol, r.name, link(r.symbol)), r.nav ? bubbleBar(r.nav.bubble) : h('span', { class: 'dim small' }, ['fixed_income', 'other'].includes(r.fund_type) ? '–' : 'در نوبت'), n(price(r.price)), move(r.change_1d), r.nav ? n(price(r.nav.nav)) : n(null, 'dim'), q(big(r.cap))]), 'funds');
async function fundsTab(_, params) {
  const rows = await fundRows(), out = h('div'), KIND_F = { commodity: 'طلا و کالا', leveraged: 'اهرمی', equity: 'سهامی', fixed_income: 'درآمد ثابت', other: 'سایر' };
  let type = KIND_F[params.get('kind')] ? params.get('kind') : 'commodity', by = 'cap', shown = 30;
  const SORT = { cap: 'بزرگ‌ترین', cheap: 'ارزان‌ترین به NAV', dear: 'بیشترین حباب', val: 'پرمعامله', up: 'رشد روز' };
  const order = { cap: (a, b) => b.cap - a.cap, val: (a, b) => b.val - a.val, up: (a, b) => (b.change_1d ?? -9) - (a.change_1d ?? -9), cheap: (a, b) => (a.nav?.bubble ?? 9) - (b.nav?.bubble ?? 9), dear: (a, b) => (b.nav?.bubble ?? -9) - (a.nav?.bubble ?? -9) };
  const draw = () => {
    const mine = rows.filter((r) => r.fund_type === type), known = mine.filter((r) => r.nav).length, list = (by === 'cheap' || by === 'dear' ? mine.filter((r) => r.nav) : mine).sort(order[by]);
    fill(out, chipRow('نوع صندوق', KIND_F, type, (k) => { type = k; shown = 30; if (k === 'fixed_income' || k === 'other') by = 'cap'; draw(); }),
      h('div', { class: 'result-line' }, h('p', null, n(int(list.length)), ' صندوق', type === 'fixed_income' ? '. قیمت این صندوق‌ها نزدیک NAV نگه داشته می‌شود.' : ['، NAV ', n(int(known)), ' صندوق رسیده است.']),
        h('label', { class: 'pick' }, h('span', { class: 'sr' }, 'مرتب بر اساس'), h('select', { on: { change: (e) => { by = e.target.value; draw(); } } }, Object.entries(SORT).filter(([k]) => known || !['cheap', 'dear'].includes(k)).map(([k, t]) => h('option', { value: k, selected: k === by }, t))))),
      h('div', { class: 'panel' }, fundTable(list.slice(0, shown))), list.length > shown ? h('button', { type: 'button', class: 'btn wide', on: { click: () => { shown += 40; draw(); } } }, 'صندوق‌های بیشتر') : null,
      type === 'fixed_income' || type === 'other' ? null : h('p', { class: 'lead source-note' }, 'سقف سرویس رایگان، روزی حدود 18 صندوق است. NAV ده صندوق بزرگ هر روز و بقیه به نوبت خوانده می‌شود، و حباب همیشه با قیمت همان لحظه حساب می‌شود.'));
  };
  draw(); return out;
}

// ---- Bonds ----------------------------------------------------------------------------------------------------
function yieldCurve(rows, open) {
  const box = h('div', { class: 'chart short', style: { height: '250px' } }), points = rows.filter((b) => b.ytm != null).sort((a, b) => a.days - b.days);
  if (points.length < 3) return null;
  observe(box, (width) => {
    const height = 250, plot = width - 48, floor = height - 28, lo = Math.floor(Math.min(...points.map((p) => p.ytm)) * 50) / 50, hi = Math.ceil(Math.max(...points.map((p) => p.ytm)) * 50) / 50, end = points.at(-1).days * 1.04;
    const x = (d) => 10 + (d / end) * (plot - 20), y = (value) => 10 + (1 - (value - lo) / (hi - lo || 1)) * (floor - 20), marks = [];
    for (let i = 0; i <= 3; i++) { const value = lo + ((hi - lo) * i) / 3; marks.push(v('line', { class: 'rule', x1: 0, x2: plot, y1: y(value), y2: y(value) }), v('text', { x: plot + 8, y: y(value) + 4 }, `${N1.format(value * 100)}%`)); }
    for (let m = 6; m * 30.4 < end; m += 6) marks.push(v('text', { x: x(m * 30.4), y: height - 6, 'text-anchor': 'middle', direction: 'rtl' }, `${m} ماه`));
    marks.push(v('polyline', { class: 'path other', points: [...new Set(points.filter((p) => p.traded).map((p) => p.days))].map((d) => { const same = points.filter((p) => p.traded && p.days === d); return `${x(d)},${y(same.reduce((a, p) => a + p.ytm, 0) / same.length)}`; }).join(' ') }));
    points.forEach((p) => marks.push(v('circle', { class: `dot ${p.traded ? 'main' : 'idle'}`, cx: x(p.days), cy: y(p.ytm), r: 5 }, v('title', null, `${p.symbol}، ${yearly(p.ytm)}، ${p.days} روز`))));
    fill(box, v('svg', { width, height, viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': `بازده سالانه‌ی ${points.length} نماد اخزا بر حسب زمان تا سررسید` }, marks));
  });
  return box;
}
async function bondsTab(_, params) {
  const b = await getMore('bonds'), out = h('div'), NAMES = { treasury: 'اسناد خزانه (اخزا)', government: 'دولتی', corporate: 'شرکتی', municipal: 'شهرداری', gam: 'گام و اعتبار مولد', housing: 'وام مسکن' };
  let text = clean(params.get('q') || ''), type = NAMES[params.get('kind')] ? params.get('kind') : b.rows.find((r) => clean(r.symbol) === text)?.kind || 'treasury', shown = 30;
  const table = h('div', { class: 'panel' }), head = h('div');
  const rows = () => (type === 'housing' ? b.housing : b.rows.filter((r) => r.kind === type)).filter((r) => !text || norm(`${r.symbol} ${r.name}`).includes(norm(text)));
  const drawTable = () => { const list = rows(), cut = list.slice(0, shown);
    fill(table, type === 'housing' ? grid(['نماد', 'قیمت', 'روز', 'ارزش معاملات'], cut.map((r) => [pair(r.symbol, r.name), n(price(r.price)), move(r.change), q(big(r.value))]))
      : type === 'treasury' ? grid(['نماد', 'بازده سالانه', 'قیمت', 'تا سررسید', 'سررسید', 'ارزش معاملات'], cut.map((r) => [pair(r.symbol, r.traded ? '' : 'معامله نشد'), n(yearly(r.ytm), 'strong'), n(price(r.price)), q(`${int(r.days)} روز`), q(jalali(r.due)), q(big(r.value))]))
        : grid(['نماد', 'قیمت', 'سود اسمی', 'سررسید', 'ارزش معاملات'], cut.map((r) => [pair(r.symbol, r.name), n(price(r.price)), n(yearly(r.rate)), r.due ? q(jalali(r.due)) : n(null, 'dim'), q(big(r.value))])),
      list.length > shown ? h('button', { type: 'button', class: 'btn wide', on: { click: () => { shown += 40; drawTable(); } } }, 'اوراق بیشتر') : null); };
  const draw = () => {
    observers.forEach((o) => o.disconnect()); observers = [];
    const curve = type === 'treasury' ? yieldCurve(b.rows.filter((r) => r.kind === 'treasury')) : null;
    fill(head, chipRow('نوع اوراق', NAMES, type, (k) => { type = k; text = ''; shown = 30; draw(); }),
      curve ? h('div', { class: 'panel' }, h('div', { class: 'block-head' }, h('h2', null, 'بازده تا سررسید'), b.risk_free ? h('p', { class: 'lead' }, 'میانه: ', n(yearly(b.risk_free), 'strong'), ' در سال') : null), curve, h('p', { class: 'dim small' }, 'هر نقطه یک نماد اخزاست. نقطه‌ی توخالی یعنی در آخرین روز معامله نشده است.')) : null,
      type === 'treasury' ? h('p', { class: 'lead source-note' }, 'هر برگ اخزا در سررسید 100,000 تومان می‌شود و سود میانی ندارد. بازده، سود مرکب سالانه‌ی خرید امروز و نگه داشتن تا سررسید است، بدون کارمزد.') : null,
      type === 'housing' || type === 'treasury' ? null : h('p', { class: 'lead source-note' }, 'نرخ یا تاریخ سود این اوراق در داده‌ی رایگان نیست، پس بازده‌شان را حساب نمی‌کنیم. سود اسمی فقط وقتی می‌آید که در نام اوراق نوشته شده باشد.'),
      type === 'treasury' ? null : h('input', { class: 'field', type: 'search', value: text, placeholder: 'نماد یا نام ناشر', 'aria-label': 'جست‌وجو در اوراق', on: { input: (e) => { text = e.target.value; shown = 30; drawTable(); } } }));
    drawTable();
  };
  if (!b.rows.length) return none();
  if (type === 'treasury') text = ''; draw(); return [head, table, out];
}

// ---- Options -----------------------------------------------------------------------------------------------------
async function optionsTab() {
  const [o, w] = await Promise.all([getMore('options'), getMarkets()]), ime = (w.ime_option?.rows || []).filter((r) => r.title && r.value);
  return [h('p', { class: 'lead source-note' }, `${o.rows.length} دارایی پایه اختیار معامله دارند. یکی را باز کن تا همه‌ی قراردادهایش را ببینی.`),
    h('div', { class: 'panel' }, grid(['دارایی پایه', 'قیمت', 'روز', 'نوسان ضمنی', 'سهم اختیار خرید', 'ارزش معاملات', 'موقعیت باز'], o.rows.map((r) => [h('a', { class: 'who', href: `#/options/${encodeURIComponent(clean(r.base))}` }, h('b', null, clean(r.base)), h('span', null, `${r.calls + r.puts} قرارداد`)), n(price(r.spot)), move(r.change), n(yearly(r.iv)), r.value ? h('span', { class: 'share' }, h('i', { 'aria-hidden': 'true' }, h('b', { style: { width: `${(r.call_value / r.value) * 100}%` } })), n(`${Math.round((r.call_value / r.value) * 100)}%`)) : n(null, 'dim'), q(big(r.value)), q(count(r.oi))]))),
    h('p', { class: 'lead source-note' }, 'نوسان ضمنی، نوسان سالانه‌ای است که قیمت قراردادهای نزدیک به قیمت روز نشان می‌دهد. عدد بزرگ‌تر یعنی اختیار گران‌تر.'),
    ime.length ? section('اختیار در بورس کالا', null, h('div', { class: 'panel' }, grid(['دارایی پایه', 'قرارداد', 'موقعیت باز', 'ارزش معاملات'], ime.map((r) => [pair(r.title, `سررسید ${r.due}`), n(int(r.contracts)), n(int(r.open_interest)), q(big(r.value * 1000))])))) : null];
}
async function optionPage(base, params) {
  const all = await getMore('options'), row = all.rows.find((r) => norm(r.base) === norm(base));
  if (!row) { fill(view, h('div', { class: 'wrap' }, empty(`«${base}» اختیار معامله ندارد`, 'فهرست دارایی‌هایی را که اختیار دارند ببین.', h('a', { class: 'btn main', href: '#/markets/options' }, 'همه‌ی اختیارها')))); return; }
  const c = await getMore(`options/${row.file}`), box = h('div', { class: 'panel' }); let expiry = Math.max(0, c.expiries.findIndex((e) => e.date === params.get('e'))), side = 'call', only = true, wide = false;
  const line = (x, k) => ({ p: x?.p ? h('span', { class: 'two' }, n(price(x.p), 'strong'), move(x.ch, 'small')) : n(null, 'dim'), even: x?.even ? h('span', { class: 'two' }, n(price(x.even)), h('small', null, n(pct(x.need, 1)))) : n(null, 'dim'), iv: n(yearly(x?.iv), x?.iv ? '' : 'dim'), oi: x?.oi ? q(count(x.oi)) : n(null, 'dim'), in: x && (k === 'call' ? x.k < c.spot : x.k > c.spot) });
  const draw = (w) => {
    if (w) wide = w >= 820;
    const e = c.expiries[expiry], strikes = e.strikes.filter((s) => !only || s.call?.p || s.put?.p), cut = strikes.findIndex((s) => s.k > c.spot);
    const cols = [['p', 'قیمت'], ['even', 'سربه‌سر'], ['iv', 'نوسان'], ['oi', 'موقعیت باز']];
    const spot = (span) => h('tr', { class: 'spot' }, h('td', { colspan: span }, h('span', null, `${clean(c.base)} `, n(price(c.spot)))));
    const body = strikes.flatMap((s, i) => { const call = line(s.call, 'call'), put = line(s.put, 'put'), one = side === 'call' ? call : put;
      const tr = wide ? h('tr', null, cols.slice().reverse().map(([k]) => h('td', { class: `num ${call.in ? 'itm' : ''}` }, call[k])), h('th', { scope: 'row', class: 'strike' }, n(price(s.k))), cols.map(([k]) => h('td', { class: `num ${put.in ? 'itm' : ''}` }, put[k])))
        : h('tr', null, h('th', { scope: 'row', class: `strike ${one.in ? 'itm' : ''}` }, n(price(s.k))), cols.map(([k]) => h('td', { class: `num ${one.in ? 'itm' : ''}` }, one[k])));
      return i === cut ? [spot(wide ? 9 : 5), tr] : [tr]; });
    fill(box, h('div', { class: 'chain-tools' }, segment('سررسید', Object.fromEntries(c.expiries.map((x, i) => [String(i), `${day(x.date)}، ${x.days} روز`])), String(expiry), (k) => { expiry = Number(k); draw(); }),
      wide ? null : segment('نوع اختیار', { call: 'اختیار خرید', put: 'اختیار فروش' }, side, (k) => { side = k; draw(); }), segment('قراردادها', { on: 'معامله‌شده', off: 'همه' }, only ? 'on' : 'off', (k) => { only = k === 'on'; draw(); })),
    strikes.length ? h('div', { class: 'table-box' }, h('table', { class: `mini chain ${wide ? 'both' : ''}` }, h('thead', null, wide ? h('tr', null, h('th', { colspan: 4, class: 'side' }, 'اختیار خرید'), h('th', null), h('th', { colspan: 4, class: 'side' }, 'اختیار فروش')) : null,
      h('tr', null, wide ? cols.slice().reverse().map(([, t]) => h('th', { class: 'num' }, t)) : null, h('th', { class: 'strike' }, 'اعمال'), cols.map(([, t]) => h('th', { class: 'num' }, t)))), h('tbody', null, body))) : h('p', { class: 'lead' }, 'در این سررسید قراردادی معامله نشده است.'));
  };
  const calls = c.value ? c.call_value / c.value : null;
  fill(view, h('div', { class: 'wrap' }, pageHead(`اختیار معامله‌ی ${clean(c.base)}`, `داده‌ی ${day(c.day, 'full')}`, h('a', { class: 'btn', href: link(clean(c.base)) }, `صفحه‌ی ${clean(c.base)}`)),
    h('dl', { class: 'stats' }, [['قیمت پایه', [n(price(c.spot)), ' ', move(c.change)]], ['نوسان ضمنی', n(yearly(c.iv))], ['ارزش معاملات', q(big(c.value, true))], ['سهم اختیار خرید', n(calls == null ? null : `${Math.round(calls * 100)}%`)], ['موقعیت باز', q(count(c.oi))]].map(([k, x]) => h('div', null, h('dt', null, k), h('dd', null, x)))), box,
    h('details', null, h('summary', null, 'این ستون‌ها یعنی چه؟'), h('dl', { class: 'terms' }, [['سربه‌سر', 'قیمتی که دارایی پایه باید در سررسید داشته باشد تا خریدار نه سود کند نه زیان. درصد زیر آن، فاصله از قیمت امروز است.'], ['نوسان', `نوسان سالانه‌ای که قیمت قرارداد نشان می‌دهد، با مدل بلک‌شولز و نرخ بدون ریسک ${yearly(c.risk_free) || 'نامعلوم'} که از اخزا آمده است.`], ['سطر رنگی', 'اختیار در سود است: اعمالش همین امروز ارزش دارد.'], ['موقعیت باز', 'تعداد قراردادهایی که هنوز بسته نشده‌اند.']].map(([k, t]) => h('div', null, h('dt', null, k), h('dd', null, t)))))));
  observe(box, draw);
}

// ---- Futures and calendar -------------------------------------------------------------------------------------------
async function futuresTab() {
  const [f, w, market] = await Promise.all([getMore('futures'), getMarkets(), getMarket()]);
  const rows = f.rows.map((r) => { const spot = market.by.get(clean(r.base))?.price, days = r.due ? Math.round((Date.parse(r.due) - Date.parse(f.day)) / 864e5) : null; return { ...r, days, gap: spot && r.price && r.value ? r.price / spot - 1 : null }; });
  return [section('سهام و صندوق', null, h('div', { class: 'panel' }, grid(['قرارداد', 'قیمت', 'روز', 'فاصله با قیمت نقدی', 'تا سررسید', 'ارزش معاملات'], rows.map((r) => [pair(r.base ? `آتی ${r.base}` : r.name, r.symbol), n(price(r.price)), move(r.change), r.gap == null ? n(null, 'dim') : n(pct(r.gap, 1)), q(r.days == null ? null : `${r.days} روز`), q(big(r.value))])))),
    section('بورس کالا', null, h('div', { class: 'panel' }, grid(['قرارداد', 'قیمت', 'روز', 'موقعیت باز'], (w.ime_futures?.rows || []).map((x) => [clean(x.contract_description).replace('قرارداد آتی ', ''), n(price(x.pl)), move(num(x.plp) == null ? null : x.plp / 100), n(int(x.interest_open))]))))];
}
async function calendarPage() {
  const c = await getMore('calendar'), NAMES = { '': 'همه', meeting: 'مجمع', option: 'سررسید اختیار', bill: 'سررسید اخزا' }, out = h('div'); let type = '', shown = 12;
  const draw = () => {
    const days = new Map(); for (const e of c.rows) if (!type || e.type === type) { if (!days.has(e.d)) days.set(e.d, []); days.get(e.d).push(e); }
    const list = [...days].slice(0, shown), away = (d) => { const k = Math.round((Date.parse(d) - Date.parse(c.day)) / 864e5); return k <= 0 ? 'امروز' : k === 1 ? 'فردا' : `${k} روز دیگر`; };
    const chips = (symbols, to) => h('div', { class: 'cal-names' }, symbols.map((s) => h('a', { class: 'tag', href: to(clean(s)) }, clean(s))));
    fill(out, chipRow('نوع رویداد', NAMES, type, (k) => { type = k; shown = 12; draw(); }), list.length ? h('ol', { class: 'cal' }, list.map(([d, events]) => {
      const timed = events.filter((e) => e.type === 'meeting' && e.time), rest = events.filter((e) => e.type === 'meeting' && !e.time), bills = events.filter((e) => e.type === 'bill');
      return h('li', null, h('div', { class: 'cal-day' }, h('b', null, day(d)), h('span', null, `${day(d, 'week')}، ${away(d)}`)), h('div', { class: 'panel' },
        timed.map((e) => h('p', { class: 'cal-row' }, h('a', { href: link(clean(e.symbol)) }, h('b', null, clean(e.symbol))), ` ${clean(e.text)}، ساعت `, n(e.time))),
        rest.length ? h('div', { class: 'cal-row' }, h('h3', null, 'مجمع'), chips(rest.map((e) => e.symbol), link)) : null,
        events.filter((e) => e.type === 'option').map((e) => h('div', { class: 'cal-row' }, h('h3', null, 'سررسید اختیار معامله'), chips(e.symbols, (s) => `#/options/${encodeURIComponent(s)}?e=${d}`))),
        bills.length ? h('div', { class: 'cal-row' }, h('h3', null, 'سررسید اسناد خزانه'), chips(bills.map((e) => e.symbol), (s) => `#/markets/bonds?q=${encodeURIComponent(s)}`)) : null)); })) : h('p', { class: 'lead' }, 'رویدادی در پیش نیست.'),
    days.size > shown ? h('button', { type: 'button', class: 'btn wide', on: { click: () => { shown += 12; draw(); } } }, 'روزهای بیشتر') : null);
  };
  draw(); fill(view, h('div', { class: 'wrap narrow' }, pageHead('تقویم بازار', 'مجمع‌ها و سررسیدهای پیش رو. مجمع‌ها هنوز کامل نیستند: فقط آن‌هایی که تاریخشان در پرونده‌ی نماد یا عنوان اطلاعیه‌ی کدال آمده است.'), out));
}

// ---- The page that holds the tabs ------------------------------------------------------------------------------------
const MARKET_TABS = { gold: ['طلا، سکه و ارز', goldTab], funds: ['صندوق‌ها', fundsTab], bonds: ['اوراق و اخزا', bondsTab], options: ['اختیار معامله', optionsTab], futures: ['آتی', futuresTab], certificates: ['گواهی کالا', certificatesTab], physical: ['بازار فیزیکی', physicalTab], world: ['جهانی', worldTab], indices: ['شاخص‌ها', indicesTab] };
async function certificatesTab() { const w = await getMarkets(), more = w.warehouse?.rows || []; return [h('div', { class: 'panel' }, grid(['کالا', 'قیمت', 'روز', 'ارزش معاملات'], (w.ime_certificate?.rows || []).map((x) => [pair(x.commodity, x.contract_description), n(price(x.pl)), move(num(x.plp) == null ? null : x.plp / 100), q(big(num(x.tval) == null ? null : x.tval * 1000))]))), more.length ? section('گواهی‌های انبار روی تابلوی بورس', null, h('div', { class: 'panel' }, grid(['گواهی', 'قیمت', 'روز', 'ارزش معاملات'], more.map((x) => [pair(x.l30, x.l18), n(price(x.pc)), move(num(x.pcp) == null ? null : x.pcp / 100), q(big(x.tval))])))) : null]; }
async function physicalTab() { const w = await getMarkets(); return h('div', { class: 'panel' }, grid(['کالا', 'عرضه', 'تقاضا', 'ارزش'], (w.ime_physical?.rows || []).map((x) => [pair(x.l30, x.producer), n(int(x.volume_offer)), n(int(x.demand)), q(big(num(x.tval) == null ? null : x.tval * 1000))]))); }
async function worldTab() { const w = await getMarkets(), groups = (w.commodity?.groups || []).filter((g) => g.items.length); return groups.length ? h('div', { class: 'thirds' }, groups.map((g) => h('div', { class: 'panel' }, h('h2', null, g.name), grid(['کالا', 'دلار', 'روز'], g.items.map((x) => [clean(x.name), n(usd(x.price)), move(num(x.change_percent) == null ? null : x.change_percent / 100)]))))) : none(); }
async function indicesTab() { const w = await getMarkets(), past = w.indices?.tse_history || []; return [past.length > 1 ? h('div', { class: 'panel' }, h('h2', null, 'شاخص کل'), lineChart([{ name: 'شاخص کل', cls: 'main', points: past.map((p) => ({ d: p.d, v: num(p.v) })) }], { format: (x) => int(x) })) : null, h('div', { class: 'panel' }, grid(['شاخص', 'مقدار', 'روز'], (w.indices?.selected || []).map((x) => [clean(x.name), n(int(x.index)), move(num(x.index_change_percent) == null ? null : x.index_change_percent / 100)])))]; }
async function marketsPage(params, tab, item) {
  const name = MARKET_TABS[tab] ? tab : 'gold', body = await MARKET_TABS[name][1](item, params), w = await getMarkets(), when = name === 'world' ? w.commodity?.day : name === 'indices' ? w.indices?.day : (await getMore('gold')).day;
  const tabs = h('nav', { class: 'chips scroll', 'aria-label': 'بازارها' }, Object.entries(MARKET_TABS).map(([k, x]) => h('a', { href: `#/markets/${k}`, 'aria-current': k === name ? 'page' : null }, x[0])));
  fill(view, h('div', { class: 'wrap' }, pageHead(MARKET_TABS[name][0], when ? `داده‌ی ${day(when, 'week')} ${day(when, 'full')}` : null), tabs, h('div', { class: `tab-${name}` }, body)));
  tabs.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' });
}
