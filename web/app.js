'use strict';
// V4 Invest web UI. No dependencies. Text from data is only ever inserted as text, never as HTML.

// ---- Helpers ---------------------------------------------------------------------------------
const $ = (id) => document.getElementById(id);
const SVG = 'http://www.w3.org/2000/svg';
function put(node, attrs, children) {
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'on') for (const [name, fn] of Object.entries(v)) node.addEventListener(name, fn);
    else if (k === 'style') Object.assign(node.style, v);
    else node.setAttribute(k, v === true ? '' : v);
  }
  node.append(...children.flat(3).filter((c) => c != null && c !== false).map((c) => (c instanceof Node ? c : String(c))));
  return node;
}
const h = (tag, attrs, ...children) => put(document.createElement(tag), attrs, children);
const v = (tag, attrs, ...children) => put(document.createElementNS(SVG, tag), attrs, children);
const fill = (node, ...children) => { node.replaceChildren(); return put(node, null, children); };
const icon = (name) => v('svg', { class: 'ico', 'aria-hidden': 'true' }, v('use', { href: `#i-${name}` }));
const clean = (s) => String(s ?? '').replace(/[يى]/g, 'ی').replace(/ك/g, 'ک').trim();
const num = (x) => (x == null || x === '' || isNaN(Number(x)) ? null : Number(x));
const load = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } };
const save = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage blocked */ } };

// ---- Numbers: Latin digits everywhere, money in toman or rial -----------------------------------
const nf = (d) => new Intl.NumberFormat('en-US', { maximumFractionDigits: d });
const N0 = nf(0), N1 = nf(1), N2 = nf(2);
let unit = load('v4i-unit', 'toman') === 'rial' ? 'rial' : 'toman';
const unitName = () => (unit === 'toman' ? 'تومان' : 'ریال');
const inUnit = (rial) => (unit === 'toman' ? rial / 10 : rial);
const minus = (s) => s.replace('-', '−');
const int = (x) => (num(x) == null ? null : minus(N0.format(Number(x))));
const dec = (x) => (num(x) == null ? null : minus(N1.format(Number(x))));
const price = (rial) => (num(rial) == null ? null : (unit === 'toman' && Number(rial) < 100000 ? N1 : N0).format(inUnit(Number(rial))));
function big(rial, withUnit = false) {
  if (num(rial) == null) return null;
  const x = inUnit(Number(rial)), a = Math.abs(x);
  const [size, name] = a >= 1e12 ? [1e12, unit === 'toman' ? 'همت' : 'هزار میلیارد'] : a >= 1e9 ? [1e9, 'میلیارد'] : a >= 1e6 ? [1e6, 'میلیون'] : [1, ''];
  const value = x / size, text = minus((Math.abs(value) >= 100 ? N0 : N1).format(value));
  return `${text}${name ? ' ' + name : ''}${withUnit && !(unit === 'toman' && size === 1e12) ? ' ' + unitName() : ''}`;
}
function count(x) {
  const n = num(x); if (n == null) return null; const a = Math.abs(n);
  const [size, name] = a >= 1e9 ? [1e9, ' میلیارد'] : a >= 1e6 ? [1e6, ' میلیون'] : [1, ''];
  return minus((size === 1 ? N0 : N1).format(n / size)) + name;
}
const pct = (x, digits = 2) => (num(x) == null ? null : `${x > 0 ? '+' : x < 0 ? '−' : ''}${new Intl.NumberFormat('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(Math.abs(x) * 100)}%`);
const share = (x) => (num(x) == null ? null : `${minus(N1.format(x * 100))}%`);
const tone = (x) => (num(x) == null || Number(x) === 0 ? 'flat' : x > 0 ? 'up' : 'down');
const move = (x, cls = '') => h('bdi', { class: `move ${tone(x)} ${cls}`, dir: 'ltr' }, pct(x) ?? 'نامشخص');
const n = (text, cls = '') => h('bdi', { class: `n ${cls}`, dir: 'ltr' }, text ?? '–');
// A value with a Persian unit word keeps its own right-to-left order.
const q = (text, cls = '') => h('bdi', { class: `n ${cls}`, dir: 'rtl' }, text ?? '–');
const DAY = { long: new Intl.DateTimeFormat('fa-IR-u-nu-latn', { day: 'numeric', month: 'long', timeZone: 'UTC' }),
  week: new Intl.DateTimeFormat('fa-IR', { weekday: 'long', timeZone: 'UTC' }),
  full: new Intl.DateTimeFormat('fa-IR-u-nu-latn', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }) };
const day = (iso, kind = 'long') => (!iso ? '' : kind === 'month' ? day(iso, 'full').replace(/^\d+ /, '') : DAY[kind].format(new Date(`${iso.slice(0, 10)}T00:00:00Z`)));

// ---- Words -----------------------------------------------------------------------------------------
const DIMS = [['momentum', 'روند'], ['risk', 'کم‌ریسکی'], ['liquidity', 'نقدشوندگی'], ['valuation', 'ارزندگی'], ['quality', 'کیفیت سود'], ['flow', 'پول حقیقی']];
const DIM_NOTE = { momentum: 'بازده‌ی اخیر و جای قیمت نسبت به میانگین‌ها', risk: 'نوسان کمتر و افت کمتر امتیاز بیشتری دارد', liquidity: 'ارزش معاملات روزانه و سهام شناور',
  valuation: 'قیمت نسبت به سود، در مقایسه با هم‌صنعتی‌ها', quality: 'سودآوری در صورت‌های مالی', flow: 'قدرت خرید حقیقی‌ها نسبت به فروش' };
const STANCE = { buy_candidate: 'قوی', hold: 'متوسط', sell_candidate: 'ضعیف' };
const KIND = { stock: 'سهام', fund: 'صندوق', rights: 'حق تقدم', certificate: 'گواهی', bond: 'اوراق' };
const FUND = { equity: 'سهامی', leveraged: 'اهرمی', commodity: 'طلا و کالا', fixed_income: 'درآمد ثابت', other: 'سایر' };
// Beside the main score, two plain questions answered only by the dimensions they name.
const LOOK = { cheap: 'ارزان است؟', rising: 'از بازار جلوتر است؟' };
function look(k, dims) { // dims in the order of DIMS
  return dims?.[k === 'cheap' ? 3 : 0] ?? null;
}
const than = (x, good, middle, bad) => (x >= 60 ? good : x <= 40 ? bad : middle);
function lookText(k, s) {
  const dim = (d) => s.dimensions[d].score;
  if (k === 'cheap') {
    const peers = Object.values(s.metrics).some((m) => m.dimension === 'valuation' && m.method.endsWith('in sector')) ? 'هم‌صنعتی‌ها' : 'سهم‌ها';
    return than(dim('valuation'), `نسبت به سود و فروشش، ارزان‌تر از بیشتر ${peers} است.`, `نسبت به سود و فروشش، نه ارزان است و نه گران.`, `نسبت به سود و فروشش، گران‌تر از بیشتر ${peers} است.`);
  }
  // The share's own move first: in a rising market a share can climb and still trail the others.
  const month = s.metrics.return_20d?.value, own = month == null ? '' : Math.abs(month) < 0.005 ? 'در 20 روز معاملاتی تقریباً ثابت مانده' : `در 20 روز معاملاتی ${share(Math.abs(month))} ${month > 0 ? 'رشد کرده' : 'افت کرده'}`;
  const t = than(dim('momentum'), 'روندش از بیشتر سهم‌ها بهتر است', 'روندش در حد میانه‌ی بازار است', 'روندش از بیشتر سهم‌ها ضعیف‌تر است');
  return own ? `${own}؛ ${t}.` : `${t}.`;
}
const METRIC = {
  return_5d: ['بازده‌ی 5 روز', share], return_20d: ['بازده‌ی 20 روز', share], return_60d: ['بازده‌ی 60 روز', share], return_120d: ['بازده‌ی 120 روز', share],
  above_sma50: ['فاصله از میانگین 50 روزه', share], sma50_over_sma200: ['میانگین 50 به 200 روزه', share], range_position_52w: ['جای قیمت در بازه‌ی یک‌ساله', share],
  volatility_60d: ['نوسان سالانه', share], max_drawdown_240d: ['بیشترین افت یک سال', share], median_value_60d: ['ارزش معاملات روزانه', (x) => big(x)],
  free_float: ['سهام شناور', share], earnings_yield: ['سود به قیمت (E/P)', share], book_to_price: ['ارزش دفتری به قیمت', dec], dividend_yield: ['بازده‌ی سود نقدی', share],
  price_to_sales: ['قیمت به فروش (P/S)', dec], roe: ['بازده‌ی حقوق صاحبان سهام', share], net_margin: ['حاشیه‌ی سود خالص', share],
  operating_cash_conversion: ['نقد عملیاتی به سود', dec], buyer_power_20d: ['قدرت خریدار حقیقی', dec], net_inflow_ratio_20d: ['ورود پول به معاملات', share] };
const FACT = { revenue: 'درآمد', gross_profit: 'سود ناخالص', operating_income: 'سود عملیاتی', net_income: 'سود خالص', operating_cash_flow: 'جریان نقد عملیاتی',
  eps: 'سود هر سهم', dps: 'سود نقدی هر سهم', total_assets: 'دارایی‌ها', total_liabilities: 'بدهی‌ها', total_equity: 'حقوق صاحبان سهام', shares_outstanding: 'تعداد سهام' };
function reason(r) {
  const fixed = { 'capped at hold: preliminary': 'تا داده کامل نشود، متوسط می‌ماند.', 'capped at hold: low liquidity': 'به‌خاطر نقدشوندگی کم، بالاتر از متوسط نمی‌رود.',
    'capped at hold: loss-making': 'شرکت زیان‌ده است، پس بالاتر از متوسط نمی‌رود.', 'loss-making on trailing earnings': 'شرکت در دوازده ماه اخیر زیان داده است.',
    'no corporate-action source; unadjusted prices used': 'تاریخچه‌ی تعدیل‌شده هنوز دریافت نشده است.', 'no valuation: investment company without a net asset value': 'برای شرکت سرمایه‌گذاری، P/E معیار ارزانی نیست. بدون NAV، ارزندگی حساب نمی‌شود.',
    'price data stale': 'قیمت قدیمی است؛ نماد این روزها معامله نشده.', 'conflicting financial facts': 'منابع درباره‌ی صورت‌های مالی یکی نیستند.', 'conflicting price days excluded': 'روزهایی با قیمت متناقض کنار گذاشته شد.' }[r];
  if (fixed) return fixed;
  if (r.startsWith('earnings yield from')) return 'سود هر سهم، عدد اعلامی بورس است، نه صورت مالی حسابرسی‌شده.';
  let m = r.match(/^liquidity from (\d+)/); if (m) return `نقدشوندگی از ${m[1]} روز معاملاتی حساب شده است.`;
  m = r.match(/^flows from (\d+)/); if (m) return `پول حقیقی از ${m[1]} روز معاملاتی حساب شده است.`;
  if (r.startsWith('source-adjusted')) return 'قیمت‌ها برای افزایش سرمایه و سود نقدی تعدیل شده‌اند.';
  return null; // technical detail without a plain wording: left to the documentation
}

// ---- Data: static JSON (GitHub Pages) or the local API (python -m v4invest.web) ----------------------
const STATIC = document.querySelector('meta[name="v4i-mode"]')?.content === 'static';
const cache = new Map();
function json(url) {
  if (!cache.has(url)) {
    const task = fetch(url).then((r) => { if (!r.ok) throw new Error(`${r.status}`); return r.json(); });
    task.catch(() => cache.delete(url)); cache.set(url, task);
  }
  return cache.get(url);
}
const getMeta = () => json(STATIC ? 'data/meta.json' : '/api/meta');
const getMarkets = () => json(STATIC ? 'data/markets.json' : '/api/markets');
const getTrack = () => json(STATIC ? 'data/track.json' : '/api/track');
let marketData;
async function getMarket() {
  if (!marketData) {
    const data = await json(STATIC ? 'data/market-balanced.json' : '/api/market');
    for (const r of data.rows) {
      Object.assign(r, { symbol: clean(r.symbol), name: clean(r.name), sector: clean(r.sector) || 'سایر', instrument_type: r.instrument_type || 'stock',
        price: num(r.price), cap: num(r.market_cap), val: num(r.value), net: num(r.net_individual), spark: r.spark.map(Number) });
      const lo = num(r.low_1y), hi = num(r.high_1y);
      r.place = lo && hi > lo ? Math.min(1, Math.max(0, (r.price - lo) / (hi - lo))) : null;
    }
    data.by = new Map(data.rows.map((r) => [r.symbol, r]));
    data.stocks = data.rows.filter((r) => r.instrument_type === 'stock');
    marketData = data;
  }
  return marketData;
}
const AR = { 'ي': 'ی', 'ى': 'ی', 'ك': 'ک' };
const KEYS = { q: 'ض', w: 'ص', e: 'ث', r: 'ق', t: 'ف', y: 'غ', u: 'ع', i: 'ه', o: 'خ', p: 'ح', '[': 'ج', ']': 'چ', a: 'ش', s: 'س', d: 'ی', f: 'ب', g: 'ل', h: 'ا', j: 'ت', k: 'ن', l: 'م', ';': 'ک', "'": 'گ', z: 'ظ', x: 'ط', c: 'ز', v: 'ر', b: 'ذ', n: 'د', m: 'پ', ',': 'و', '\\': 'پ', H: 'آ' };
function norm(text) {
  return String(text ?? '').normalize('NFKC').replace(/[يىك]/g, (c) => AR[c]).replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x6f0))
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
// How a Persian word sounds in Latin letters, consonants only: «فولاد» and "foolad" are both f-l-d.
const SOUND = { ب: 'b', پ: 'p', ت: 't', ط: 't', ث: 's', س: 's', ص: 's', ج: 'j', چ: 'C', ح: 'h', ه: 'h', خ: 'K', د: 'd', ذ: 'z', ز: 'z', ض: 'z', ظ: 'z', ر: 'r', ژ: 'Z', ش: 'S', غ: 'G', ق: 'G', ف: 'f', ک: 'k', گ: 'g', ل: 'l', م: 'm', ن: 'n' };
const soundFa = (text) => [...text].map((c) => SOUND[c] || (c === ' ' ? ' ' : '')).join('').replace(/([^ ])\1/g, '$1').replace(/h(?= |$)/g, '');
const soundEn = (text) => text.toLowerCase().replace(/kh/g, 'K').replace(/sh/g, 'S').replace(/ch/g, 'C').replace(/zh/g, 'Z').replace(/gh|q/g, 'G').replace(/ph/g, 'f').replace(/x/g, 'ks').replace(/c/g, 'k').replace(/[aeiouwvy]/g, '').replace(/[^a-zA-Z ]/g, '').replace(/([^ ])\1/g, '$1').replace(/h(?= |$)/g, '');
function soundHits(index, query) {
  const want = soundEn(query.trim()), compact = want.replace(/ /g, '');
  if (compact.length < 2) return [];
  return index.map((r) => { r.sound ??= [soundFa(r.k_symbol).replace(/ /g, ''), ...r.k_names.map(soundFa)];
    const score = r.sound[0] === compact ? 88 : r.k_isin?.slice(4, 8) === query.trim().toLowerCase() ? 86 : r.sound.slice(1).some((x) => (compact.length > 2 ? ` ${x} `.includes(` ${want} `) : x === want)) ? 72 : compact.length > 3 && r.sound.slice(1).some((x) => ` ${x}`.includes(` ${want}`)) ? 62 : 0;
    return score ? { score, r } : null; }).filter(Boolean);
}
// Everything that is not a symbol page: gold, dollar, bonds, options, futures, indices and the site's own pages.
const SITE = [['غربالگر', '#/screen', 'فیلتر screener'], ['تقویم بازار', '#/calendar', 'مجمع سررسید calendar'], ['صندوق‌ها و حباب', '#/markets/funds', 'nav صندوق طلا حباب etf fund'], ['اسناد خزانه (اخزا)', '#/markets/bonds', 'اخزا اوراق بدهی بازده ytm bond'], ['اختیار معامله', '#/markets/options', 'option آپشن'], ['مقایسه‌ی نمادها', '#/compare', 'compare'], ['کدال', '#/codal', 'codal اطلاعیه'], ['کارنامه‌ی امتیازها', '#/track', '']].map(([t, u, k]) => ({ t, u, g: 'بخش سایت', k: norm(`${t} ${k}`) }));
async function findMore(query) {
  if (!STATIC || !(await getMeta()).markets) return [];
  const term = norm(query), tight = term.replace(/ /g, '');
  return [...SITE, ...(await getMore('more'))].map((x) => { const words = x.k.split(' '), title = norm(x.t), rank = title === term ? 100 : words.includes(term) ? 93 : title.startsWith(term) || x.k.replace(/ /g, '').startsWith(tight) ? 86 : term.split(' ').every((w) => words.some((y) => y.startsWith(w))) ? 78 : term.length > 2 && x.k.includes(term) ? 66 : 0;
    return rank ? { ...x, rank } : null; }).filter(Boolean).sort((a, b) => b.rank - a.rank);
}
function rankIndex(index, term) {
  const c = term.replace(/ /g, ''), hits = [];
  if (!c) return hits;
  for (const r of index) {
    const sym = r.k_symbol.replace(/ /g, ''), names = r.k_names;
    let score = 0;
    if (c === sym) score = 100; else if (r.k_isin && c === r.k_isin) score = 98;
    else if (names.some((x) => x.replace(/ /g, '') === c)) score = 95;
    else if (sym.startsWith(c)) score = 90 - Math.min(sym.length - c.length, 9);
    else if (names.some((x) => x.startsWith(term) || x.split(' ').some((w) => w.startsWith(term)))) score = 80;
    else if (sym.includes(c) || names.some((x) => x.replace(/ /g, '').includes(c))) score = 70;
    else if (c.length >= 3 && oneEdit(c, sym)) score = 65;
    if (score) hits.push({ score, r });
  }
  return hits;
}
async function find(query) {
  if (!STATIC) return (await (await fetch(`/api/search?q=${encodeURIComponent(query)}`)).json()).map((r) => ({ symbol: clean(r.symbol), name: clean(r.name) }));
  const index = await json('data/search.json'), market = await getMarket(), term = norm(query);
  let hits = rankIndex(index, term);
  if (/^[\x00-\x7f]+$/.test(query) && !hits.some((x) => x.score >= 90)) {
    const fixed = norm([...query.trim()].map((ch) => KEYS[ch] ?? ch).join(''));
    if (fixed !== term) hits = hits.concat(rankIndex(index, fixed).map((x) => ({ score: x.score - 5, r: x.r })));
    hits = hits.concat(soundHits(index, query));
  }
  const seen = new Set(), weight = (x) => market.by.get(clean(x.r.symbol))?.cap || 0;
  return hits.sort((a, b) => b.score - a.score || weight(b) - weight(a)).filter((x) => !seen.has(x.r.file) && seen.add(x.r.file))
    .map((x) => ({ symbol: clean(x.r.symbol), name: clean(x.r.name), file: x.r.file, score: x.score }));
}
async function getDossier(symbol) {
  if (!STATIC) { const d = await json(`/api/dossier?q=${encodeURIComponent(symbol)}`); return d.found ? d : null; }
  const index = await json('data/search.json'), key = norm(symbol);
  const file = (index.find((r) => r.k_symbol === key) || index.find((r) => r.k_names.includes(key)))?.file;
  return file ? json(`data/dossier/${file}.json`) : null;
}

// ---- Watchlists: kept on this device. Everything goes through `lists`, so an account can take over storage later. -------
const lists = {
  data: load('v4i-lists', null),
  init() {
    if (!this.data || !Array.isArray(this.data.all) || !this.data.all.length) {
      this.data = { active: 'main', all: [{ id: 'main', name: 'واچ‌لیست من', items: load('v4i-watch', []).map(clean) }] };
    }
    if (!this.current()) this.data.active = this.data.all[0].id;
  },
  store() { save('v4i-lists', this.data); },
  current() { return this.data.all.find((l) => l.id === this.data.active); },
  has(symbol) { return this.data.all.some((l) => l.items.includes(symbol)); },
  toggle(id, symbol) {
    const list = this.data.all.find((l) => l.id === id);
    const on = !list.items.includes(symbol);
    if (on) list.items.push(symbol); else list.items = list.items.filter((s) => s !== symbol);
    this.store(); return on;
  },
  create(name) { const list = { id: `l${Date.now()}`, name, items: [] }; this.data.all.push(list); this.data.active = list.id; this.store(); return list; },
  remove(id) { this.data.all = this.data.all.filter((l) => l.id !== id); this.init(); this.store(); },
};
lists.init();
let toastTimer;
function toast(text, action) {
  clearTimeout(toastTimer);
  fill($('toast'), h('span', null, text), action ? h('button', { type: 'button', on: { click: () => { action[1](); $('toast').classList.remove('on'); } } }, action[0]) : '');
  $('toast').classList.add('on'); toastTimer = setTimeout(() => $('toast').classList.remove('on'), 5000);
}
function star(symbol, after) {
  const button = h('button', { type: 'button', class: 'star', 'aria-pressed': String(lists.has(symbol)), 'aria-label': `${symbol} در واچ‌لیست`, on: { click: (e) => {
    e.stopPropagation(); e.preventDefault();
    if (lists.data.all.length > 1) { openLists(symbol, sync); return; }
    const on = lists.toggle(lists.data.active, symbol); sync();
    toast(on ? `${symbol} به واچ‌لیست اضافه شد` : `${symbol} از واچ‌لیست برداشته شد`, ['برگردان', () => { lists.toggle(lists.data.active, symbol); sync(); }]);
  } } }, icon('star'));
  const sync = () => { button.setAttribute('aria-pressed', String(lists.has(symbol))); after?.(); };
  return button;
}
function nameForm(label, value, done) {
  const input = h('input', { type: 'text', maxlength: 30, value, 'aria-label': 'نام لیست', placeholder: 'مثلاً دارویی‌ها', required: true });
  return h('form', { class: 'inline-form', on: { submit: (e) => { e.preventDefault(); const name = input.value.trim(); if (name) done(name); } } }, input, h('button', { class: 'btn main' }, label));
}
function openLists(symbol, after) {
  const box = $('lists');
  const draw = () => fill(box, sheetHead(`${symbol} در کدام لیست باشد؟`),
    h('div', { class: 'choices' }, lists.data.all.map((l) => h('button', { type: 'button', role: 'checkbox', 'aria-checked': String(l.items.includes(symbol)), on: { click: () => { lists.toggle(l.id, symbol); draw(); after?.(); } } },
      h('span', { class: 'tick' }, icon('check')), h('span', null, l.name), n(l.items.length, 'dim')))),
    nameForm('ساختن لیست', '', (name) => { const l = lists.create(name); lists.toggle(l.id, symbol); draw(); after?.(); }));
  draw(); box.showModal();
}
const sheetHead = (title) => h('div', { class: 'sheet-head' }, h('h2', null, title), h('button', { type: 'button', class: 'tool', 'data-close': true, 'aria-label': 'بستن' }, icon('close')));

// ---- The score fingerprint: six bars, one per dimension; a missing dimension is an empty slot -------------
function print(dims, cls = '') {
  const label = dims ? DIMS.map(([, name], i) => `${name} ${dims[i] == null ? 'بدون داده' : Math.round(dims[i])}`).join('، ') : 'بدون امتیاز';
  return v('svg', { class: `print ${cls}`, viewBox: '0 0 47 24', role: 'img', 'aria-label': label },
    DIMS.map((_, i) => { const x = dims?.[i]; const tall = x == null ? 0 : 3 + (x / 100) * 21;
      return [v('rect', { class: 'slot', x: i * 8, y: 0, width: 7, height: 24, rx: 1.5 }), x == null ? null : v('rect', { class: 'fillbar', x: i * 8, y: 24 - tall, width: 7, height: tall, rx: 1.5 })]; }));
}
function scoreCell(r) {
  if (r.composite == null || r.stance === 'insufficient_data') return h('span', { class: 'dim small' }, r.instrument_type === 'stock' ? 'داده کم است' : 'بدون امتیاز');
  return h('span', { class: `score ${r.preliminary ? 'early' : r.stance}` }, print(r.dims), n(Math.round(r.composite), 'score-n'), h('span', { class: 'score-w' }, r.preliminary ? 'اولیه' : STANCE[r.stance]));
}
function spark(values) {
  if (values.length < 2) return null;
  const lo = Math.min(...values), hi = Math.max(...values), y = (x) => 26 - ((x - lo) / (hi - lo || 1)) * 24;
  return v('svg', { class: `spark ${tone(values.at(-1) - values[0])}`, viewBox: '0 0 88 28', preserveAspectRatio: 'none', 'aria-hidden': 'true' },
    v('polyline', { points: values.map((x, i) => `${((i / (values.length - 1)) * 88).toFixed(1)},${y(x).toFixed(1)}`).join(' ') }));
}
const complete = (r) => r.composite != null && !r.preliminary && r.stance in STANCE;
const link = (symbol) => `#/s/${encodeURIComponent(symbol)}`;
const segment = (label, options, value, change) => h('div', { class: 'segment', role: 'group', 'aria-label': label },
  Object.entries(options).map(([k, text]) => h('button', { type: 'button', 'aria-pressed': String(k === value), on: { click: () => change(k) } }, text)));
const limitTag = (r) => (r.at_limit ? h('span', { class: `tag ${r.at_limit}` }, r.at_limit === 'up' ? 'سقف مجاز' : 'کف مجاز') : null);
const section = (title, extra, ...body) => h('section', { class: 'block' }, h('div', { class: 'block-head' }, h('h2', null, title), extra), body);

// ---- Market map -------------------------------------------------------------------------------------
function squarify(items, x, y, w, t) {
  // Squarified treemap: rows along the shorter side while the worst aspect ratio improves.
  const out = [], total = items.reduce((s, i) => s + i.size, 0);
  if (!total || w <= 0 || t <= 0) return out;
  let rest = items.map((i) => ({ ...i, area: (i.size / total) * w * t }));
  const worst = (row, side) => { const s = row.reduce((a, r) => a + r.area, 0); return Math.max(...row.map((r) => Math.max((side * side * r.area) / (s * s), (s * s) / (side * side * r.area)))); };
  while (rest.length) {
    const side = Math.min(w, t); let row = [rest[0]], k = 1;
    while (k < rest.length && worst([...row, rest[k]], side) <= worst(row, side)) row.push(rest[k++]);
    const depth = row.reduce((a, r) => a + r.area, 0) / side; let at = 0;
    for (const r of row) {
      const len = r.area / depth;
      out.push(w >= t ? { ...r, x, y: y + at, w: depth, t: len } : { ...r, x: x + at, y, w: len, t: depth }); at += len;
    }
    if (w >= t) { x += depth; w -= depth; } else { y += depth; t -= depth; }
    rest = rest.slice(k);
  }
  return out;
}
function heat(x, full) {
  if (num(x) == null) return 'var(--map-flat)';
  const t = Math.min(1, Math.abs(x) / full), step = t < 0.08 ? 0 : t < 0.4 ? 1 : t < 0.8 ? 2 : 3;
  return step ? `var(--map-${x > 0 ? 'up' : 'down'}-${step})` : 'var(--map-flat)';
}
const PERIOD = { change_1d: ['روز', 0.03], change_7d: ['هفته', 0.08], change_30d: ['ماه', 0.2] };
let mapPeriod = 'change_1d', mapSize = 'cap', mapSector = null, observers = [];
function observe(node, draw) {
  let width = 0;
  const ro = new ResizeObserver(() => { const w = Math.round(node.clientWidth); if (w && w !== width) { width = w; draw(w); } });
  ro.observe(node); observers.push(ro);
}
function marketMap(market) {
  const box = h('div', { class: 'map', role: 'group', 'aria-label': 'نقشه‌ی بازار؛ اندازه‌ی هر خانه وزن سهم و رنگ آن تغییر قیمت است' });
  const legend = h('div', { class: 'map-legend', 'aria-hidden': 'true' }), crumb = h('div', { class: 'map-crumb' });
  let width = 0;
  const draw = (w) => {
    width = w || width; if (!width) return;
    const phone = width < 640, height = phone ? 440 : Math.min(620, Math.round(width * 0.46)), [, full] = PERIOD[mapPeriod];
    const rows = market.stocks.filter((r) => r[mapSize] > 0).sort((a, b) => b[mapSize] - a[mapSize]);
    const groups = new Map();
    for (const r of rows) { if (!groups.has(r.sector)) groups.set(r.sector, []); groups.get(r.sector).push(r); }
    const all = [...groups].map(([sector, items]) => ({ sector, items, size: items.reduce((s, r) => s + r[mapSize], 0) })).sort((a, b) => b.size - a.size);
    const inside = phone && all.find((g) => g.sector === mapSector), nodes = [];
    let sectors = inside ? [inside] : all.slice(0, phone ? 7 : 16);
    // On a phone every target is at least a fingertip wide: drop the smallest until that holds.
    const roomy = (list, w, t) => { while (list.length > 1 && squarify(list, 0, 0, w, t).some((x) => Math.min(x.w, x.t) < 44)) list = list.slice(0, -1); return list; };
    if (phone && !inside) sectors = roomy(sectors, width, height);
    for (const g of squarify(sectors, 0, 0, width, height)) {
      const bar = g.w > 58 && g.t > 48 ? 19 : 0;
      const at = { left: `${g.x}px`, top: `${g.y}px`, width: `${g.w}px`, height: `${g.t}px` };
      if (phone) nodes.push(h('div', { class: 'map-sector', style: at }, bar ? h('span', null, g.sector) : ''));
      else nodes.push(h('a', { class: 'map-sector', href: `#/screen?sector=${encodeURIComponent(g.sector)}`, title: g.sector, tabindex: bar ? null : -1, style: at }, bar ? h('span', null, g.sector) : ''));
      const top = g.items.slice(0, inside ? 24 : phone ? 9 : 14), kept = inside ? roomy(top.map((i) => ({ row: i, size: i[mapSize] })), g.w - 2, g.t - bar - 1).map((x) => x.row) : top;
      for (const r of squarify(kept.map((i) => ({ row: i, size: i[mapSize] })), g.x + 1, g.y + bar, g.w - 2, g.t - bar - 1)) {
        const change = r.row[mapPeriod], size = Math.max(9, Math.min(34, Math.min(r.w / (r.row.symbol.length * 0.72), r.t / 2.7)));
        const words = r.w > 26 && r.t > 17 && size >= 10;
        nodes.push(h(phone && !inside ? 'span' : 'a', { class: 'map-tile', href: phone && !inside ? null : link(r.row.symbol), tabindex: words ? null : -1, title: `${r.row.symbol}، ${r.row.name}، ${pct(change) ?? 'نامشخص'}`, 'aria-label': `${r.row.symbol} ${pct(change) ?? ''}`,
          style: { left: `${r.x}px`, top: `${r.y}px`, width: `${r.w}px`, height: `${r.t}px`, background: heat(change, full), fontSize: `${size}px` } },
        words ? h('b', null, r.row.symbol) : null, words && r.t > size * 2.6 && r.w > 40 ? h('bdi', { dir: 'ltr' }, pct(change, 1) ?? '') : null));
      }
      if (phone && !inside) nodes.push(h('button', { type: 'button', class: 'map-open', 'aria-label': `باز کردن صنعت ${g.sector}`, style: at, on: { click: () => { mapSector = g.sector; draw(); } } }));
    }
    box.style.height = `${height}px`; fill(box, ...nodes);
    fill(crumb, phone ? (inside ? [h('button', { type: 'button', class: 'text-btn', on: { click: () => { mapSector = null; draw(); } } }, 'همه‌ی صنعت‌ها'), h('b', null, inside.sector), h('a', { class: 'text-btn', href: `#/screen?sector=${encodeURIComponent(inside.sector)}` }, 'فهرست')] : h('span', null, 'برای دیدن سهم‌ها، روی یک صنعت بزن.')) : null);
    fill(legend, n(`−${full * 100}%`), ...['down-3', 'down-2', 'down-1', 'flat', 'up-1', 'up-2', 'up-3'].map((c) => h('i', { style: { background: `var(--map-${c})` } })), n(`+${full * 100}%`));
  };
  const controls = h('div', { class: 'map-tools' });
  const tools = () => fill(controls, 
    segment('بازه‌ی تغییر', Object.fromEntries(Object.entries(PERIOD).map(([k, x]) => [k, x[0]])), mapPeriod, (k) => { mapPeriod = k; tools(); draw(); }),
    segment('اندازه‌ی خانه‌ها', { cap: 'ارزش بازار', val: 'معاملات' }, mapSize, (k) => { mapSize = k; tools(); draw(); }), legend);
  tools(); observe(box, draw);
  return h('div', { class: 'map-wrap' }, controls, crumb, box);
}

// ---- Rows: a table on wide screens, a list on phones ------------------------------------------------------
const lookOf = (r, k) => (r.composite == null || r.stance === 'insufficient_data' ? null : look(k, r.dims));
const lookRank = (r, k) => { const x = lookOf(r, k); return x == null ? null : x + (r.preliminary ? 0 : 1000); };
const lookCell = (k) => (r) => { const x = lookOf(r, k); return n(x == null ? null : Math.round(x), r.preliminary ? 'dim' : ''); };
const COLS = {
  symbol: ['نماد', (r) => r.symbol], price: ['قیمت', (r) => r.price], change_1d: ['روز', (r) => r.change_1d], change_7d: ['هفته', (r) => r.change_7d], change_30d: ['ماه', (r) => r.change_30d],
  cap: ['ارزش بازار', (r) => r.cap], val: ['ارزش معاملات', (r) => r.val], pe: ['P/E', (r) => r.pe], power: ['قدرت خریدار', (r) => r.buyer_power],
  // Complete scores first: a high preliminary number is not a better share.
  composite: ['امتیاز', (r) => (r.composite == null || r.stance === 'insufficient_data' ? null : r.composite + (r.preliminary ? 0 : 1000))],
  cheap: ['ارزان', (r) => lookRank(r, 'cheap')], rising: ['جلوتر از بازار', (r) => lookRank(r, 'rising')] };
function sortRows(rows, key, dir) {
  const get = COLS[key][1];
  return rows.slice().sort((a, b) => { const x = get(a), y = get(b); if (x == null) return y == null ? 0 : 1; if (y == null) return -1; return (typeof x === 'string' ? x.localeCompare(y, 'fa') : x - y) * dir; });
}
function rowsView(rows, { sort, onSort, onStar, funds } = {}) {
  const open = (r) => (e) => { if (!e.target.closest('a,button')) location.hash = link(r.symbol); };
  const id = (r) => h('a', { class: 'who', href: link(r.symbol) }, h('b', null, r.symbol), h('span', null, r.name));
  const head = (key) => { const active = sort?.key === key; return h('th', { scope: 'col', class: key === 'symbol' ? '' : 'num', 'aria-sort': active ? (sort.dir > 0 ? 'ascending' : 'descending') : null },
    onSort ? h('button', { type: 'button', on: { click: () => onSort(key) } }, COLS[key][0]) : COLS[key][0]); };
  const keys = Object.keys(COLS).filter((k) => !(funds && ['pe', 'composite'].includes(k)) && (!LOOK[k] || (!funds && sort?.key === k)));
  const cell = { symbol: id, price: (r) => n(price(r.price)), change_1d: (r) => move(r.change_1d), change_7d: (r) => (r.change_7d == null ? n(null, 'dim') : move(r.change_7d)), change_30d: (r) => (r.change_30d == null ? n(null, 'dim') : move(r.change_30d)),
    cap: (r) => q(big(r.cap)), val: (r) => q(big(r.val)), pe: (r) => h('span', { class: 'two' }, n(dec(r.pe)), r.sector_pe ? h('small', null, 'صنعت ', n(dec(r.sector_pe))) : null), power: (r) => n(r.buyer_power == null ? null : N2.format(r.buyer_power), r.buyer_power >= 1.2 ? 'up' : r.buyer_power <= 0.8 ? 'down' : ''), composite: scoreCell, cheap: lookCell('cheap'), rising: lookCell('rising') };
  return h('div', { class: 'rows' },
    h('div', { class: 'table-box' }, h('table', { class: 'grid' }, h('thead', null, h('tr', null, h('th', { class: 'c-star' }, h('span', { class: 'sr' }, 'واچ‌لیست')), keys.map(head), h('th', { class: 'c-spark' }, 'روند'))),
      h('tbody', null, rows.map((r) => h('tr', { on: { click: open(r) } }, h('td', { class: 'c-star' }, star(r.symbol, onStar)), keys.map((k) => h('td', { class: k === 'symbol' ? 'c-who' : 'num' }, cell[k](r))), h('td', { class: 'c-spark' }, spark(r.spark))))))),
    h('ul', { class: 'cards' }, rows.map((r) => h('li', { on: { click: open(r) } }, star(r.symbol, onStar), id(r), spark(r.spark) || h('span'), h('span', { class: 'end' }, n(price(r.price), 'strong'), move(r.change_1d)),
      funds ? null : h('span', { class: 'under' }, scoreCell(r), LOOK[sort?.key] ? h('span', { class: 'small' }, COLS[sort.key][0], ' ', lookCell(sort.key)(r)) : r.pe ? n(`P/E ${dec(r.pe)}`, 'dim small') : null)))));
}

// ---- Pages ---------------------------------------------------------------------------------------------
const view = $('view');
const busy = (text) => h('div', { class: 'wrap state', role: 'status' }, h('div', { class: 'pulse', 'aria-hidden': 'true' }, h('i'), h('i'), h('i'), h('i'), h('i'), h('i')), h('p', null, text));
const empty = (title, text, action) => h('div', { class: 'empty' }, print([null, null, null, null, null, null]), h('h2', null, title), h('p', null, text), action);
const pageHead = (title, text, extra) => h('div', { class: 'page-head' }, h('div', null, h('h1', null, title), text ? h('p', null, text) : null), extra);

async function home() {
  const [market, wide] = await Promise.all([getMarket(), getMeta().then((m) => (m.markets ? getMarkets() : null)).catch(() => null)]);
  const s = market.summary, tse = wide?.indices?.tse, indexMove = tse && num(tse.index) && num(tse.index_change) != null ? tse.index_change / (tse.index - tse.index_change) : null;
  const main = indexMove ?? null, moved = s.advancers + s.decliners + s.unchanged;
  const title = main == null ? `بازار در ${day(s.last_trade_date, 'long')}` : Math.abs(main) < 0.0005 ? 'شاخص کل تقریباً بی‌تغییر ماند' : `شاخص کل ${nf(2).format(Math.abs(main) * 100)}% ${main > 0 ? 'بالا رفت' : 'پایین آمد'}`;
  const net = num(s.net_individual), figures = [
    ['شاخص کل', n(int(tse?.index)), move(main)],
    ['شاخص هم‌وزن', n(int(tse?.index_equalWeight)), tse && num(tse.index_equalWeight) ? move(tse.index_equalWeight_change / (tse.index_equalWeight - tse.index_equalWeight_change)) : null],
    ['معاملات سهام', q(big(s.stock_value, true))], ['ارزش بازار سهام', q(big(s.market_cap, true))],
    [net >= 0 ? 'ورود پول حقیقی' : 'خروج پول حقیقی', q(big(Math.abs(net), true), tone(net))]].filter(([label, x]) => x.textContent !== '–' && !(label.includes('حقیقی') && !net));
  let tab = 'up';
  const TABS = { up: 'بیشترین رشد', down: 'بیشترین افت', val: 'پرمعامله', inflow: 'ورود پول', outflow: 'خروج پول' };
  const movers = h('div'), traded = market.stocks.filter((r) => r.val > 1e10);
  const pick = { up: () => sortRows(traded, 'change_1d', -1), down: () => sortRows(traded, 'change_1d', 1), val: () => sortRows(traded, 'val', -1),
    inflow: () => traded.filter((r) => r.net > 0).sort((a, b) => b.net - a.net), outflow: () => traded.filter((r) => r.net < 0).sort((a, b) => a.net - b.net) };
  const drawMovers = () => fill(movers, segment('فهرست', TABS, tab, (k) => { tab = k; drawMovers(); }),
    h('ol', { class: 'ranks' }, pick[tab]().slice(0, 8).map((r) => h('li', null, h('a', { href: link(r.symbol) }, h('span', { class: 'who' }, h('b', null, r.symbol), h('span', null, r.name)), spark(r.spark) || h('span'),
      h('span', { class: 'end' }, tab === 'val' ? q(big(r.val), 'strong') : tab.endsWith('flow') ? q(big(r.net), `strong ${tone(r.net)}`) : n(price(r.price), 'strong'), move(r.change_1d)))))));
  drawMovers();
  const best = market.stocks.filter(complete).sort((a, b) => b.composite - a.composite).slice(0, 7);
  fill(view, 
    h('section', { class: 'hero' }, h('div', { class: 'wrap' },
      h('div', { class: 'hero-head' }, h('div', null, h('h1', null, title), h('p', null, `آخرین روز معاملاتی، ${day(s.last_trade_date, 'week')} ${day(s.last_trade_date)}`)),
        h('div', { class: 'breadth' }, h('div', { class: 'breadth-bar', 'aria-hidden': 'true' }, h('i', { class: 'up', style: { flexGrow: s.advancers } }), h('i', { class: 'flat', style: { flexGrow: s.unchanged } }), h('i', { class: 'down', style: { flexGrow: s.decliners } })),
          h('p', null, h('span', null, n(s.advancers), ' سهم مثبت'), h('span', null, n(s.decliners), ' سهم منفی'), moved && s.at_limit_up != null ? h('span', { class: 'wide-only' }, n(s.at_limit_up), ' سهم در سقف مجاز') : null))),
      h('dl', { class: 'figures' }, figures.map(([k, ...x]) => h('div', null, h('dt', null, k), h('dd', null, x)))), marketMap(market))),
    h('div', { class: 'wrap split' },
      section('چه چیزی تکان خورد', null, movers),
      section('بالاترین امتیازها', h('a', { href: '#/screen?view=complete' }, 'همه'), h('p', { class: 'lead' }, `فقط ${s.full_scores ?? best.length} سهمی که داده‌ی کافی دارند. هر ستون یک معیار است و جای خالی یعنی هنوز داده‌ای نیست.`),
        h('ol', { class: 'ranks tops' }, best.map((r) => h('li', null, h('a', { href: link(r.symbol) }, h('span', { class: 'who' }, h('b', null, r.symbol), h('span', null, r.name)), print(r.dims), n(Math.round(r.composite), 'top-n'))))),
        h('div', { class: 'key' }, print([100, 80, 60, 85, 45, 70], 'large'), h('p', null, 'ستون‌ها از چپ به راست: ', DIMS.map((d) => d[1]).join('، '))))),
    wide?.codal?.rows?.length ? h('div', { class: 'wrap' }, section('تازه‌های کدال', h('a', { href: '#/codal' }, 'همه'), h('ul', { class: 'feed' }, wide.codal.rows.slice(0, 6).map((a) => notice(a, true))))) : '');
}

const VIEWS = {
  all: ['همه', 'همه‌ی نمادها، از بزرگ‌ترین ارزش بازار.', () => true, 'cap', -1],
  complete: ['امتیاز کامل', 'سهم‌هایی که برای امتیازشان داده‌ی کافی داریم.', complete, 'composite', -1],
  cheap: ['ارزان‌تر از صنعت', 'P/E دست‌کم 30% کمتر از میانه‌ی صنعت خودش. شرکت‌های سرمایه‌گذاری حذف شده‌اند.', (r) => r.pe > 0 && r.sector_pe && r.pe <= r.sector_pe * 0.7 && !/سرمایه.?گذاری|چند رشته/.test(r.sector), 'pe', 1],
  inflow: ['ورود پول حقیقی', 'حقیقی‌ها خالص خریدار بوده‌اند و سرانه‌ی خریدشان دست‌کم 1.2 برابر فروش است.', (r) => r.net > 0 && r.buyer_power >= 1.2, 'power', -1],
  rising: ['روند صعودی', 'هم در هفته و هم در روز بالا رفته‌اند.', (r) => r.change_7d > 0.05 && r.change_1d > 0, 'change_7d', -1],
  low: ['نزدیک کف سال', 'در یک‌چهارم پایین بازه‌ی قیمت یک‌ساله. فقط برای نمادهایی که بازه‌شان را داریم.', (r) => r.place != null && r.place <= 0.25, 'change_30d', -1],
  top: ['سقف مجاز', 'آخرین معامله در بیشترین قیمت مجاز روز بوده است.', (r) => r.at_limit === 'up', 'val', -1],
  bottom: ['کف مجاز', 'آخرین معامله در کمترین قیمت مجاز روز بوده است.', (r) => r.at_limit === 'down', 'val', -1] };
async function screen(params) {
  const market = await getMarket();
  const f = { view: VIEWS[params.get('view')] ? params.get('view') : 'all', kind: KIND[params.get('kind')] ? params.get('kind') : 'stock', fund: params.get('fund') || '', sector: params.get('sector') || '', pe: params.get('pe') || '', size: params.get('size') || '' };
  let sort = { key: VIEWS[f.view][3], dir: VIEWS[f.view][4] }, shown = 40, open = false; // open: the phone's filter drawer
  const out = h('div'), bar = h('div', { class: 'filters' }), chips = h('div', { class: 'chips scroll' }), note = h('p', { class: 'lead' });
  const PE = { '': 'هر P/E', 5: 'زیر 5', 10: 'زیر 10', 20: 'زیر 20' }, SIZE = { '': 'هر اندازه', big: 'بزرگ (بالای 100 همت)', mid: 'متوسط (10 تا 100 همت)', small: 'کوچک (زیر 10 همت)' };
  const inSize = (r) => !f.size || (f.size === 'big' ? r.cap >= 1e15 : f.size === 'mid' ? r.cap >= 1e14 && r.cap < 1e15 : r.cap < 1e14);
  const select = (label, options, key) => h('label', { class: 'pick' }, h('span', null, label), h('select', { on: { change: (e) => { f[key] = e.target.value; shown = 40; draw(); } } }, Object.entries(options).map(([k, text]) => h('option', { value: k, selected: k === f[key] }, text))));
  const draw = () => {
    const stock = f.kind === 'stock';
    const base = market.rows.filter((r) => r.instrument_type === f.kind);
    const rows = sortRows(base.filter((r) => (!stock || VIEWS[f.view][2](r)) && (!f.sector || !stock || r.sector === f.sector) && (!stock || !f.pe || (r.pe > 0 && r.pe < Number(f.pe))) && (f.kind !== 'fund' || !f.fund || r.fund_type === f.fund) && inSize(r)), sort.key, sort.dir);
    const active = Object.entries(f).filter(([k, x]) => x && !(k === 'kind' && x === 'stock') && !(k === 'view' && x === 'all') && !(k === 'fund' && f.kind !== 'fund'));
    history.replaceState(null, '', `#/screen${active.length ? '?' + new URLSearchParams(active) : ''}`);
    const chosen = ['sector', 'pe', 'fund', 'size'].filter((k) => active.some((x) => x[0] === k)).length; bar.classList.toggle('open', open);
    const kinds = Object.fromEntries(Object.entries(KIND).filter(([k]) => market.rows.some((r) => r.instrument_type === k)));
    const sectors = [...new Set(market.stocks.map((r) => r.sector))].sort((a, b) => a.localeCompare(b, 'fa'));
    chips.hidden = !stock; note.hidden = !stock;
    fill(chips, ...Object.entries(VIEWS).map(([k, x]) => h('button', { type: 'button', 'aria-pressed': String(k === f.view), on: { click: () => { f.view = k; sort = { key: x[3], dir: x[4] }; shown = 40; draw(); } } }, x[0])));
    note.textContent = VIEWS[f.view][1];
    fill(bar, segment('نوع نماد', kinds, f.kind, (k) => { f.kind = k; sort = { key: 'cap', dir: -1 }; shown = 40; draw(); }),
      h('button', { type: 'button', class: 'btn phone-only', 'aria-expanded': String(open), on: { click: () => { open = !open; draw(); } } }, icon('filter'), 'فیلتر', chosen ? n(chosen) : null),
      stock ? select('صنعت', Object.fromEntries([['', 'همه‌ی صنعت‌ها'], ...sectors.map((x) => [x, x])]), 'sector') : null, stock ? select('P/E', PE, 'pe') : null,
      f.kind === 'fund' ? select('نوع صندوق', { '': 'همه‌ی صندوق‌ها', ...FUND }, 'fund') : null, select('اندازه', SIZE, 'size'),
      h('label', { class: 'pick' }, h('span', null, 'مرتب بر اساس'), h('select', { on: { change: (e) => { sort = { key: e.target.value, dir: e.target.value === 'symbol' || e.target.value === 'pe' ? 1 : -1 }; draw(); } } }, Object.entries(COLS).filter(([k]) => stock || !(LOOK[k] || ['pe', 'composite'].includes(k))).map(([k, x]) => h('option', { value: k, selected: k === sort.key }, x[0])))));
    fill(out, h('div', { class: 'result-line' }, h('p', { role: 'status' }, n(int(rows.length)), ` ${KIND[f.kind] === 'سهام' ? 'سهم' : 'نماد'}`), active.length ? h('button', { type: 'button', class: 'text-btn', on: { click: () => { Object.assign(f, { view: 'all', kind: 'stock', fund: '', sector: '', pe: '', size: '' }); sort = { key: 'cap', dir: -1 }; draw(); } } }, 'پاک کردن فیلترها') : null),
      rows.length ? rowsView(rows.slice(0, shown), { sort, funds: !stock, onSort: (key) => { sort = { key, dir: sort.key === key ? -sort.dir : key === 'symbol' || key === 'pe' ? 1 : -1 }; draw(); } })
        : empty('نمادی با این شرط‌ها نیست', 'یکی از فیلترها را بازتر کن.'),
      rows.length > shown ? h('button', { type: 'button', class: 'btn wide', on: { click: () => { shown += 40; draw(); } } }, 'نمایش 40 نماد دیگر') : '');
  };
  draw();
  fill(view, h('div', { class: 'wrap' }, pageHead('غربالگر', 'یک نگاه آماده انتخاب کن یا خودت فیلتر بگذار.'), chips, note, bar, out));
}

async function watch() {
  const market = await getMarket();
  const draw = () => {
    const list = lists.current(), rows = list.items.map((s) => market.by.get(s)).filter(Boolean), known = rows.filter((r) => r.change_1d != null);
    const tools = h('div', { class: 'list-tools' });
    const idle = () => fill(tools, h('button', { type: 'button', class: 'text-btn', on: { click: () => fill(tools, nameForm('ذخیره‌ی نام', list.name, (name) => { list.name = name; lists.store(); draw(); })) } }, 'تغییر نام'),
      lists.data.all.length > 1 ? h('button', { type: 'button', class: 'text-btn', on: { click: () => { const before = JSON.stringify(lists.data); lists.remove(list.id); draw(); toast(`«${list.name}» حذف شد`, ['برگردان', () => { lists.data = JSON.parse(before); lists.store(); draw(); }]); } } }, 'حذف لیست') : null);
    idle();
    const tabs = h('div', { class: 'chips scroll' }, lists.data.all.map((l) => h('button', { type: 'button', 'aria-pressed': String(l.id === list.id), on: { click: () => { lists.data.active = l.id; lists.store(); draw(); } } }, l.name, ' ', n(l.items.length))),
      h('button', { type: 'button', class: 'add', on: { click: (e) => e.currentTarget.replaceWith(nameForm('ساختن لیست', '', (name) => { lists.create(name); draw(); })) } }, icon('plus'), 'لیست تازه'));
    const average = known.length ? known.reduce((s, r) => s + r.change_1d, 0) / known.length : null;
    const suggest = sortRows(market.stocks, 'val', -1).slice(0, 6);
    fill(view, h('div', { class: 'wrap' }, pageHead('واچ‌لیست', 'لیست‌ها فعلاً فقط روی همین دستگاه می‌مانند.', rows.length ? h('button', { type: 'button', class: 'btn', 'data-open': 'search' }, icon('plus'), 'افزودن نماد') : null), tabs,
      rows.length ? [h('div', { class: 'result-line' }, h('p', null, 'میانگین تغییر روز ', move(average), '، ', n(known.filter((r) => r.change_1d > 0).length), ' نماد مثبت'), tools), rowsView(rows, { onStar: draw })]
        : [h('div', { class: 'result-line' }, h('span'), tools), empty('این لیست هنوز خالی است', 'با جست‌وجو یا ستاره‌ی کنار هر نماد، سهم‌هایی را که دنبال می‌کنی اینجا بیاور.', h('div', { class: 'suggest' }, h('button', { type: 'button', class: 'btn main', 'data-open': 'search' }, icon('search'), 'پیدا کردن نماد'),
          h('div', { class: 'chips' }, suggest.map((r) => h('button', { type: 'button', class: 'add', on: { click: () => { lists.toggle(list.id, r.symbol); draw(); } } }, icon('plus'), r.symbol)))))]));
  };
  draw(); view.redraw = draw;
}

// ---- Dossier ------------------------------------------------------------------------------------------
let chartKind = 'line', chartDays = 365;
const extra = load('v4i-indicators', { m20: false, m50: false, rsi: false });
const average = (values, size) => values.map((_, i) => (i + 1 < size ? null : values.slice(i + 1 - size, i + 1).reduce((a, b) => a + b, 0) / size));
function strength(values, size = 14) { // Wilder's RSI
  let up = 0, down = 0;
  return values.map((x, i) => { if (!i) return null; const d = x - values[i - 1], g = Math.max(d, 0), l = Math.max(-d, 0);
    if (i <= size) { up += g / size; down += l / size; if (i < size) return null; } else { up = (up * (size - 1) + g) / size; down = (down * (size - 1) + l) / size; }
    return down === 0 ? (up === 0 ? 50 : 100) : 100 - 100 / (1 + up / down); });
}
function priceChart(points) {
  const box = h('div', { class: 'chart' }), info = h('p', { class: 'chart-info', role: 'status' }), tools = h('div', { class: 'chart-tools' });
  const age = (d) => (Date.parse(points.at(-1).d) - Date.parse(d)) / 864e5;
  const spans = Object.fromEntries([['31', '1 ماه'], ['92', '3 ماه'], ['183', '6 ماه'], ['365', '1 سال']].filter(([d], i, a) => i === 0 || age(points[0].d) > Number(a[i - 1][0])));
  const candles = points.filter((p) => p.o && p.h && p.l).length > points.length / 2, closes = points.map((p) => +p.c);
  const lines = { m20: average(closes, 20), m50: average(closes, 50), rsi: strength(closes) }, where = new Map(points.map((p, i) => [p.d, i]));
  const NAMES = { m20: 'میانگین 20', m50: 'میانگین 50', rsi: 'RSI' }, can = Object.keys(NAMES).filter((k) => lines[k].filter((x) => x != null).length > 1);
  let width = 0;
  const draw = (w) => {
    width = w || width; if (!width) return;
    const rsi = extra.rsi && can.includes('rsi') ? 74 : 0, height = (width < 520 ? 270 : 340) + rsi, recent = points.filter((p) => age(p.d) <= chartDays), data = (recent.length > 1 ? recent : points.slice(-2)).map((p) => ({ d: p.d, c: +p.c, o: +(p.o ?? p.c), h: +(p.h ?? p.c), l: +(p.l ?? p.c), v: +(p.v ?? 0) }));
    const candle = chartKind === 'candle' && candles, right = 58, plot = width - right, volume = 46, base = height - rsi, floor = base - volume - 24;
    const lo = Math.min(...data.map((p) => (candle ? p.l : p.c))), hi = Math.max(...data.map((p) => (candle ? p.h : p.c))), pad = (hi - lo) * 0.06 || hi * 0.02;
    const y = (x) => 8 + (1 - (x - lo + pad) / (hi - lo + 2 * pad)) * (floor - 8), step = plot / data.length, x = (i) => step * (i + 0.5), top = Math.max(...data.map((p) => p.v)) || 1;
    const trend = tone(data.at(-1).c - data[0].c), marks = [];
    const ticks = 4; for (let i = 0; i <= ticks; i++) { const value = lo + ((hi - lo) * i) / ticks; marks.push(v('line', { class: 'rule', x1: 0, x2: plot, y1: y(value), y2: y(value) }), v('text', { x: plot + 8, y: y(value) + 4 }, price(value))); }
    const wide = Math.min(4, Math.max(2, Math.floor(plot / 120)));
    for (let i = 0; i < wide; i++) { const at = Math.round((i * (data.length - 1)) / (wide - 1)); marks.push(v('text', { x: x(at), y: base - 5, 'text-anchor': i === 0 ? 'end' : i === wide - 1 ? 'start' : 'middle', direction: 'rtl', class: 'when' }, day(data[at].d, Date.parse(data.at(-1).d) - Date.parse(data[0].d) > 1.6e10 ? 'month' : 'long'))); }
    data.forEach((p, i) => { if (p.v) marks.push(v('rect', { class: `vol ${tone(p.c - (data[i - 1]?.c ?? p.o))}`, x: x(i) - Math.max(0.5, step * 0.35), width: Math.max(1, step * 0.7), y: base - 22 - (p.v / top) * volume, height: (p.v / top) * volume })); });
    if (candle) data.forEach((p, i) => { const c = tone(p.c - p.o) === 'flat' ? 'up' : tone(p.c - p.o); marks.push(v('line', { class: `wick ${c}`, x1: x(i), x2: x(i), y1: y(p.h), y2: y(p.l) }), v('rect', { class: `body ${c}`, x: x(i) - Math.max(0.6, step * 0.34), width: Math.max(1.2, step * 0.68), y: Math.min(y(p.o), y(p.c)), height: Math.max(1, Math.abs(y(p.o) - y(p.c))) })); });
    else { const path = data.map((p, i) => `${x(i).toFixed(1)},${y(p.c).toFixed(1)}`).join(' '); marks.push(v('polygon', { class: `area ${trend}`, points: `${x(0)},${floor} ${path} ${x(data.length - 1)},${floor}` }), v('polyline', { class: `path ${trend}`, points: path })); }
    const trace = (k, at) => data.map((p, i) => [i, lines[k][where.get(p.d)]]).filter(([, value]) => value != null).map(([i, value]) => `${x(i).toFixed(1)},${at(value).toFixed(1)}`).join(' ');
    for (const k of ['m20', 'm50']) if (extra[k] && can.includes(k)) marks.push(v('g', { class: 'clip' }, v('polyline', { class: `path ${k}`, points: trace(k, (value) => Math.min(floor, Math.max(0, y(value)))) })));
    if (rsi) { const z = (value) => base + 8 + (1 - value / 100) * (rsi - 14); marks.push([30, 70].flatMap((value) => [v('line', { class: 'rule dash', x1: 0, x2: plot, y1: z(value), y2: z(value) }), v('text', { x: plot + 8, y: z(value) + 4 }, String(value))]), v('text', { x: 4, y: base + 14 }, 'RSI 14'), v('polyline', { class: 'path rsi', points: trace('rsi', z) })); }
    const cross = v('g', { class: 'cross', visibility: 'hidden' }, v('line', { y1: 0, y2: base - 22 }), v('circle', { r: 4 }));
    const svg = v('svg', { width, height, viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': `نمودار قیمت ${data.length} روز، تغییر ${pct(data.at(-1).c / data[0].c - 1)}` }, marks, cross);
    const say = (i) => { const p = data[i], from = i == null ? data[0] : data[i - 1];
      if (i == null) fill(info, h('span', null, `${data.length} روز، از ${day(data[0].d, 'full')}`), move(data.at(-1).c / from.c - 1), h('span', null, 'کمترین ', n(price(lo))), h('span', null, 'بیشترین ', n(price(hi))));
      else fill(info, h('span', null, day(p.d, 'full')), n(price(p.c), 'strong'), from ? move(p.c / from.c - 1) : '', p.v ? h('span', null, 'حجم ', q(count(p.v))) : '', can.filter((k) => extra[k]).map((k) => { const value = lines[k][where.get(p.d)]; return value == null ? null : h('span', null, `${NAMES[k]} `, n(k === 'rsi' ? N0.format(value) : price(value))); })); };
    const at = (e) => { const i = Math.max(0, Math.min(data.length - 1, Math.floor((e.clientX - svg.getBoundingClientRect().left) / step))); cross.setAttribute('visibility', 'visible');
      cross.firstChild.setAttribute('x1', x(i)); cross.firstChild.setAttribute('x2', x(i)); cross.lastChild.setAttribute('cx', x(i)); cross.lastChild.setAttribute('cy', y(data[i].c)); say(i); };
    svg.addEventListener('pointermove', at); svg.addEventListener('pointerdown', at); svg.addEventListener('pointerleave', () => { cross.setAttribute('visibility', 'hidden'); say(null); });
    fill(box, svg); say(null);
    fill(tools, ...[Object.keys(spans).length > 1 ? segment('بازه', spans, String(Object.keys(spans).includes(String(chartDays)) ? chartDays : Object.keys(spans).at(-1)), (k) => { chartDays = Number(k); draw(); }) : h('span'),
      candles ? h('div', { class: 'segment icons', role: 'group', 'aria-label': 'شکل نمودار' }, [['line', 'خطی'], ['candle', 'شمعی']].map(([k, label]) => h('button', { type: 'button', 'aria-label': label, 'aria-pressed': String(k === chartKind), on: { click: () => { chartKind = k; draw(); } } }, icon(k)))) : '']);
  };
  if (points.length < 2) return h('p', { class: 'lead' }, 'برای نمودار دست‌کم دو روز معامله لازم است.');
  observe(box, draw);
  const toggles = can.length ? h('div', { class: 'indicators', role: 'group', 'aria-label': 'اندیکاتورها' }, can.map((k) => h('button', { type: 'button', class: k, 'aria-pressed': String(!!extra[k]), on: { click: (e) => { extra[k] = !extra[k]; save('v4i-indicators', extra); e.currentTarget.setAttribute('aria-pressed', String(extra[k])); draw(); } } }, h('i', { 'aria-hidden': 'true' }), NAMES[k]))) : null;
  return h('div', null, h('div', { class: 'chart-head' }, info, tools), box, toggles);
}
function flowChart(days) {
  const peak = Math.max(...days.map((d) => Math.abs(d.n))) || 1;
  return h('div', { class: 'flow', role: 'img', 'aria-label': `خالص خرید حقیقی در ${days.length} روز اخیر` }, days.map((d) => h('span', { title: `${day(d.d)}، ${count(d.n)} سهم` }, h('i', { class: tone(d.n), style: { height: `${(Math.abs(d.n) / peak) * 50}%`, [d.n >= 0 ? 'bottom' : 'top']: '50%' } }))));
}
const CODAL_TAGS = [['افزایش سرمایه', 'افزایش سرمایه'], ['مجمع', 'مجمع'], ['فعالیت ماهانه', 'گزارش ماهانه'], ['صورت‌های مالی', 'صورت مالی'], ['صورتهای مالی', 'صورت مالی'], ['اطلاعات و صورت', 'صورت مالی'], ['توقف', 'توقف نماد'], ['شفاف', 'شفاف‌سازی'], ['سود', 'سود']];
const tagOf = (a) => CODAL_TAGS.find(([word]) => norm(a.title).includes(norm(word)))?.[1] || null;
function notice(a, withSymbol) {
  const title = clean(a.title), safe = typeof a.link === 'string' && /^https:\/\/(www\.)?codal\.ir\//.test(a.link), tag = tagOf(a), [y, m, d] = String(a.date_send || '').split('-').map(Number);
  const months = ['فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور', 'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند'];
  return h('li', null, h('div', null, withSymbol ? h('a', { class: 'sym', href: link(clean(a.l18)) }, clean(a.l18)) : null, tag ? h('span', { class: `tag${tag === 'افزایش سرمایه' || tag === 'توقف نماد' ? ' alert' : ''}` }, tag) : null, h('time', null, y ? `${d} ${months[m - 1]}، ${(a.time_send || '').slice(0, 5)}` : '')),
    safe ? h('a', { class: 'title', href: a.link, target: '_blank', rel: 'noopener noreferrer' }, title) : h('span', { class: 'title' }, title));
}
const facts = (pairs) => h('dl', { class: 'facts' }, pairs.filter(([, x]) => x != null && x !== '' && x !== false).map(([k, x, note]) => h('div', null, h('dt', null, k), h('dd', null, x instanceof Node ? x : q(x), note ? h('small', null, note) : null))));

async function dossier(symbol) {
  const [market, d, gold, chainsOf] = await Promise.all([getMarket(), getDossier(symbol), getMeta().then((m) => (STATIC && m.markets ? getMore('gold') : null)).catch(() => null), getMeta().then((m) => (STATIC && m.markets ? getMore('options') : null)).catch(() => null)]);
  if (!d) { fill(view, h('div', { class: 'wrap' }, empty(`نمادی با نام «${symbol}» پیدا نشد`, 'شاید املای دیگری دارد. در جست‌وجو بخشی از نام شرکت را بنویس.', h('button', { type: 'button', class: 'btn main', 'data-open': 'search' }, icon('search'), 'جست‌وجو')))); return; }
  const id = d.identity, sym = clean(id.symbol), r = market.by.get(sym) || {}, s = d.score, quote = d.quote || {}, stock = (r.instrument_type || 'stock') === 'stock';
  const now = num(d.prices?.last?.close), diff = r.change_1d != null && now ? now - now / (1 + r.change_1d) : null, lo = num(r.low_1y), hi = num(r.high_1y);
  const fact = (k) => num(d.fundamentals?.[k]?.value);
  const peers = stock && r.sector ? market.stocks.filter((x) => x.sector === r.sector && x.symbol !== sym).slice(0, 6) : [];
  document.title = `${sym} | V4 Invest`;
  const alerts = (d.codal || []).filter((a) => ['افزایش سرمایه', 'توقف نماد'].includes(tagOf(a))).slice(0, 1);

  const worth = gold?.nav?.[norm(sym)], chain = chainsOf?.rows.find((x) => norm(x.base) === norm(sym));
  let scorePanel = null;
  if (s && stock) {
    const known = DIMS.filter(([k]) => s.dimensions[k].score != null), missing = DIMS.filter(([k]) => s.dimensions[k].score == null), words = s.reasons.map(reason).filter(Boolean);
    const looks = s.composite == null || s.stance === 'insufficient_data' ? [] : Object.keys(LOOK).map((k) => [k, look(k, DIMS.map(([x]) => s.dimensions[x].score))]).filter(([, x]) => x != null);
    const line = (list, good) => list.map((t) => { const k = t.slice(0, t.lastIndexOf(' ')), m = s.metrics[k]; if (!METRIC[k]) return null;
      const part = Math.min(99, Math.round(good ? m.score : 100 - m.score)), who = m.method.endsWith('in sector') ? 'هم‌صنعتی‌ها' : 'سهم‌ها';
      return h('li', null, METRIC[k][0], ' ', q(METRIC[k][1](m.value)), m.method.startsWith('percentile') ? h('small', null, good ? 'بهتر از ' : 'ضعیف‌تر از ', n(`${part}%`), ` ${who}`) : null); });
    const verdict = s.composite == null ? 'داده برای امتیاز کم است' : s.preliminary ? 'امتیاز اولیه' : STANCE[s.stance] || 'داده برای امتیاز کم است';
    scorePanel = h('section', { class: 'panel score-panel' },
      h('h2', null, 'امتیاز V4'),
      h('div', { class: 'verdict' }, n(s.composite == null || s.stance === 'insufficient_data' ? '–' : Math.round(s.composite), 'huge'), h('div', null, h('b', { class: s.preliminary ? 'early' : s.stance }, verdict), h('p', null, s.preliminary || s.stance === 'insufficient_data' ? `فقط ${known.length} معیار از ${DIMS.length} داده دارد. فعلاً مبنای تصمیم نیست.` : 'از 100، در مقایسه با بقیه‌ی سهم‌ها. از 65 به بالا قوی و از 35 به پایین ضعیف است.'))),
      looks.length ? h('div', { class: 'looks' }, looks.map(([k, x]) => h('div', null, h('h3', null, LOOK[k]), h('p', { class: 'look-n' }, h('b', null, than(x, 'بله', 'تا حدی', 'نه')), n(Math.round(x))), h('p', null, lookText(k, s))))) : null,
      h('h3', { class: 'dims-title' }, 'شش معیار'),
      h('ul', { class: 'dims' }, DIMS.map(([k, name]) => { const x = s.dimensions[k].score; return h('li', { class: x == null ? 'none' : '', title: DIM_NOTE[k] }, h('span', null, name), h('div', { class: 'track', role: 'meter', 'aria-label': name, 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': x ?? 0, 'aria-valuetext': x == null ? 'بدون داده' : String(Math.round(x)) }, h('i', { style: { width: `${x ?? 0}%` } })), x == null ? h('span', { class: 'dim small' }, 'بدون داده') : n(Math.round(x))); })),
      s.strengths.length || s.weaknesses.length ? h('div', { class: 'why' }, s.strengths.length ? h('div', null, h('h3', { class: 'up' }, 'نقطه‌های قوت'), h('ul', null, line(s.strengths, true))) : null, s.weaknesses.length ? h('div', null, h('h3', { class: 'down' }, 'نقطه‌های ضعف'), h('ul', null, line(s.weaknesses, false))) : null) : null,
      h('details', null, h('summary', null, 'این امتیاز روی چه داده‌ای است؟'), h('ul', { class: 'notes' }, h('li', null, 'اطمینان داده ', n(`${s.confidence}%`), missing.length ? `؛ جای ${missing.map((x) => x[1]).join('، ')} خالی است.` : '.'), words.map((w) => h('li', null, w))),
        h('table', { class: 'mini' }, h('thead', null, h('tr', null, h('th', null, 'معیار'), h('th', { class: 'num' }, 'مقدار'), h('th', { class: 'num' }, 'امتیاز'))), h('tbody', null, Object.entries(s.metrics).map(([k, m]) => (METRIC[k] ? h('tr', null, h('td', null, METRIC[k][0]), h('td', { class: 'num' }, q(METRIC[k][1](m.value))), h('td', { class: 'num' }, n(Math.round(m.score)))) : null))))));
  }
  const flow = d.flow_days || [], holders = (d.holders?.holders || []).filter((x) => num(x.percent)), options = d.options || [], physical = d.ime_physical || [], codal = d.codal || [], boards = (d.boards || []).filter((b) => num(b.price) > 1);
  const panel = (title, ...body) => h('section', { class: 'panel' }, h('h2', null, title), body);
  fill(view, h('div', { class: 'wrap dossier' },
    h('header', { class: 'd-head' },
      h('div', { class: 'd-id' }, h('h1', null, sym), h('p', null, clean(id.name)), h('p', { class: 'd-tags' }, stock && r.sector ? h('a', { class: 'tag', href: `#/screen?sector=${encodeURIComponent(r.sector)}` }, r.sector) : h('span', { class: 'tag' }, `${KIND[r.instrument_type] || 'نماد'}${r.fund_type ? ' ' + FUND[r.fund_type] : ''}`), r.rank && stock ? h('span', { class: 'tag' }, 'رتبه‌ی ', n(r.rank), ' در ارزش بازار') : null, limitTag(r))),
      h('div', { class: 'd-price' }, now ? [h('p', { class: 'd-now' }, n(price(now)), h('small', null, unitName())), h('p', null, move(r.change_1d, 'pill'), diff ? h('span', { class: 'dim' }, n(`${diff > 0 ? '+' : '−'}${price(Math.abs(diff))}`), ' نسبت به روز قبل') : null), h('p', { class: 'dim small' }, `قیمت پایانی ${day(d.prices.last.trade_date, 'full')}`)] : h('p', null, 'هنوز معامله‌ای ثبت نشده است.')),
      h('div', { class: 'd-actions' }, h('button', { type: 'button', class: 'btn', 'aria-pressed': String(lists.has(sym)), on: { click: (e) => { const b = e.currentTarget; openLists(sym, () => b.setAttribute('aria-pressed', String(lists.has(sym)))); } } }, icon('star'), 'واچ‌لیست'),
        stock ? h('a', { class: 'btn', href: `#/compare?s=${encodeURIComponent([sym, ...peers.slice(0, 1).map((x) => x.symbol)].join(','))}` }, icon('compare'), 'مقایسه') : null,
        /^tse:\d+$/.test(d.instrument_id) ? h('a', { class: 'btn', href: `https://www.tsetmc.com/instInfo/${d.instrument_id.slice(4)}`, target: '_blank', rel: 'noopener noreferrer' }, icon('out'), 'TSETMC') : null)),
    alerts.length ? h('div', { class: 'notice' }, h('b', null, tagOf(alerts[0])), h('ul', { class: 'feed' }, notice(alerts[0]))) : '',
    h('div', { class: 'd-grid' },
      h('div', { class: 'd-main' }, h('section', { class: 'panel chart-panel' }, h('h2', { class: 'sr' }, 'نمودار قیمت'), priceChart(d.chart || []),
        lo && hi > lo && now ? h('div', { class: 'range' }, h('div', { class: 'range-bar' }, h('i', { style: { left: `${Math.min(100, Math.max(0, ((now - lo) / (hi - lo)) * 100))}%` } })), h('p', null, h('span', null, 'سقف سال ', n(price(hi))), h('span', null, 'کف سال ', n(price(lo))))) : null),
      worth ? panel('ارزش خالص دارایی (NAV)', facts([['NAV ابطال', price(worth.nav), `${day(worth.day)}، ساعت ${worth.time}`], ['قیمت همان لحظه', price(worth.price)], ['حباب', bubbleBar(worth.bubble), 'قیمت نسبت به NAV ابطال']]), worth.history.length > 2 ? lineChart([{ name: 'حباب', cls: 'main', points: worth.history }], { format: (x) => pct(x, 1), height: 180, label: 'روند حباب' }) : null) : null,
      panel('اعداد کلیدی', facts([['ارزش بازار', big(r.cap ?? num(quote.market_value), true)], ['ارزش معاملات روز', big(r.val, true)], ['حجم روز', count(r.volume)], ['P/E', dec(r.pe), r.sector_pe ? `میانه‌ی صنعت ${dec(r.sector_pe)}` : null], ['سود هر سهم (EPS)', stock && price(r.eps), 'سود چهار فصل اخیر تقسیم بر تعداد سهام امروز'],
        ['P/S', dec(quote.price_to_sales)], ['سهام شناور', num(quote.free_float_pct) ? `${dec(quote.free_float_pct)}%` : null], ['تعداد سهام', count(quote.shares)], ['هفته', r.change_7d == null ? null : move(r.change_7d)], ['ماه', r.change_30d == null ? null : move(r.change_30d)],
        ...['revenue', 'net_income', 'total_equity', 'operating_cash_flow'].map((k) => [FACT[k], big(fact(k), true)]), ['سود نقدی هر سهم', price(fact('dps'))]])),
      flow.length ? panel('پول حقیقی', facts([['قدرت خریدار در روز', r.buyer_power == null ? null : n(N2.format(r.buyer_power), r.buyer_power >= 1 ? 'up' : 'down'), 'سرانه‌ی خرید به سرانه‌ی فروش'], ['خالص خرید روز', r.net == null ? null : q(big(r.net, true), tone(r.net)), 'تقریبی، با قیمت پایانی']]), flow.length > 2 ? [flowChart(flow), h('p', { class: 'dim small axis' }, h('span', null, day(flow.at(-1).d)), h('span', null, `خالص خرید حقیقی، ${flow.length} روز`), h('span', null, day(flow[0].d)))] : null) : null,
      codal.length ? panel('اطلاعیه‌های کدال', h('ul', { class: 'feed' }, codal.slice(0, 8).map((a) => notice(a)))) : null,
      options.length ? panel('اختیار معامله', chain ? h('p', null, h('a', { class: 'text-btn', href: `#/options/${encodeURIComponent(sym)}` }, `زنجیره‌ی کامل، ${chain.calls + chain.puts} قرارداد`)) : null, h('div', { class: 'table-box' }, h('table', { class: 'mini' }, h('thead', null, h('tr', null, ['قرارداد', 'نوع', 'قیمت اعمال', 'روز تا سررسید', 'قیمت', 'موقعیت باز'].map((t, i) => h('th', { class: i > 1 ? 'num' : '' }, t)))), h('tbody', null, options.slice(0, 12).map((o) => h('tr', null, h('td', null, clean(o.l18)), h('td', null, o.type === 'call' ? 'خرید' : 'فروش'), [price(o.price_strike), int(o.day_remain), price(o.pc), int(o.interest_open)].map((x) => h('td', { class: 'num' }, n(x))))))))) : null,
      physical.length ? panel('فروش در بورس کالا', h('div', { class: 'table-box' }, h('table', { class: 'mini' }, h('thead', null, h('tr', null, h('th', null, 'کالا'), h('th', { class: 'num' }, 'حجم'), h('th', { class: 'num' }, 'ارزش'))), h('tbody', null, physical.map((p) => h('tr', null, h('td', null, clean(p.l30)), h('td', { class: 'num' }, q(`${int(p.volume_contract) ?? '–'} ${clean(p.unit)}`)), h('td', { class: 'num' }, q(big(num(p.tval) == null ? null : p.tval * 1000))))))))) : null),
      h('div', { class: 'd-side' }, scorePanel || (stock ? null : h('section', { class: 'panel' }, h('h2', null, 'چرا امتیاز ندارد؟'), h('p', null, 'امتیاز V4 برای سهام شرکت‌ها ساخته شده است. سنجیدن صندوق، اوراق یا حق تقدم با همان معیارها گمراه‌کننده است.'))),
        peers.length ? panel('هم‌صنعتی‌ها', h('ul', { class: 'peers' }, peers.map((x) => h('li', null, h('a', { href: link(x.symbol) }, h('span', { class: 'who' }, h('b', null, x.symbol), h('span', null, x.pe ? n(`P/E ${dec(x.pe)}`) : x.name)), print(x.dims), move(x.change_1d)))))) : null,
        holders.length ? panel('سهامداران عمده', h('ul', { class: 'holders' }, holders.slice(0, 8).map((x) => h('li', null, h('span', null, clean(x.name)), n(`${dec(x.percent)}%`), h('i', { style: { width: `${Math.min(100, x.percent)}%` } }))))) : null,
        boards.length ? panel('تابلوهای دیگر همین نماد', h('ul', { class: 'plain' }, boards.map((b) => h('li', null, clean(b.symbol), ' ', n(price(b.price)))))) : null))));
}

// ---- Compare ----------------------------------------------------------------------------------------
async function compare(params) {
  const market = await getMarket(), picked = [...new Set((params.get('s') || '').split(',').map(clean).filter((s) => market.by.has(s)))].slice(0, 4), rows = picked.map((s) => market.by.get(s));
  const to = (list) => `#/compare${list.length ? `?s=${encodeURIComponent(list.join(','))}` : ''}`;
  const add = h('button', { type: 'button', class: 'btn', on: { click: () => openSearch((symbol) => { location.hash = to([...picked, symbol]); }) } }, icon('plus'), 'افزودن نماد');
  const LINES = [['قیمت', (r) => n(price(r.price))], ['روز', (r) => move(r.change_1d), (r) => r.change_1d], ['هفته', (r) => move(r.change_7d), (r) => r.change_7d], ['ماه', (r) => move(r.change_30d), (r) => r.change_30d], ['ارزش بازار', (r) => q(big(r.cap))], ['ارزش معاملات', (r) => q(big(r.val)), (r) => r.val],
    ['P/E', (r) => n(dec(r.pe)), (r) => (r.pe > 0 ? -r.pe : null)], ['P/E صنعت', (r) => n(dec(r.sector_pe))], ['قدرت خریدار', (r) => n(r.buyer_power == null ? null : N2.format(r.buyer_power)), (r) => r.buyer_power], ['سهام شناور', (r) => n(num(r.free_float) ? `${dec(r.free_float)}%` : null)],
    ...DIMS.map(([, name], i) => [name, (r) => n(r.dims?.[i] == null ? null : Math.round(r.dims[i])), (r) => r.dims?.[i]])];
  const best = (get) => { if (!get) return -1; const x = rows.map((r) => get(r) ?? -Infinity), top = Math.max(...x); return top > -Infinity && x.filter((y) => y === top).length === 1 && x.filter((y) => y > -Infinity).length > 1 ? x.indexOf(top) : -1; };
  fill(view, h('div', { class: 'wrap' }, pageHead('مقایسه', 'تا چهار نماد کنار هم. بهترین مقدار هر سطر پررنگ است.', picked.length && picked.length < 4 ? add : null),
    rows.length ? h('div', { class: 'table-box' }, h('table', { class: 'compare' }, h('thead', null, h('tr', null, h('th', null, h('span', { class: 'sr' }, 'معیار')), rows.map((r) => h('th', { scope: 'col' }, h('a', { class: 'who', href: link(r.symbol) }, h('b', null, r.symbol), h('span', null, r.name)), h('div', { class: 'cmp-score' }, scoreCell(r)), h('button', { type: 'button', class: 'text-btn', on: { click: () => { location.hash = to(picked.filter((s) => s !== r.symbol)); } } }, 'حذف'))))),
      h('tbody', null, LINES.map(([label, show, get]) => { const top = best(get); return h('tr', null, h('th', { scope: 'row' }, label), rows.map((r, i) => h('td', { class: i === top ? 'best' : '' }, show(r)))); })))) : empty('هنوز نمادی انتخاب نشده', 'دو نماد هم‌صنعت را کنار هم بگذار تا تفاوتشان روشن شود.', add)));
}

// ---- Codal, track record, about --------------------------------------------------------------
async function codalPage() {
  const w = await getMarkets(), all = w.codal?.rows || []; let tag = '', text = '', shown = 30;
  const tags = [...new Set(CODAL_TAGS.map((x) => x[1]))].filter((t) => all.some((a) => tagOf(a) === t)), chips = h('div', { class: 'chips scroll' }), out = h('ul', { class: 'feed panel' });
  const draw = () => { const rows = all.filter((a) => (!tag || tagOf(a) === tag) && (!text || norm(`${a.l18} ${a.l30} ${a.title}`).includes(norm(text))));
    fill(chips, ...['', ...tags].map((t) => h('button', { type: 'button', 'aria-pressed': String(t === tag), on: { click: () => { tag = t; draw(); } } }, t || 'همه'))); fill(out, ...(rows.length ? [...rows.slice(0, shown).map((a) => notice(a, true)), rows.length > shown ? h('li', null, h('button', { type: 'button', class: 'btn wide', on: { click: () => { shown += 30; draw(); } } }, 'اطلاعیه‌های بیشتر')) : null] : [h('li', null, 'اطلاعیه‌ای با این شرط نیست.')])); };
  draw(); fill(view, h('div', { class: 'wrap narrow' }, pageHead('کدال', `آخرین ${all.length} اطلاعیه‌ی ناشران.`), h('input', { class: 'field', type: 'search', placeholder: 'نماد یا بخشی از عنوان', 'aria-label': 'جست‌وجو در اطلاعیه‌ها', on: { input: (e) => { text = e.target.value; draw(); } } }), chips, out));
}
async function trackPage() {
  const t = await getTrack().catch(() => null), ready = (t?.horizons || []).filter((x) => x.days), NAMES = { buy_candidate: 'قوی', hold: 'متوسط', sell_candidate: 'ضعیف', top_fifth: 'یک‌پنجم بالای امتیازها', bottom_fifth: 'یک‌پنجم پایین امتیازها' };
  fill(view, h('div', { class: 'wrap narrow' }, pageHead('کارنامه‌ی امتیازها', 'امتیاز هر روز همان روز ثبت می‌شود و دیگر عوض نمی‌شود. اینجا می‌بینی بعدش چه شد.'),
    ready.length ? ready.map((x) => h('section', { class: 'panel' }, h('h2', null, `${x.sessions} روز معاملاتی بعد`), h('p', { class: 'lead' }, `از ${x.days} روز ثبت‌شده. میانگین بازده‌ی همه‌ی سهم‌ها در این مدت `, move(x.market), ' بود.'),
      h('div', { class: 'table-box' }, h('table', { class: 'mini' }, h('thead', null, h('tr', null, h('th', null, 'گروه'), h('th', { class: 'num' }, 'اختلاف با میانگین'), h('th', { class: 'num' }, 'بهتر از میانگین'), h('th', { class: 'num' }, 'تعداد'))), h('tbody', null, Object.entries(x.groups).map(([k, g]) => h('tr', null, h('td', null, NAMES[k] || k), h('td', { class: 'num' }, move(g.excess)), h('td', { class: 'num' }, n(`${Math.round(g.beat * 100)}%`)), h('td', { class: 'num' }, n(int(g.n)))))))))) : empty('هنوز برای قضاوت زود است', t?.recorded_days ? `امتیاز ${t.recorded_days} روز معاملاتی ثبت شده است. نخستین سنجش پس از 5 روز معاملاتی اینجا می‌آید.` : 'ثبت روزانه‌ی امتیازها از نخستین روز معاملاتی بعد شروع می‌شود و پس از 5 روز معاملاتی نخستین سنجش اینجا می‌آید.'),
    h('p', { class: 'dim small' }, 'تا وقتی کارنامه‌ی چند ماهه نداریم، درستی این امتیازها ثابت نشده است.')));
}
async function aboutPage() {
  const [m, market] = await Promise.all([getMeta(), getMarket()]), c = m.coverage || {};
  fill(view, h('div', { class: 'wrap narrow prose' }, pageHead('داده‌ها و امتیاز'),
    h('h2', null, 'داده از کجا می‌آید؟'), h('p', null, m.demo ? 'این نسخه نمایشی است و همه‌ی داده‌هایش ساختگی‌اند.' : `قیمت‌ها از BrsApi.ir گرفته می‌شوند که داده‌ی TSETMC را بازنشر می‌کند. روزهای معاملاتی، بعد از پایان بازار به‌روز می‌شوند و زنده نیستند. آخرین روز ثبت‌شده ${day(c.last_trade_date, 'full')} است.`),
    c.instruments_with_history != null && !m.demo ? h('p', null, `تاریخچه‌ی بلند قیمت برای ${c.instruments_with_history} نماد رسیده است و هر روز تا 18 نماد دیگر اضافه می‌شود. برای بقیه ${c.snapshot_days} روز داریم؛ به همین خاطر فعلاً ${market.summary.full_scores} سهم امتیاز کامل دارد.`) : null,
    h('h2', null, 'امتیاز چطور ساخته می‌شود؟'), h('p', null, 'هر سهم در شش معیار با سهم‌های دیگر مقایسه می‌شود و عددی از 0 تا 100 می‌گیرد. ارزندگی با هم‌صنعتی‌ها سنجیده می‌شود. معیاری که داده ندارد خالی می‌ماند و حدس زده نمی‌شود.'),
    h('dl', { class: 'terms' }, DIMS.map(([k, name]) => h('div', null, h('dt', null, name), h('dd', null, DIM_NOTE[k])))),
    h('h2', null, 'سه نمره'), h('dl', { class: 'terms' }, [['امتیاز V4', 'نمره‌ی اصلی از هر شش معیار: ارزندگی 25%، روند و کیفیت سود هر کدام 20%، کم‌ریسکی 15%، نقدشوندگی و پول حقیقی هر کدام 10%. اگر معیاری داده نداشته باشد، وزنش میان بقیه پخش می‌شود.'], [LOOK.cheap, 'فقط معیار ارزندگی.'], [LOOK.rising, 'فقط معیار روند. سهم در مقایسه با بقیه سنجیده می‌شود؛ پس در بازار صعودی ممکن است رشد کرده باشد و باز هم جواب «نه» باشد.']].map(([name, text]) => h('div', null, h('dt', null, name), h('dd', null, text)))), h('p', null, 'از 60 به بالا «بله»، از 40 به پایین «نه» و میان این دو «تا حدی» است.'),
    h('h2', null, 'چه چیزی هنوز کم است؟'), h('p', null, `صورت‌های مالی از کدال می‌آیند و کم‌کم کامل می‌شوند. فعلاً ${market.rows.filter((r) => r.dims?.[4] != null).length} سهم «کیفیت سود» دارند. وزن معیارها هم`, '  فرض اولیه است و باید در ', h('a', { href: '#/track' }, 'کارنامه'), ' سنجیده شود.')));
}

// ---- Search palette -----------------------------------------------------------------------------------
let kind = 'all', results = [], cursor = -1, turn = 0, choose = null;
const KINDS = { all: 'همه', stock: 'سهام', fund: 'صندوق', more: 'طلا، اوراق، اختیار', sector: 'صنعت' };
function openSearch(onPick) {
  choose = typeof onPick === 'function' ? onPick : null; kind = 'all'; $('q').value = '';
  document.querySelectorAll('dialog[open]').forEach((x) => x.close());
  $('search').showModal(); $('q').focus(); runSearch();
}
async function runSearch() {
  const mine = ++turn, text = $('q').value.trim(), live = STATIC && (await getMeta().catch(() => ({}))).markets;
  if (mine !== turn) return;
  fill($('q-kind'), ...Object.entries(KINDS).filter(([k]) => !(choose && (k === 'sector' || k === 'more')) && !(k === 'more' && !live)).map(([k, t]) => h('button', { type: 'button', 'aria-pressed': String(k === kind), on: { click: () => { kind = k; runSearch(); $('q').focus(); } } }, t)));
  let market, groups = [];
  try {
    market = await getMarket();
    const ok = (r) => r && (kind === 'all' || r.instrument_type === kind);
    const sectorHits = (match) => { const g = new Map(); for (const r of market.stocks) if (match(r.sector)) g.set(r.sector, (g.get(r.sector) || 0) + 1); return [...g].sort((a, b) => b[1] - a[1]).map(([sector, size]) => ({ sector, size })); };
    if (!text) {
      const recent = load('v4i-recent', []).map((s) => market.by.get(s)).filter(ok);
      if (kind === 'sector') groups = [['صنعت‌ها', sectorHits(() => true)]];
      else if (kind === 'more') { const more = await getMore('more'); groups = [['طلا و ارز', more.filter((x) => x.u.startsWith('#/markets/gold'))], ['بخش‌ها', SITE.slice(1, 5)], ['زنجیره‌های اختیار پرمعامله', more.filter((x) => x.g === 'زنجیره‌ی اختیار').slice(0, 5)]]; }
      else groups = [['دیده‌شده‌های اخیر', recent.slice(0, 5)], ['واچ‌لیست', lists.current().items.map((s) => market.by.get(s)).filter(ok).slice(0, 5)], ['پرمعامله‌ها', sortRows(market.rows.filter((r) => ok(r) && r.fund_type !== 'fixed_income' && (kind !== 'all' || r.instrument_type === 'stock')), 'val', -1).slice(0, 7)]];
    } else {
      const found = kind === 'sector' || kind === 'more' ? [] : await find(text);
      const more = choose || (kind !== 'all' && kind !== 'more') ? [] : (await findMore(text)).slice(0, kind === 'more' ? 40 : 6);
      const symbols = found.map((x) => market.by.get(x.symbol) || (kind === 'all' ? x : null)).filter((r) => r && (kind === 'all' || r.instrument_type === kind)).slice(0, more.length ? 6 : 12);
      const sectors = choose || (kind !== 'all' && kind !== 'sector') ? [] : sectorHits((s) => norm(s).includes(norm(text))).slice(0, kind === 'sector' ? 20 : 3);
      groups = [['نمادها', symbols], ['بازارهای دیگر', more], ['صنعت‌ها', sectors]];
      if (more.length && more[0].rank > Math.min(found[0]?.score ?? 0, 97)) groups.unshift(groups.splice(1, 1)[0]);
    }
  } catch { if (mine === turn) fill($('hits'), h('p', { class: 'palette-empty' }, 'داده‌ها بارگذاری نشد. اتصال اینترنت را بررسی کن و دوباره بنویس.')); return; }
  if (mine !== turn) return;
  results = []; cursor = -1;
  const row = (r) => { const i = results.push(r) - 1;
    return h('div', { class: 'hit', id: `hit-${i}`, role: 'option', 'aria-selected': 'false', on: { click: () => pick(i), pointermove: () => mark(i, false) } }, r.u ? [h('span', { class: 'who' }, h('b', null, r.t), h('span', null, r.g)), h('span', { class: 'end' }, r.p ? n(r.usd ? `${N2.format(r.p)} $` : price(r.p), 'strong') : null, r.c != null ? move(r.c) : null)]
      : r.size != null ? [h('span', { class: 'who' }, h('b', null, r.sector), h('span', null, 'صنعت')), h('span', { class: 'dim small' }, n(r.size), ' سهم')]
      : [h('span', { class: 'who' }, h('b', null, r.symbol), h('span', null, r.name)), r.instrument_type && r.instrument_type !== 'stock' ? h('span', { class: 'tag' }, KIND[r.instrument_type]) : null, h('span', { class: 'end' }, r.price ? n(price(r.price), 'strong') : null, r.price ? move(r.change_1d) : null)]); };
  fill($('hits'), ...groups.filter((g) => g[1].length).map(([title, items]) => h('div', { role: 'group', 'aria-label': title }, h('p', { class: 'hit-title' }, title), items.map(row))));
  if (!results.length) fill($('hits'), h('p', { class: 'palette-empty' }, text ? `چیزی برای «${text}» پیدا نشد. بخشی از نام را امتحان کن یا دسته‌ی «همه» را بزن.` : 'هنوز چیزی اینجا نیست.'));
  else if (text) mark(0);
  $('hits').scrollTop = 0;
}
function mark(i, scroll = true) {
  document.querySelectorAll('.hit').forEach((x, j) => x.setAttribute('aria-selected', String(j === i))); cursor = i;
  $('q').setAttribute('aria-activedescendant', i >= 0 ? `hit-${i}` : ''); if (scroll) $(`hit-${i}`)?.scrollIntoView({ block: 'nearest' });
}
function pick(i) {
  const r = results[i]; if (!r) return; $('search').close();
  if (r.u) location.hash = r.u;
  else if (r.size != null) location.hash = `#/screen?sector=${encodeURIComponent(r.sector)}`;
  else if (choose) choose(r.symbol); else location.hash = link(r.symbol);
}
let typing;
$('q').addEventListener('input', () => { clearTimeout(typing); typing = setTimeout(runSearch, 90); });
$('q').addEventListener('keydown', (e) => {
  if (e.key === 'ArrowDown' && results.length) { e.preventDefault(); mark((cursor + 1) % results.length); }
  else if (e.key === 'ArrowUp' && results.length) { e.preventDefault(); mark((cursor - 1 + results.length) % results.length); }
  else if (e.key === 'Enter') { e.preventDefault(); clearTimeout(typing); runSearch().then(() => pick(cursor < 0 ? 0 : cursor)); }
});

// ---- Shell --------------------------------------------------------------------------------------------
function openMore() {
  const live = !document.querySelector('.nav [data-live]').hidden;
  fill($('more'), sheetHead('بیشتر'), h('nav', { class: 'more-links' }, [...(live ? [['#/markets', 'طلا، صندوق، اوراق و اختیار'], ['#/calendar', 'تقویم بازار'], ['#/codal', 'کدال'], ['#/track', 'کارنامه‌ی امتیازها']] : []), ['#/compare', 'مقایسه‌ی نمادها'], ['#/about', 'داده‌ها و امتیاز']].map(([to, t]) => h('a', { href: to }, t))),
    h('div', { class: 'more-set' }, h('span', null, 'واحد پول'), segment('واحد پول', { toman: 'تومان', rial: 'ریال' }, unit, (k) => { setUnit(k); openMore(); })),
    h('div', { class: 'more-set' }, h('span', null, 'ظاهر'), segment('ظاهر', { auto: 'خودکار', light: 'روشن', dark: 'تاریک' }, document.documentElement.dataset.theme || 'auto', (k) => { setTheme(k); openMore(); })));
  if (!$('more').open) $('more').showModal();
}
function setTheme(name) {
  try { if (name === 'auto') { delete document.documentElement.dataset.theme; localStorage.removeItem('v4i-theme'); } else { document.documentElement.dataset.theme = name; localStorage.setItem('v4i-theme', name); } } catch { /* storage blocked */ }
}
function setUnit(name) { unit = name; save('v4i-unit', name); $('unit').textContent = unitName(); $('unit').setAttribute('aria-label', `واحد پول: ${unitName()}؛ تغییر`); route(true); }
$('unit').textContent = unitName();
$('unit').addEventListener('click', () => setUnit(unit === 'toman' ? 'rial' : 'toman'));
$('theme').addEventListener('click', () => setTheme(getComputedStyle(document.documentElement).colorScheme.includes('dark') ? 'light' : 'dark'));
document.addEventListener('click', (e) => {
  const opener = e.target.closest('[data-open]');
  if (opener) { if (opener.dataset.open === 'more') openMore(); else openSearch(opener.closest('#view') && location.hash.startsWith('#/watch') ? (s) => { if (!lists.current().items.includes(s)) lists.toggle(lists.data.active, s); route(true); } : null); }
  if (e.target.closest('[data-close]') || e.target.closest('#more a')) e.target.closest('dialog').close();
  if (e.target instanceof HTMLDialogElement) { const b = e.target.getBoundingClientRect(); if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) e.target.close(); }
});
document.addEventListener('keydown', (e) => { if ((e.key === '/' || (e.key.toLowerCase() === 'k' && (e.metaKey || e.ctrlKey))) && !e.target.closest('input,select,textarea') && !$('search').open) { e.preventDefault(); openSearch(); } });

const PAGES = { '': ['home', 'نقشه‌ی بازار', home], screen: ['screen', 'غربالگر', screen], watch: ['watch', 'واچ‌لیست', watch], compare: ['', 'مقایسه', compare], markets: ['markets', 'بازارها', marketsPage], options: ['markets', 'اختیار معامله', (params, base) => (base ? optionPage(base, params) : marketsPage(params, 'options'))], calendar: ['calendar', 'تقویم بازار', calendarPage], codal: ['codal', 'کدال', codalPage], track: ['track', 'کارنامه', trackPage], about: ['', 'داده‌ها و امتیاز', aboutPage] };
let trip = 0;
async function route(same = false) {
  const mine = ++trip, at = window.scrollY, [path, query = ''] = location.hash.replace(/^#\/?/, '').split('?'), [name, arg, item] = path.split('/').map((x) => { try { return decodeURIComponent(x); } catch { return x; } });
  const symbol = name === 's' && arg ? arg : null;
  const [nav, title, page] = symbol ? ['', symbol, () => dossier(clean(symbol))] : PAGES[name] || PAGES[''];
  observers.forEach((o) => o.disconnect()); observers = [];
  document.querySelectorAll('[data-nav]').forEach((a) => (a.dataset.nav === nav ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
  document.body.classList.toggle('on-hero', nav === 'home'); document.title = `${title} | V4 Invest`;
  if (same !== true) { fill(view, busy('در حال آوردن داده‌ها')); window.scrollTo(0, 0); }
  try { await page(new URLSearchParams(query), arg, item); if (mine !== trip) { route(true); return; } if (symbol) { const s = clean(symbol); save('v4i-recent', [s, ...load('v4i-recent', []).filter((x) => x !== s)].slice(0, 8)); } }
  catch (error) { console.error(error); if (mine === trip) fill(view, h('div', { class: 'wrap' }, empty('این صفحه باز نشد', 'اتصال اینترنت را بررسی کن و دوباره امتحان کن.', h('button', { type: 'button', class: 'btn main', on: { click: () => route() } }, 'تلاش دوباره')))); }
  if (same === true) window.scrollTo(0, at);
}
window.addEventListener('hashchange', () => route());
getMeta().then((m) => { $('demo').hidden = !m.demo; document.querySelectorAll('[data-live]').forEach((a) => { a.hidden = !m.markets; }); $('source').textContent = m.demo ? '' : `داده تا ${day(m.coverage?.last_trade_date, 'full')}، از TSETMC به‌واسطه‌ی BrsApi.ir.`; }).catch(() => {});
const legacy = new URLSearchParams(location.search).get('q');
if (legacy) history.replaceState(null, '', location.pathname + link(legacy));
route();
