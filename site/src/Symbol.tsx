import { useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router';
import { LineChart, readDay } from './charts';
import {
  load,
  useLoad,
  useWatch,
  type Dossier,
  type Fact,
  type Found,
  type Gold,
  type Market,
  type Nav,
  type Row,
} from './data';
import { ShareList } from './Home';
import { clean, day, jday, money, monthYear, n, num, pct, sectorName, toman } from './format';
import { DIMENSIONS, Failed, Guide, LimitTag, Move, Notice, Section, Seg, Skeleton, Star, useWidth } from './ui';

const GOOD = ['روندی جلوتر از بازار', 'نوسان کم', 'معاملات پرحجم', 'قیمتی ارزان', 'سودآوری قوی', 'خریدار حقیقی پررنگ'];
const BAD = [
  'از بازار عقب‌تر است',
  'نوسانش زیاد است',
  'کم‌معامله است',
  'از هم‌صنعتی‌ها گران‌تر است',
  'سودآوری ضعیفی دارد',
  'خرید حقیقی‌ها در آن کم‌رنگ است',
];
const METRICS: Record<string, [string, (v: number) => string]> = {
  return_20d: ['بازده 20 روز', (v) => pct(v, 0)],
  return_60d: ['بازده 60 روز', (v) => pct(v, 0)],
  return_120d: ['بازده 120 روز', (v) => pct(v, 0)],
  volatility_60d: ['نوسان سالانه', (v) => pct(v, 0, false)],
  max_drawdown_240d: ['بیشترین افت یک سال', (v) => pct(v, 0, false)],
  median_value_60d: ['معاملات یک روز معمولی', (v) => money(v)],
  free_float: ['سهام شناور', (v) => pct(v, 0, false)],
  price_to_sales: ['قیمت به فروش', (v) => n(v, 1)],
  roe: ['بازده حقوق صاحبان سهام', (v) => pct(v, 0, false)],
  net_margin: ['حاشیه‌ی سود', (v) => pct(v, 0, false)],
  operating_cash_conversion: ['سودی که نقد شده', (v) => pct(v, 0, false)],
  buyer_power_20d: ['قدرت خریدار حقیقی', (v) => n(v, 1)],
};

/** The sentence must not say "cheap" above a chart that says "dearer than its industry": both look at price, one at
 *  sales and assets too. */
function verdict(dims: (number | null)[], gap: number | null) {
  const good = [...GOOD];
  const bad = [...BAD];
  if (gap === null || gap > -0.05) good[3] = 'قیمتی مناسب نسبت به فروش و دارایی';
  if (gap === null || gap < 0.05) bad[3] = 'نسبت به فروش و دارایی‌اش گران است';
  const seen = dims.map((v, i) => ({ v, i })).filter((x): x is { v: number; i: number } => x.v !== null);
  const plus = seen
    .filter((x) => x.v >= 60)
    .sort((a, b) => b.v - a.v)
    .slice(0, 2)
    .map((x) => good[x.i]);
  const minus = seen
    .filter((x) => x.v <= 40)
    .sort((a, b) => a.v - b.v)
    .slice(0, 2)
    .map((x) => bad[x.i]);
  if (plus.length && minus.length) return `${plus.join(' و ')} دارد، ولی ${minus.join(' و ')}.`;
  if (plus.length) return `${plus.join(' و ')} دارد و ضعف بزرگی دیده نمی‌شود.`;
  return minus.length ? `${minus.join(' و ')}.` : 'در بیشتر معیارها میانه‌ی بازار است.';
}
const FUND_TYPES: Record<string, string> = {
  equity: 'صندوق سهامی',
  fixed_income: 'صندوق درآمد ثابت',
  commodity: 'صندوق کالایی',
  leveraged: 'صندوق اهرمی',
  other: 'صندوق',
};

/** Three half-years from the reports: first half, second half (year minus first), first half again. */
function halves(fact: { basis?: Fact[] } | null | undefined) {
  const b = [...(fact?.basis || [])].sort((x, y) => x.period_end.localeCompare(y.period_end));
  if (b.length !== 3 || b.map((x) => x.period_months).join() !== '6,12,6') return null;
  const v = b.map((x) => Number(x.value));
  return { ends: b.map((x) => x.period_end), values: [v[0], v[1] - v[0], v[2]] };
}

export default function SymbolPage() {
  const symbol = useParams().symbol || '';
  const state = useLoad(`symbol:${symbol}`, async () => {
    const [found, market] = await Promise.all([load<Found[]>('search'), load<Market>('market-balanced')]);
    const hit = found.find((f) => f.symbol === symbol);
    const row = market.rows.find((r) => r.symbol === symbol);
    if (!hit || !row) return null;
    const [dossier, gold] = await Promise.all([
      load<Dossier>(`dossier/${hit.file}`),
      row.instrument_type === 'fund' ? load<Gold>('gold') : null,
    ]);
    return { row, market, dossier, nav: gold?.nav[symbol] };
  });
  useEffect(() => {
    document.title = symbol ? `${symbol} | V4 Invest` : 'V4 Invest';
    return () => void (document.title = 'V4 Invest');
  }, [symbol]);
  if (state.status === 'loading') return <Skeleton label={`${symbol} در حال باز شدن است`} />;
  if (state.status === 'error') return <Failed retry={state.retry} />;
  if (!state.data)
    return (
      <Notice
        title={`«${symbol}» پیدا نشد`}
        text="نام نماد را بررسی کن یا از جست‌وجوی بالای صفحه کمک بگیر."
        action={
          <Link className="primary" to="/">
            رفتن به بازار
          </Link>
        }
      />
    );
  return <Page key={symbol} {...state.data} />;
}

type Range = '31' | '92' | '183' | '366';
const RANGES: Record<Range, string> = { 31: '1 ماه', 92: '3 ماه', 183: '6 ماه', 366: '1 سال' };

function Page({ row, market, dossier: d, nav }: { row: Row; market: Market; dossier: Dossier; nav?: Nav }) {
  const { watched, toggle } = useWatch();
  const chart = useMemo(() => d.chart.map((c) => ({ d: c.d, v: Number(c.c), volume: Number(c.v || 0) })), [d]);
  const short = chart.length < 25;
  const [range, setRange] = useState<Range>(short ? '31' : '366');
  const end = Date.parse(row.last_trade_date);
  const points = chart.filter((p) => end - Date.parse(p.d) <= Number(range) * 864e5);
  const peers = useMemo(
    () =>
      market.rows.filter((r) =>
        r.instrument_type !== row.instrument_type
          ? false
          : row.instrument_type === 'fund'
            ? r.fund_type === row.fund_type
            : r.sector === row.sector,
      ),
    [market, row],
  );
  const dims = row.dims || DIMENSIONS.map(() => null);
  const facts = d.fundamentals;
  const gap = row.pe && row.sector_pe ? row.pe / row.sector_pe - 1 : null;
  const stock = row.instrument_type === 'stock';
  const kind = row.fund_type ? FUND_TYPES[row.fund_type] || 'صندوق' : sectorName(row.sector);
  const metric = d.score?.metrics || {};
  const thin = Boolean(gap && gap > 2 && (metric.net_margin?.value ?? 1) < 0.03); // hardly any profit to divide by
  // Gold funds trade for hours after the exchange's own closing price; their last read price is the newer one.
  const late = nav && nav.day === row.last_trade_date ? nav : null;
  const price = late ? late.price : Number(row.price);
  const before = num(d.quote?.yesterday_close);
  const change = late && before ? late.price / before - 1 : row.change_1d;
  const usual = metric.median_value_60d?.value;
  const today = num(row.value);
  const netToday = num(row.net_individual);
  const holding = /سرمایه|چند رشته/.test(row.sector || '');
  const rev = halves(facts.revenue);
  const profit = halves(facts.net_income);
  const cash = halves(facts.operating_cash_flow);
  const growth = profit && profit.values[0] > 0 ? profit.values[2] / profit.values[0] : null;
  const closes = new Map(chart.map((c) => [c.d, c.v]));
  const flow = d.flow_days.map((f) => ({ d: f.d, v: f.n * (closes.get(f.d) ?? Number(row.price)) }));
  const netMoney = flow.reduce((a, f) => a + f.v, 0);
  const outDays = flow.filter((f) => f.v < 0).length;
  const holders = (d.holders?.holders || []).slice(0, 8);
  const letters = (d.codal || []).slice(0, 6);
  const rivals = [...peers]
    .filter((p) => p.symbol !== row.symbol)
    .sort((a, b) => Number((stock ? b.market_cap : b.value) || 0) - Number((stock ? a.market_cap : a.value) || 0))
    .slice(0, 6);
  const ahead = peers.filter((p) => (p.change_1d ?? -9) > (row.change_1d ?? -9)).length;
  const parts: [string, string][] = [
    ...(stock
      ? ([
          ['view', 'امتیاز'],
          ['worth', 'ارزندگی'],
          ['profit', 'سود'],
        ] as [string, string][])
      : []),
    ...(nav || row.fund_type ? ([['nav', 'ارزش واقعی']] as [string, string][]) : []),
    ...(flow.length > 4 ? ([['buyers', 'خریداران']] as [string, string][]) : []),
    ...(rivals.length ? ([['rivals', stock ? 'هم‌صنعتی‌ها' : 'مشابه‌ها']] as [string, string][]) : []),
    ['news', 'خبرها'],
  ];

  return (
    <>
      <div className="hero">
        <div className="in">
          <div className="lead">
            <div>
              <p className="status plain">
                {clean(row.name)}، {kind} <LimitTag row={row} />
              </p>
              <h1 className="ticker">{row.symbol}</h1>
            </div>
            <div className="quote">
              <p className="huge">
                {toman(price)} <small>تومان</small>
              </p>
              <p>
                <Move value={change} digits={2} /> {day(row.last_trade_date)}
                {late ? ` ساعت ${late.time}` : ''}
                {row.change_30d !== null ? (
                  <>
                    ، <Move value={row.change_30d} digits={0} /> در یک ماه
                  </>
                ) : null}
              </p>
            </div>
            <Star on={watched.includes(row.symbol)} name={row.symbol} onToggle={() => toggle(row.symbol)} />
          </div>
          <LineChart
            points={points}
            shut="بدون معامله"
            height={360}
            label={`نمودار قیمت ${row.symbol}`}
            axis={(v) => toman(v)}
            rest={
              points.length > 1
                ? `از ${day(points[0].d)} ${range === '31' ? '' : monthYear(points[0].d).split(' ').pop()}، ${pct(points[points.length - 1].v / points[0].v - 1, 0)}`
                : ''
            }
            read={(p, q) => `${readDay(p.d)}، ${toman(p.v)} تومان${q ? `، ${pct(p.v / q.v - 1)}` : ''}`}
          >
            <Seg
              label="بازه‌ی نمودار"
              options={RANGES}
              value={range}
              onChange={setRange}
              disabled={short ? ['92', '183', '366'] : []}
            />
          </LineChart>
          {short ? (
            <p className="caution">
              فقط {n(chart.length)} روز تاریخچه داریم. بقیه‌ی گذشته‌ی این نماد هنوز جمع نشده است.
            </p>
          ) : null}
          <dl className="facts">
            {today ? (
              <div>
                <dt>معاملات روز</dt>
                <dd>
                  {money(today)}
                  {usual ? <small>{n(today / usual, 1)} برابر روز معمولی</small> : null}
                </dd>
              </div>
            ) : null}
            {netToday !== null ? (
              <div>
                <dt>پول حقیقی در این روز</dt>
                <dd>
                  {money(Math.abs(netToday))} <small>{netToday < 0 ? 'خارج شد' : 'وارد شد'}</small>
                </dd>
              </div>
            ) : null}
            {num(row.market_cap) ? (
              <div>
                <dt>{stock ? 'ارزش بازار' : 'اندازه‌ی صندوق'}</dt>
                <dd>{money(Number(row.market_cap))}</dd>
              </div>
            ) : null}
            {row.low_1y && row.high_1y ? (
              <div>
                <dt>جای قیمت در یک سال</dt>
                <dd className="year">
                  <span>
                    <i
                      style={{
                        left: `${Math.max(0, Math.min(1, (price - Number(row.low_1y)) / (Number(row.high_1y) - Number(row.low_1y) || 1))) * 100}%`,
                      }}
                    />
                  </span>
                  <small>کف {toman(Number(row.low_1y))}</small>
                  <small>سقف {toman(Number(row.high_1y))}</small>
                </dd>
              </div>
            ) : null}
          </dl>
        </div>
      </div>
      <Guide
        parts={parts}
        lead={
          <>
            <b>{row.symbol}</b> {toman(price)} <Move value={change} />
          </>
        }
      />

      {row.fund_type ? <Worth nav={nav} /> : null}
      {stock ? (
        <>
          <Section
            id="view"
            question={`نظر V4 درباره‌ی ${row.symbol}`}
            answer={
              row.composite === null ? (
                'برای این نماد امتیاز نمی‌دهیم'
              ) : (
                <>
                  <span className="mark">
                    <b>{n(Math.round(row.composite))}</b>
                    <small>{row.preliminary ? 'امتیاز اولیه، با داده‌ی ناقص' : 'از 100'}</small>
                  </span>
                  {verdict(dims, holding ? null : gap)}
                </>
              )
            }
            note="آبی، همین سهم است و نقطه‌های خاکستری هم‌صنعتی‌های بزرگش."
          >
            <Strips
              dims={dims}
              peers={peers
                .filter((p) => p.symbol !== row.symbol && p.dims)
                .sort((a, b) => a.rank - b.rank)
                .slice(0, 8)}
            />
            <Reasons metrics={d.score?.metrics || {}} />
          </Section>

          <Section
            id="worth"
            ground="soft"
            question="گران است یا ارزان؟"
            answer={
              holding
                ? 'برای شرکت سرمایه‌گذاری، P/E معیار خوبی نیست'
                : thin
                  ? 'سودش آن‌قدر کم است که P/E چیزی نمی‌گوید'
                  : gap === null
                    ? 'سودی ندارد که قیمت با آن سنجیده شود'
                    : Math.abs(gap) < 0.05
                      ? 'تقریباً هم‌قیمت بقیه‌ی صنعت است'
                      : gap >= 1
                        ? `نسبت به سودش ${n(1 + gap, 1)} برابر میانه‌ی صنعت قیمت دارد`
                        : `${pct(Math.abs(gap), 0, false)} ${gap > 0 ? 'گران‌تر' : 'ارزان‌تر'} از میانه‌ی صنعت خودش`
            }
            note={
              row.pe && row.sector_pe && !holding
                ? `برای هر یک تومان سود سالانه، بازار ${n(row.pe, 1)} تومان می‌پردازد. میانه‌ی ${sectorName(row.sector)} ${n(row.sector_pe, 1)} تومان است.`
                : undefined
            }
          >
            {row.pe && row.pe > 0 ? <PeerLine row={row} peers={peers} /> : null}
            <dl className="figures">
              {(
                [
                  ['P/E', row.pe && row.pe > 0 ? n(row.pe, 1) : null],
                  ['سود هر سهم', row.eps ? `${toman(row.eps)} تومان` : null],
                  ['حاشیه‌ی سود', metric.net_margin ? pct(metric.net_margin.value, 0, false) : null],
                  ['قیمت به فروش', num(row.price_to_sales) ? n(Number(row.price_to_sales), 1) : null],
                ] as [string, string | null][]
              )
                .filter((f) => f[1])
                .map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
            </dl>
          </Section>

          {profit ? (
            <Section
              id="profit"
              question="سودش رشد می‌کند؟"
              answer={
                growth === null || profit.values[2] <= 0
                  ? profit.values[2] > 0
                    ? 'از زیان به سود رسیده است'
                    : 'در آخرین شش‌ماهه زیان داده است'
                  : growth >= 1.05
                    ? `سود آخرین شش‌ماهه ${growth >= 2 ? `${n(growth, 1)} برابر` : `${pct(growth - 1, 0, false)} بیشتر از`} همین دوره در سال قبل شد`
                    : growth > 0.95
                      ? 'سودش تقریباً ثابت مانده است'
                      : `سودش ${pct(1 - growth, 0, false)} کمتر از همین دوره در سال قبل شد`
              }
              note="هر ستون یک شش‌ماهه است. عددها تورم را کم نمی‌کنند."
            >
              <div className="periods">
                {rev ? <Columns title="فروش" {...rev} /> : null}
                <Columns title="سود خالص" {...profit} />
                {cash ? <Columns title="پول نقد از کار اصلی" {...cash} /> : null}
              </div>
            </Section>
          ) : (
            <Section
              id="profit"
              question="سودش رشد می‌کند؟"
              answer="هنوز سه دوره‌ی قابل مقایسه نداریم"
              note="وقتی گزارش‌های قدیمی کدال خوانده شود، اینجا پر می‌شود."
            >
              <p className="note">این بخش عمداً خالی است. عدد ناقص نشان نمی‌دهیم.</p>
            </Section>
          )}
        </>
      ) : null}

      {flow.length > 4 ? (
        <Section
          id="buyers"
          ground="soft"
          question="چه کسی می‌خرد و می‌فروشد؟"
          answer={`حقیقی‌ها در ${n(flow.length)} روز معاملاتی حدود ${money(Math.abs(netMoney))} تومان بیشتر ${netMoney < 0 ? 'فروختند' : 'خریدند'}`}
          note={`در ${n(outDays)} روز از ${n(flow.length)} روز، فروش حقیقی‌ها بیشتر از خریدشان بود. مبلغ‌ها با قیمت پایانی هر روز حساب شده‌اند.`}
        >
          <Bars
            days={flow}
            read={(f) => `${readDay(f.d)}، ${f.v < 0 ? 'فروش خالص' : 'خرید خالص'} ${money(Math.abs(f.v))} تومان`}
          />
          {holders.length ? (
            <>
              <h3>مالکان بزرگ</h3>
              <ul className="holders">
                {holders.map((h) => (
                  <li key={h.name}>
                    <span>{owner(h.name)}</span>
                    <b>{pct(Number(h.percent) / 100, 1, false)}</b>
                    <i style={{ width: `${(Number(h.percent) / Number(holders[0].percent)) * 100}%` }} />
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </Section>
      ) : null}

      {rivals.length ? (
        <Section
          id="rivals"
          wide
          question={stock ? 'هم‌صنعتی‌هایش چطور بودند؟' : 'صندوق‌های مشابه چطور بودند؟'}
          answer={
            ahead
              ? `${n(ahead)} نماد از ${n(peers.length)} ${stock ? 'نماد ' : ''}${kind} در این روز بهتر از ${row.symbol} بودند`
              : `${row.symbol} در این روز از همه‌ی گروه خودش بهتر بود`
          }
        >
          <ShareList rows={rivals} show={(r) => `${toman(Number(r.price))} تومان`} />
        </Section>
      ) : null}

      <Section
        id="news"
        question="چه خبر تازه‌ای داده؟"
        answer={letters.length ? 'اطلاعیه‌های اخیر در کدال' : 'این روزها اطلاعیه‌ی تازه‌ای نداده است'}
      >
        <ol className="letters">
          {letters.map((a) => {
            return (
              <li key={a.tracing_no}>
                <time>{jday(a.date_send)}</time>
                <a href={a.link} target="_blank" rel="noreferrer">
                  {clean(a.title)}
                </a>
              </li>
            );
          })}
        </ol>
      </Section>
    </>
  );
}

/** The register's names carry trading codes around them. */
const owner = (s: string) =>
  clean(s)
    .replace(/^[A-Z]{2,}(?=[^A-Za-z\s])/, '')
    .replace(/^کد ?رزرو ?/, '')
    .replace(/([آ-ی])\d{4,}/g, '$1')
    .replace(/[\s-]+$/, '');

function Worth({ nav }: { nav?: Nav }) {
  const question = 'گران می‌خری یا ارزان؟';
  if (!nav)
    return (
      <Section id="nav" question={question} answer="ارزش دارایی‌های این صندوق را هنوز نخوانده‌ایم">
        <p className="note">صندوق‌ها نوبتی خوانده می‌شوند و نوبت این یکی هم می‌رسد.</p>
      </Section>
    );
  return (
    <Section
      id="nav"
      question={question}
      answer={
        Math.abs(nav.bubble) < 0.01
          ? 'تقریباً به اندازه‌ی ارزش دارایی‌هایش معامله می‌شود'
          : `${pct(Math.abs(nav.bubble), 1, false)} ${nav.bubble > 0 ? 'گران‌تر' : 'ارزان‌تر'} از ارزش دارایی‌هایش معامله می‌شود`
      }
      note={`مقایسه‌ی ${readDay(nav.day)} ساعت ${nav.time}. ارزان‌تر بودن وعده‌ی سود نیست، چون این فاصله ممکن است بماند.`}
    >
      <dl className="figures first">
        <div>
          <dt>قیمت هر واحد</dt>
          <dd>{toman(nav.price)} تومان</dd>
        </div>
        <div>
          <dt>ارزش دارایی‌های هر واحد (NAV)</dt>
          <dd>{toman(nav.nav)} تومان</dd>
        </div>
      </dl>
      {nav.history.length > 2 ? (
        <Bars
          plain
          days={nav.history}
          read={(f) => `${readDay(f.d)}، ${pct(Math.abs(f.v), 1, false)} ${f.v < 0 ? 'زیر ارزش' : 'بالای ارزش'}`}
        />
      ) : null}
    </Section>
  );
}

function Strips({ dims, peers }: { dims: (number | null)[]; peers: Row[] }) {
  return (
    <div className="strips">
      <p className="ends">
        <span>قوی‌تر از بازار</span>
        <span>ضعیف‌تر</span>
      </p>
      <ul>
        {DIMENSIONS.map((name, i) => {
          const v = dims[i];
          return (
            <li key={name}>
              <span>{name}</span>
              {v === null ? (
                <em>هنوز داده ندارد</em>
              ) : (
                <span className="strip">
                  {peers.map((p) =>
                    p.dims?.[i] === null || p.dims?.[i] === undefined ? null : (
                      <i
                        key={p.symbol}
                        title={`${p.symbol} ${Math.round(p.dims[i] as number)}`}
                        style={{ left: `${p.dims[i]}%` }}
                      />
                    ),
                  )}
                  <u style={{ left: `${v}%` }} />
                </span>
              )}
              <b>{v === null ? '–' : n(Math.round(v))}</b>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Reasons({ metrics }: { metrics: Record<string, { value: number; score: number | null; method: string }> }) {
  const all = Object.entries(metrics)
    .filter(([k, m]) => METRICS[k] && m.score !== null && m.value !== null)
    .map(([k, m]) => ({
      k,
      value: m.value,
      score: m.score as number,
      among: m.method.endsWith('sector') ? 'هم‌صنعتی‌ها' : 'سهم‌ها',
    }))
    .sort((a, b) => b.score - a.score);
  const side = (title: string, items: typeof all, good: boolean) => (
    <div className={good ? 'good' : 'bad'}>
      <h3>{title}</h3>
      {items.length ? (
        <ul>
          {items.map((m) => (
            <li key={m.k}>
              <span>
                {METRICS[m.k][0]} <b>{METRICS[m.k][1](m.value)}</b>
              </span>
              <small>
                {good ? 'بهتر' : 'ضعیف‌تر'} از{' '}
                {pct(Math.min(99, Math.round(good ? m.score : 100 - m.score)) / 100, 0, false)} {m.among}
              </small>
            </li>
          ))}
        </ul>
      ) : (
        <p className="note">نشانه‌ی برجسته‌ای نیست.</p>
      )}
    </div>
  );
  const few = Math.min(
    ...Object.entries(metrics)
      .filter(([k]) => /^(return|volatility|max)_/.test(k))
      .map(([, m]) => Number(/among (\d+)$/.exec(m.method)?.[1] ?? 9999)),
  );
  return (
    <>
      <div className="reasons">
        {side('به نفعش', all.filter((m) => m.score >= 60).slice(0, 3), true)}
        {side(
          'به ضررش',
          all
            .filter((m) => m.score <= 40)
            .slice(-3)
            .reverse(),
          false,
        )}
      </div>
      {few < 400 ? (
        <p className="note">روند و ریسک فقط با حدود {n(few)} سهمی مقایسه شده‌اند که تاریخچه‌ی کافی دارند.</p>
      ) : null}
    </>
  );
}

function PeerLine({ row, peers }: { row: Row; peers: Row[] }) {
  const [box, W] = useWidth<HTMLDivElement>();
  const H = 220;
  const all = peers
    .filter((p) => p.pe && p.pe >= 1 && p.pe <= 120)
    .sort((a, b) => Number(b.market_cap) - Number(a.market_cap));
  const pes = all.map((p) => p.pe as number);
  const a = Math.log(Math.min(...pes, row.pe as number));
  const b = Math.log(Math.max(...pes, row.pe as number));
  const x = (v: number) => 22 + ((Math.log(v) - a) / (b - a || 1)) * (W - 44);
  const top = Number(all[0]?.market_cap) || 1;
  const r = (p: Row) => 4 + Math.sqrt(Number(p.market_cap) / top) * 20;
  const placed: [number, number][] = [[x(row.pe as number), 116]];
  if (row.sector_pe) placed.push([x(row.sector_pe), 40]);
  const at = (p: Row, i: number) => (p.symbol === row.symbol ? 112 : 112 + (((i * 37) % 56) - 28));
  const labels = W
    ? all.flatMap((p, i) => {
        const px = x(p.pe as number);
        const py = at(p, i) - r(p) - 6;
        if (p.symbol === row.symbol || placed.length > 9 || px < 34 || px > W - 34) return [];
        if (placed.some(([u, v]) => Math.abs(u - px) < 60 && Math.abs(v - py) < 26)) return [];
        placed.push([px, py]);
        return [{ p, px, py }];
      })
    : [];
  return (
    <div ref={box} className="peerline" style={{ height: H }}>
      {W ? (
        <svg
          viewBox={`0 0 ${W} ${H}`}
          height={H}
          role="img"
          aria-label={`P/E ${row.symbol} در برابر ${all.length} هم‌صنعتی`}
        >
          <path className="base" d={`M10 178H${W - 10}`} />
          {[2, 3, 5, 10, 20, 50, 100]
            .filter((t) => Math.log(t) >= a && Math.log(t) <= b)
            .map((t) => (
              <g key={t}>
                <path className="base" d={`M${x(t)} 178v6`} />
                <text x={x(t)} y="202" textAnchor="middle">
                  {t}
                </text>
              </g>
            ))}
          {all.map((p, i) =>
            p.symbol === row.symbol ? null : (
              <circle key={p.symbol} cx={x(p.pe as number)} cy={at(p, i)} r={r(p)}>
                <title>{`${p.symbol} ${p.pe}`}</title>
              </circle>
            ),
          )}
          {row.sector_pe ? (
            <>
              <path className="mid" d={`M${x(row.sector_pe)} 40V178`} />
              <text x={x(row.sector_pe)} y="30" textAnchor="middle">
                {`\u2067میانه‌ی صنعت ${n(row.sector_pe, 1)}\u2069`}
              </text>
            </>
          ) : null}
          {labels.map(({ p, px, py }) => (
            <text key={p.symbol} x={px} y={py} textAnchor="middle">
              {p.symbol}
            </text>
          ))}
          <circle className="me" cx={x(row.pe as number)} cy="112" r={Math.max(8, r(row))} />
          <text className="me" x={Math.min(W - 50, Math.max(50, x(row.pe as number)))} y="166" textAnchor="middle">
            {`\u2067${row.symbol} ${n(row.pe as number, 1)}\u2069`}
          </text>
        </svg>
      ) : null}
    </div>
  );
}

/** Profit stands on the line, loss hangs below it. */
function Columns({ title, ends, values }: { title: string; ends: string[]; values: number[] }) {
  const up = Math.max(0, ...values);
  const down = Math.max(0, ...values.map((v) => -v));
  const px = (v: number) => (v / (up + down || 1)) * 110;
  return (
    <figure className="columns">
      <figcaption>{title}</figcaption>
      <div>
        {values.map((v, i) => (
          <span key={ends[i]} className={`${i === 2 ? 'now' : ''} ${v < 0 ? 'loss' : ''}`}>
            <span style={{ height: px(up) + (up ? 24 : 0) }}>
              {v >= 0 ? (
                <>
                  <b>{money(v)}</b>
                  <i style={{ height: Math.max(1.5, px(v)) }} />
                </>
              ) : null}
            </span>
            <span style={{ height: px(down) + (down ? 24 : 0) }}>
              {v < 0 ? (
                <>
                  <i style={{ height: Math.max(1.5, px(-v)) }} />
                  <b>{money(v)}</b>
                </>
              ) : null}
            </span>
            <small>{monthYear(ends[i]).replace(' ', '\n')}</small>
          </span>
        ))}
      </div>
    </figure>
  );
}

interface Bar {
  d: string;
  v: number;
}
/** Days above and below a line. Coloured only when the sign is a direction of money. */
function Bars({ days, read, plain }: { days: Bar[]; read: (f: Bar) => string; plain?: boolean }) {
  const top = Math.max(...days.map((f) => Math.abs(f.v))) || 1;
  const [at, setAt] = useState<number | null>(null);
  return (
    <figure className={`flowbars ${plain ? 'neutral' : ''}`}>
      <figcaption>{read(days[at ?? days.length - 1])}</figcaption>
      <div onPointerLeave={() => setAt(null)}>
        {days.map((x, i) => (
          <span
            key={x.d}
            className={x.v < 0 ? 'down' : 'up'}
            data-on={i === at || undefined}
            onPointerEnter={() => setAt(i)}
            onPointerDown={() => setAt(i)}
          >
            <i style={{ height: `${Math.max(1, (Math.abs(x.v) / top) * 50)}%` }} />
          </span>
        ))}
      </div>
      <p>
        <span>{day(days[days.length - 1].d)}</span>
        <span>{day(days[0].d)}</span>
      </p>
    </figure>
  );
}
