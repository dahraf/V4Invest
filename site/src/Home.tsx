import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { LineChart, MAP_MODES, MapKey, MarketMap, MoneySides, Gaps, Spread, readDay, type MapMode } from './charts';
import { load, useLoad, useWatch, type Gold, type Market, type Markets, type Notice as Letter, type Row } from './data';
import { clean, day, jday, list, money, n, num, pct, sectorName, toman, weekday } from './format';
import { More, Failed, Guide, LimitTag, Move, Print, Section, Seg, Skeleton, Spark, Star, glide } from './ui';

type Tab = 'up' | 'down' | 'value' | 'in' | 'out' | 'score';
const TABS: Record<Tab, string> = {
  up: 'بیشترین رشد',
  down: 'بیشترین افت',
  value: 'پرمعامله',
  in: 'ورود پول',
  out: 'خروج پول',
  score: 'امتیاز V4',
};
const net = (r: Row) => num(r.net_individual) || 0;
const traded = (r: Row) => num(r.value) || 0;
const cap = (r: Row) => num(r.market_cap) || 0;

export function ShareList({ rows, show, moves }: { rows: Row[]; show: (r: Row) => string; moves?: boolean }) {
  const { watched, toggle } = useWatch();
  return (
    <ol className="shares">
      {rows.map((r) => (
        <li
          key={r.instrument_id}
          style={moves ? { viewTransitionName: `s${r.instrument_id.replace(/\W/g, '')}` } : undefined}
        >
          <Link to={`/s/${encodeURIComponent(r.symbol)}`}>
            <span className="who">
              <b>
                {r.symbol} <LimitTag row={r} />
              </b>
              <small>{clean(r.name)}</small>
            </span>
            <Spark values={(r.spark || []).map(Number)} up={(r.change_30d ?? r.change_1d ?? 0) >= 0} />
            <Print dims={r.dims} score={r.composite} preliminary={r.preliminary} />
            <span className="fig">{show(r)}</span>
            <Move value={r.change_1d} />
          </Link>
          <Star on={watched.includes(r.symbol)} name={r.symbol} onToggle={() => toggle(r.symbol)} />
        </li>
      ))}
    </ol>
  );
}

const KINDS = [
  { key: 'statement', name: 'صورت مالی', test: /صورت.?های مالی|صورت مالی/ },
  { key: 'meeting', name: 'مجمع و سود نقدی', test: /مجمع|سود/ },
  { key: 'capital', name: 'افزایش سرمایه', test: /سرمایه/ },
  { key: 'important', name: 'اطلاعات مهم', test: /بااهمیت|با اهمیت|شفاف/ },
  { key: 'monthly', name: 'فروش ماهانه', test: /فعالیت ماهانه/ },
] as const;
type Kind = (typeof KINDS)[number]['key'] | 'all';
const kindOf = (a: Letter) => (/پورتفوی|پرتفوی/.test(a.title) ? undefined : KINDS.find((k) => k.test.test(a.title)));

function Letters({ rows }: { rows: Letter[] }) {
  const [kind, setKind] = useState<Kind>('all');
  const known = rows.map((a) => ({ a, k: kindOf(a) })).filter((x) => x.k);
  const shown = known.filter((x) => (kind === 'all' ? x.k?.key !== 'monthly' : x.k?.key === kind));
  const options = { all: 'مهم‌ترین‌ها', ...Object.fromEntries(KINDS.map((k) => [k.key, k.name])) } as Record<
    Kind,
    string
  >;
  return (
    <>
      <Seg
        label="نوع اطلاعیه"
        options={options}
        value={kind}
        onChange={(k) => glide(() => setKind(k))}
        disabled={KINDS.filter((k) => !known.some((x) => x.k === k)).map((k) => k.key)}
      />
      <More key={kind} items={shown} first={6} what="اطلاعیه">
        {(some) => (
          <ol className="letters">
            {some.map(({ a, k }) => (
              <li key={a.tracing_no}>
                <time>{a.time_send.slice(0, 5)}</time>
                <span className={`kind ${k?.key}`}>{k?.name}</span>
                <a href={a.link} target="_blank" rel="noreferrer">
                  <b>{a.l18}</b> {clean(a.title)}
                </a>
              </li>
            ))}
          </ol>
        )}
      </More>
    </>
  );
}

/** The gap one trading day earlier, when that day was read. */
const yesterday = (h: { v: number }[]) => (h.length > 1 ? h[h.length - 2].v : undefined);
const FUNDS = ['عیار', 'طلا', 'کهربا', 'دارا یکم', 'پالایش', 'اهرم'];

export default function Home() {
  const state = useLoad('home', () =>
    Promise.all([load<Market>('market-balanced'), load<Markets>('markets'), load<Gold>('gold')]),
  );
  if (state.status === 'loading') return <Skeleton label="بازار در حال باز شدن است" />;
  if (state.status === 'error') return <Failed retry={state.retry} />;
  return <Day market={state.data[0]} wide={state.data[1]} gold={state.data[2]} />;
}

function Day({ market, wide, gold }: { market: Market; wide: Markets; gold: Gold }) {
  const [line, setLine] = useState<'v' | 'e'>('v');
  const [mode, setMode] = useState<MapMode>('d');
  const [tab, setTab] = useState<Tab>('up');
  const { watched } = useWatch();
  const go = useNavigate();
  const shares = useMemo(() => market.rows.filter((r) => r.instrument_type === 'stock'), [market]);
  const [pick, setPick] = useState<Row>(() => [...shares].sort((a, b) => cap(b) - cap(a))[0]);
  const sum = market.summary;
  const { tse, tse_history: history } = wide.indices;
  const change = tse.index_change / (tse.index - tse.index_change);
  const equal = tse.index_equalWeight_change / (tse.index_equalWeight - tse.index_equalWeight_change);

  const sectors = useMemo(() => {
    const m = new Map<string, { name: string; add: number; net: number }>();
    for (const r of shares) {
      const e = m.get(r.sector || '') || { name: sectorName(r.sector), add: 0, net: 0 };
      e.add += cap(r) - cap(r) / (1 + (r.change_1d || 0));
      e.net += net(r);
      m.set(r.sector || '', e);
    }
    return [...m.values()];
  }, [shares]);
  // Which industries carried the day: those that pushed the market the way it went.
  const way = Math.sign(sectors.reduce((a, s) => a + s.add, 0)) || 1;
  const lead = [...sectors].sort((a, b) => way * (b.add - a.add)).slice(0, 3);
  const part = (way * lead.reduce((a, s) => a + s.add, 0)) / Math.abs(sectors.reduce((a, s) => a + s.add, 0) || 1);
  const names = list(lead.map((s) => s.name));
  const flow = [...sectors].sort((a, b) => b.net - a.net);
  const total = num(sum.net_individual) || 0;

  const movers = useMemo(() => {
    const live = shares.filter((r) => traded(r) > 1e10 && r.change_1d !== null);
    const by: Record<Tab, () => Row[]> = {
      up: () => live.sort((a, b) => (b.change_1d || 0) - (a.change_1d || 0) || traded(b) - traded(a)),
      down: () => live.sort((a, b) => (a.change_1d || 0) - (b.change_1d || 0) || traded(b) - traded(a)),
      value: () => live.sort((a, b) => traded(b) - traded(a)),
      in: () => live.sort((a, b) => net(b) - net(a)),
      out: () => live.sort((a, b) => net(a) - net(b)),
      score: () =>
        live
          .filter((r) => !r.preliminary && r.composite !== null)
          .sort((a, b) => (b.composite || 0) - (a.composite || 0)),
    };
    return by[tab]().slice(0, 30);
  }, [shares, tab]);
  const figure = (r: Row) =>
    tab === 'value'
      ? money(traded(r))
      : tab === 'in' || tab === 'out'
        ? money(net(r), true)
        : `${toman(Number(r.price))} تومان`;

  const usd = gold.street?.find((s) => s.code === 'usd');
  const worth = [
    ...gold.exchange
      .filter((g) => g.bubble !== null)
      .map((g) => ({
        name: g.title,
        price: `${toman(g.price)} تومان`,
        gap: g.bubble as number,
        before: yesterday(g.history.map((h) => ({ v: h.f ? h.v / h.f - 1 : NaN })).filter((h) => !Number.isNaN(h.v))),
      })),
    ...FUNDS.filter((k) => gold.nav[k]?.day === sum.last_trade_date).map((k) => ({
      name: `صندوق ${k}`,
      to: `/s/${encodeURIComponent(k)}`,
      before: yesterday(gold.nav[k].history),
      price: `${toman(gold.nav[k].price)} تومان`,
      gap: gold.nav[k].bubble,
    })),
  ].sort((a, b) => b.gap - a.gap);
  const mine = market.rows.filter((r) => watched.includes(r.symbol));
  const old = Math.floor((Date.now() - Date.parse(sum.last_trade_date)) / 864e5);
  const points = history.map((p) => ({ d: p.d, v: line === 'v' ? p.v : p.e || 0 })).filter((p) => p.v);

  return (
    <>
      <div className="hero">
        <div className="in">
          <p className="status">
            <i /> پایان معاملات {weekday(sum.last_trade_date)} {day(sum.last_trade_date)}
            {old > 5 ? <span className="tag idle">{n(old)} روز پیش</span> : null}
          </p>
          <div className="lead">
            <div>
              <h1>
                شاخص کل {pct(Math.abs(change), 2, false)}{' '}
                {change > 0 ? 'بالا رفت' : change < 0 ? 'پایین آمد' : 'تغییری نکرد'}
              </h1>
              <p>
                {part > 0.5 ? `${pct(part, 0, false)} ${way > 0 ? 'رشد' : 'افت'} ارزش بازار از ${names} آمد. ` : ''}
                {Math.abs(equal) < Math.abs(change) / 1.5
                  ? `شرکت‌های کوچک‌تر کمتر تکان خوردند و شاخص هم‌وزن ${pct(equal, 2)} شد.`
                  : `شاخص هم‌وزن هم ${pct(equal, 2)} شد.`}
              </p>
            </div>
            <p className="huge">{n(tse.index)}</p>
          </div>
          <div className="scene">
            <LineChart
              points={points}
              height={300}
              label={`نمودار ${line === 'v' ? 'شاخص کل' : 'شاخص هم‌وزن'}`}
              axis={(v) => n(Math.round(v / 1e4) * 1e4)}
              rest={`از ${day(points[0].d)} تا ${day(points[points.length - 1].d)}، ${pct(points[points.length - 1].v / points[0].v - 1)}`}
              read={(p, q) => `${readDay(p.d)}، ${n(p.v)}${q ? `، ${pct(p.v / q.v - 1, 2)}` : ''}`}
            >
              <Seg label="شاخص" options={{ v: 'شاخص کل', e: 'هم‌وزن' }} value={line} onChange={setLine} />
            </LineChart>
            <Spread rows={shares} />
          </div>
          <dl className="facts">
            <div>
              <dt>{total >= 0 ? 'ورود' : 'خروج'} پول حقیقی</dt>
              <dd>{money(Math.abs(total))} تومان</dd>
            </div>
            <div>
              <dt>معاملات سهام</dt>
              <dd>{money(num(sum.stock_value) || 0)} تومان</dd>
            </div>
            <div>
              <dt>دلار آزاد</dt>
              <dd>
                {usd ? `${toman(usd.price)} تومان` : 'بدون داده'} {usd?.change ? <Move value={usd.change} /> : null}
              </dd>
            </div>
            <div>
              <dt>سکه امامی در بورس</dt>
              <dd>
                {money(gold.exchange[1]?.price || 0)} <Move value={gold.exchange[1]?.change} />
              </dd>
            </div>
          </dl>
        </div>
      </div>

      <Guide
        parts={[
          ...(mine.length ? [['mine', 'واچ‌لیست'] as [string, string]] : []),
          ['map', 'نقشه'],
          ['money', 'پول حقیقی'],
          ['movers', 'سهم‌ها'],
          ['gold', 'طلا و صندوق'],
          ['letters', 'خبرها'],
        ]}
      />

      {mine.length ? (
        <Section id="mine" question="واچ‌لیست تو" answer={`${n(mine.length)} نماد را دنبال می‌کنی`} wide>
          <ShareList rows={mine} show={(r) => `${toman(Number(r.price))} تومان`} />
        </Section>
      ) : null}

      <Section
        id="map"
        wide
        question="کدام صنعت‌ها بازار را جابه‌جا کردند؟"
        answer={names}
        tools={<Seg label="رنگ نقشه" options={MAP_MODES} value={mode} onChange={setMode} />}
      >
        <MarketMap
          rows={shares}
          mode={mode}
          picked={pick.symbol}
          onPick={setPick}
          onOpen={(r) => void go(`/s/${encodeURIComponent(r.symbol)}`)}
        />
        <div className="under">
          <Link className="picked" to={`/s/${encodeURIComponent(pick.symbol)}`}>
            <b>{pick.symbol}</b>
            <span>{clean(pick.name)}</span>
            <span>{toman(Number(pick.price))} تومان</span>
            <Move value={pick.change_1d} />
            <span>پول حقیقی {money(net(pick), true)}</span>
            <Print dims={pick.dims} score={pick.composite} preliminary={pick.preliminary} />
            <em>صفحه‌ی نماد</em>
          </Link>
          <MapKey mode={mode} />
        </div>
      </Section>

      <Section
        id="money"
        ground="soft"
        question="پول حقیقی کجا رفت؟"
        answer={`به ${flow[0].name} و ${flow[1].name} آمد، از ${flow[flow.length - 1].name} بیرون رفت`}
        note="خرید منهای فروش افراد حقیقی در هر صنعت. طول خط‌ها در دو طرف یک مقیاس دارد."
      >
        <MoneySides sectors={sectors} />
      </Section>

      <Section
        id="movers"
        wide
        question="کدام سهم‌ها تکان خوردند؟"
        answer={`${n(sum.at_limit_up)} سهم در سقف روز و ${n(sum.at_limit_down)} سهم در کف بسته شدند`}
        tools={<Seg label="فهرست" options={TABS} value={tab} onChange={(k) => glide(() => setTab(k))} />}
      >
        <More key={tab} items={movers} first={8} what="سهم اول">
          {(some) => <ShareList rows={some} show={figure} moves />}
        </More>
        <p className="note">سهم‌هایی با معامله‌ی بیش از 1 میلیارد تومان. شش ستون آبی، شش معیار امتیاز V4 است.</p>
      </Section>

      <Section
        id="gold"
        ground="gold"
        question="طلا و صندوق را گران می‌خری یا ارزان؟"
        answer={`${worth[0].name} ${pct(worth[0].gap, 1, false)} حباب دارد و ${worth[worth.length - 1].name} ${pct(-worth[worth.length - 1].gap, 0, false)} زیر ارزش است`}
        note="ارزش واقعی یعنی طلا یا نقره‌ی پشت هر گواهی، یا دارایی‌های هر واحد صندوق. دایره‌ی توخالی جای روز قبل است. زیر ارزش بودن وعده‌ی سود نیست، چون این فاصله ممکن است سال‌ها بماند."
      >
        <Gaps items={worth} />
      </Section>

      <Section
        id="letters"
        question="چه خبر مهمی آمد؟"
        answer={
          wide.codal.rows[0] ? `اطلاعیه‌های ${jday(wide.codal.rows[0].date_send)} در کدال` : 'اطلاعیه‌ی تازه‌ای نیست'
        }
        note="گزارش‌های تکراری را کنار گذاشته‌ایم تا خبر مهم گم نشود."
      >
        <Letters rows={wide.codal.rows.filter((a) => a.date_send === wide.codal.rows[0].date_send)} />
      </Section>
    </>
  );
}
