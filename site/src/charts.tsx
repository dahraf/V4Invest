import { useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { Link } from 'react-router';
import { day, money, monthYear, n, num, pct, sectorName, weekday } from './format';
import type { Row } from './data';
import { More, useWidth } from './ui';

export interface Point {
  d: string;
  v: number;
  volume?: number;
}
const time = (d: string) => Date.parse(`${d}T00:00:00Z`);

/** One line over time on the lapis ground. Drawn once on arrival; the crosshair reads any day. */
export function LineChart({
  points,
  height,
  label,
  axis,
  read,
  marks = [],
  shut,
  rest,
  children,
}: {
  points: Point[];
  height: number;
  label: string;
  axis: (v: number) => string;
  read: (p: Point, previous: Point | undefined) => string;
  marks?: { d: string; text: string }[];
  /** Names a long stretch without trading, which is dotted rather than drawn as a price. */
  shut?: string;
  /** What the line says as a whole, until a day is pointed at. */
  rest: string;
  children?: React.ReactNode;
}) {
  const [box, W] = useWidth<HTMLDivElement>();
  const [at, setAt] = useState<number | null>(null);
  const wide = points.length ? axis(Math.max(...points.map((p) => p.v))).length > 10 : false; // two marks are invisible
  const g = useMemo(() => {
    if (!W || points.length < 2) return null;
    const right = wide ? 88 : W < 600 ? 58 : 76;
    const hasVolume = points.some((p) => p.volume);
    const base = height - 28;
    const floor = hasVolume ? base - 44 : base;
    const lo = Math.min(...points.map((p) => p.v));
    const hi = Math.max(...points.map((p) => p.v));
    const t0 = time(points[0].d);
    const span = time(points[points.length - 1].d) - t0 || 1;
    const x = (d: string) => 6 + ((time(d) - t0) / span) * (W - right - 14);
    const y = (v: number) => floor - 10 - ((v - lo) / (hi - lo || 1)) * (floor - 30);
    const top = Math.max(...points.map((p) => p.volume || 0)) || 1;
    const away = (i: number) => Boolean(shut) && i > 0 && time(points[i].d) - time(points[i - 1].d) > 21 * 864e5;
    const spot = (i: number) => `${x(points[i].d).toFixed(1)} ${y(points[i].v).toFixed(1)}`;
    const path = points.map((_, i) => `${i && !away(i) ? 'L' : 'M'}${spot(i)}`).join('');
    const area = points.map((_, i) => `${i ? 'L' : 'M'}${spot(i)}`).join('');
    const gaps = points.flatMap((p, i) =>
      away(i)
        ? [
            {
              d: `M${spot(i - 1)}L${spot(i)}`,
              x: (x(points[i - 1].d) + x(p.d)) / 2,
              y: Math.min(y(points[i - 1].v), y(p.v)),
            },
          ]
        : [],
    );
    return { right, base, floor, lo, hi, x, y, top, path, area, gaps, hasVolume };
  }, [W, points, height, shut, wide]);
  const last = points.length - 1;
  const move = (e: PointerEvent) => {
    if (!g) return;
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
    let best = 0;
    points.forEach((p, i) => {
      if (Math.abs(g.x(p.d) - px) < Math.abs(g.x(points[best].d) - px)) best = i;
    });
    setAt(best);
  };
  const cur = points[at ?? last];
  const long = points.length > 1 && time(points[last].d) - time(points[0].d) > 100 * 864e5;
  const mark = marks.find((m) => m.d === cur?.d);
  return (
    <div className="linechart">
      <div className="tools">
        {children}
        <output>{at !== null && cur ? `${read(cur, points[at - 1])}${mark ? `، ${mark.text}` : ''}` : rest}</output>
      </div>
      <div
        ref={box}
        style={{ height }}
        role="group"
        aria-label={`${label}، با کلیدهای چپ و راست روز به روز بخوان`}
        tabIndex={0}
        onPointerMove={move}
        onPointerDown={move}
        onPointerLeave={() => setAt(null)}
        onBlur={() => setAt(null)}
        onKeyDown={(e) => {
          const by = e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0;
          if (!by) return;
          e.preventDefault();
          setAt((i) => Math.max(0, Math.min(last, (i ?? last) + by)));
        }}
      >
        {g ? (
          <svg
            key={`${points[0].d}${points.length}${label}`}
            viewBox={`0 0 ${W} ${height}`}
            height={height}
            role="img"
            aria-label={label}
          >
            {[0, 0.5, 1].map((f) => {
              const v = g.lo + (g.hi - g.lo) * f;
              return (
                <g key={f}>
                  <path className="grid" d={`M0 ${g.y(v)}H${W - g.right}`} />
                  <text x={W - g.right + 10} y={g.y(v) + 4}>
                    {axis(v)}
                  </text>
                </g>
              );
            })}
            {g.hasVolume
              ? points.map((p) => {
                  const h = ((p.volume || 0) / g.top) * 38;
                  return (
                    <rect
                      key={p.d}
                      className="volume"
                      x={g.x(p.d) - 1}
                      y={g.base - h}
                      width={Math.max(1.5, (W - g.right) / points.length - 2)}
                      height={h}
                    />
                  );
                })
              : null}
            <path className="wash" d={`${g.area}L${g.x(points[last].d)} ${g.floor}L${g.x(points[0].d)} ${g.floor}Z`} />
            <path className="line" d={g.path} pathLength={1} />
            {g.gaps.map((q) => (
              <g key={q.d}>
                <path className="shut" d={q.d} />
                <text x={q.x} y={q.y - 12} textAnchor="middle">
                  {shut}
                </text>
              </g>
            ))}
            {marks.map((m) => {
              const p = points.find((q) => q.d >= m.d) ?? points[last];
              return <circle key={m.d + m.text} className="event" cx={g.x(p.d)} cy={g.y(p.v)} r="5" />;
            })}
            {[0, Math.floor(last / 2), last].map((i, j) =>
              j === 1 && W < 330 ? null : (
                <text key={j} x={g.x(points[i].d)} y={height - 6} textAnchor={(['start', 'middle', 'end'] as const)[j]}>
                  {`\u2067${long ? monthYear(points[i].d) : day(points[i].d)}\u2069`}
                </text>
              ),
            )}
            {at !== null ? <path className="hair" d={`M${g.x(cur.d)} 4V${g.base}`} /> : null}
            <circle className="dot" cx={g.x(cur.d)} cy={g.y(cur.v)} r="5.5" />
          </svg>
        ) : null}
      </div>
    </div>
  );
}
export const readDay = (d: string) => `${weekday(d)} ${day(d)}`;

/** How the day was spread over shares: the shape says more than "491 up, 301 down". */
export function Spread({ rows }: { rows: Row[] }) {
  const edges = [-Infinity, -0.04, -0.03, -0.02, -0.01, 0, 1e-9, 0.01, 0.02, 0.03, 0.04, Infinity];
  const names = [-0.04, 0, -0.02, 0, 0, 0, 0, 0, 0.02, 0, 0.04];
  const bins = edges.slice(0, -1).map((lo, i) => {
    const hi = edges[i + 1];
    return rows.filter((r) => {
      const c = r.change_1d;
      if (c === null) return false;
      return i === 5 ? c === 0 : i < 5 ? c >= lo && c < hi : c > (i === 6 ? 0 : lo) && c <= hi;
    }).length;
  });
  const top = Math.max(...bins);
  const down = bins.slice(0, 5).reduce((a, b) => a + b, 0);
  const up = bins.slice(6).reduce((a, b) => a + b, 0);
  return (
    <figure className="spread">
      <figcaption>
        <span className="down">
          <b>{n(down)}</b> سهم منفی
        </span>
        <span className="up">
          <b>{n(up)}</b> سهم مثبت
        </span>
      </figcaption>
      <div role="img" aria-label={`${down} سهم منفی، ${bins[5]} بی‌تغییر، ${up} سهم مثبت`}>
        {bins.map((b, i) => (
          <span key={i} className={i < 5 ? 'down' : i === 5 ? 'flat' : 'up'}>
            {i === 0 || i === 10 ? <em>{n(b)}</em> : null}
            <i style={{ height: `${Math.max(1.5, (b / top) * 74)}%` }} />
            <small>{names[i] ? pct(names[i], 0) : i === 5 ? n(0) : ''}</small>
          </span>
        ))}
      </div>
    </figure>
  );
}

interface Cell<T> {
  item: T;
  x: number;
  y: number;
  w: number;
  h: number;
}
function squarify<T>(items: { item: T; v: number }[], x: number, y: number, w: number, h: number): Cell<T>[] {
  const list = items.filter((i) => i.v > 0).sort((a, b) => b.v - a.v);
  const total = list.reduce((a, i) => a + i.v, 0);
  const out: Cell<T>[] = [];
  if (!total || w <= 0 || h <= 0) return out;
  const k = (w * h) / total;
  let i = 0;
  while (i < list.length) {
    const side = Math.min(w, h);
    let row: number[] = [];
    let sum = 0;
    let best = Infinity;
    const start = i;
    while (i < list.length) {
      const a = list[i].v * k;
      const s = sum + a;
      const next = [...row, a];
      const worst = Math.max(...next.map((q) => Math.max((side * side * q) / (s * s), (s * s) / (side * side * q))));
      if (worst > best) break;
      row = next;
      sum = s;
      best = worst;
      i++;
    }
    const thick = sum / side;
    let o = 0;
    row.forEach((a, j) => {
      const len = a / thick;
      out.push(
        w >= h
          ? { item: list[start + j].item, x, y: y + o, w: thick, h: len }
          : { item: list[start + j].item, x: x + o, y, w: len, h: thick },
      );
      o += len;
    });
    if (w >= h) {
      x += thick;
      w -= thick;
    } else {
      y += thick;
      h -= thick;
    }
  }
  return out;
}

export type MapMode = 'd' | 'w' | 'm' | 'net' | 'score';
export const MAP_MODES: Record<MapMode, string> = {
  d: 'امروز',
  w: 'هفته',
  m: 'ماه',
  net: 'پول حقیقی',
  score: 'امتیاز V4',
};
const FULL: Record<MapMode, number> = { d: 0.03, w: 0.1, m: 0.25, net: 0.2, score: 25 };
export function mapValue(r: Row, mode: MapMode): number | null {
  if (mode === 'd') return r.change_1d;
  if (mode === 'w') return r.change_7d;
  if (mode === 'm') return r.change_30d;
  if (mode === 'net') {
    const v = num(r.value);
    const net = num(r.net_individual);
    return v && net !== null ? net / v : null;
  }
  return r.composite === null || r.preliminary ? null : r.composite - 50;
}
const mapText = (r: Row, mode: MapMode) => {
  const v = mapValue(r, mode);
  return v === null ? '' : mode === 'score' ? n(Math.round(v + 50)) : pct(v);
};
const step = (v: number | null, mode: MapMode) => {
  if (v === null) return 'x';
  const s = Math.max(-4, Math.min(4, Math.round((v / FULL[mode]) * 4)));
  return s === 0 && v !== 0 && Math.abs(v / FULL[mode]) > 0.06 ? (v > 0 ? '1' : '-1') : String(s);
};

export function MarketMap({
  rows,
  mode,
  onPick,
  onOpen,
  picked,
}: {
  rows: Row[];
  mode: MapMode;
  onPick: (r: Row) => void;
  onOpen: (r: Row) => void;
  picked: string;
}) {
  const [box, W] = useWidth<HTMLDivElement>();
  const small = W < 620;
  const H = small ? 600 : 640;
  const tiles = useMemo(() => {
    if (!W) return [];
    const sectors = new Map<string, Row[]>();
    for (const r of rows) {
      const key = r.sector || '';
      const held = sectors.get(key);
      if (held) held.push(r);
      else sectors.set(key, [r]);
    }
    const cap = (r: Row) => num(r.market_cap) || 0;
    const groups = [...sectors]
      .map(([key, rs]) => ({ item: { key, rs }, v: rs.reduce((a, r) => a + cap(r), 0) }))
      .sort((a, b) => b.v - a.v)
      .slice(0, small ? 9 : 18);
    return squarify(groups, 0, 0, W, H).map((g) => {
      const head = g.h > 56 && g.w > 56 ? 22 : 0;
      const shares = [...g.item.rs].sort((a, b) => cap(b) - cap(a)).slice(0, small ? 7 : 16);
      return {
        ...g,
        head,
        cells: squarify(
          shares.map((item) => ({ item, v: cap(item) })),
          g.x + 1.5,
          g.y + head,
          g.w - 5,
          g.h - head - 5,
        ),
      };
    });
  }, [rows, W, H, small]);
  const tapped = useRef('');
  const armed = (symbol: string) => {
    const again = tapped.current === symbol;
    tapped.current = symbol;
    return again;
  };
  // One tab stop for the whole map; the arrows go to the nearest share on that side.
  const walk = (e: KeyboardEvent) => {
    const way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!way) return;
    e.preventDefault();
    const all = tiles.flatMap((t) => t.cells).map((c) => ({ r: c.item, x: c.x + c.w / 2, y: c.y + c.h / 2 }));
    const from = all.find((c) => c.r.symbol === picked);
    if (!from) return;
    const far = (c: (typeof all)[0]) => {
      const along = (c.x - from.x) * way[0] + (c.y - from.y) * way[1];
      const aside = Math.abs((c.x - from.x) * way[1]) + Math.abs((c.y - from.y) * way[0]);
      return along > 1 ? along + aside * 2 : Infinity;
    };
    const next = all.reduce((a, c) => (far(c) < far(a) ? c : a), from);
    if (next !== from)
      box.current?.querySelector<HTMLElement>(`[data-id="${CSS.escape(next.r.instrument_id)}"]`)?.focus();
  };
  return (
    <div
      className="map"
      ref={box}
      style={{ height: H }}
      role="group"
      aria-label="نقشه‌ی بازار، با کلیدهای جهت حرکت کن"
      onKeyDown={walk}
    >
      {tiles.map((g) => (
        <div key={g.item.key}>
          {g.head ? (
            <span className="sector" style={{ left: g.x + 1, top: g.y, width: g.w - 6 }}>
              {sectorName(g.item.key)}
            </span>
          ) : null}
          {g.cells.map(({ item: r, x, y, w, h }) => {
            const size = Math.min(26, w / (r.symbol.length * 0.72 + 1), h / 2.6);
            const text = mapText(r, mode);
            return (
              <button
                key={r.instrument_id}
                type="button"
                data-step={step(mapValue(r, mode), mode)}
                aria-pressed={picked === r.symbol}
                aria-label={`${r.symbol} ${text || 'بدون داده'}`}
                style={{
                  left: x,
                  top: y,
                  width: Math.max(1, w - 2),
                  height: Math.max(1, h - 2),
                  fontSize: size >= 10 ? size : 0,
                }}
                data-id={r.instrument_id}
                tabIndex={picked === r.symbol ? 0 : -1}
                onFocus={() => onPick(r)}
                onClick={(e) => {
                  // A finger first shows the share below the map; its bar, or a second tap, opens the page.
                  const touch = (e.nativeEvent as globalThis.PointerEvent).pointerType === 'touch';
                  if (touch && !armed(r.symbol)) onPick(r);
                  else onOpen(r);
                }}
                onPointerEnter={(e) => e.pointerType === 'mouse' && onPick(r)}
              >
                {size >= 10 ? <b>{r.symbol}</b> : null}
                {size > 11 && h > size * 2.9 ? (
                  <span style={{ fontSize: Math.max(11, size * 0.7) }}>{text}</span>
                ) : null}
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}
export function MapKey({ mode }: { mode: MapMode }) {
  const ends =
    mode === 'score'
      ? ['ضعیف', 'قوی']
      : mode === 'net'
        ? ['خروج پول', 'ورود پول']
        : [pct(-FULL[mode], 0), pct(FULL[mode], 0)];
  return (
    <div className="mapkey" aria-hidden="true">
      <span>{ends[1]}</span>
      {[4, 3, 2, 1, 0, -1, -2, -3, -4].map((s) => (
        <i key={s} data-step={s} />
      ))}
      <span>{ends[0]}</span>
    </div>
  );
}

/** Money in on one side, money out on the other, on one scale. */
export function MoneySides({ sectors }: { sectors: { name: string; net: number }[] }) {
  const sorted = [...sectors].sort((a, b) => b.net - a.net);
  const into = sorted.filter((s) => s.net > 0);
  const out = sorted.filter((s) => s.net < 0).reverse();
  const top = Math.max(into[0]?.net || 0, -(out[0]?.net || 0)) || 1;
  const side = (title: string, all: { name: string; net: number }[], kind: 'up' | 'down', count: number) => (
    <div className={`side ${kind}`}>
      <h3>
        <span>
          {title} <small>{all.length} صنعت</small>
        </span>{' '}
        <b>{money(all.reduce((a, s) => a + Math.abs(s.net), 0))}</b>
      </h3>
      <ul>
        {all.slice(0, count).map((s) => (
          <li key={s.name}>
            <span>{s.name}</span>
            <b>{money(Math.abs(s.net))}</b>
            <i style={{ width: `${(Math.abs(s.net) / top) * 100}%` }} />
          </li>
        ))}
      </ul>
    </div>
  );
  // One button for both sides, so they stay level.
  const rows = Array.from({ length: Math.max(into.length, out.length) }, (_, i) => i);
  return (
    <More items={rows} first={5} what="صنعت" count={into.length + out.length}>
      {(shown) => (
        <div className="sides">
          {side('وارد شد', into, 'up', shown.length)}
          {side('بیرون رفت', out, 'down', shown.length)}
        </div>
      )}
    </More>
  );
}

/** Price against real worth: the middle line is worth, the dot is today's price. */
export function Gaps({
  items,
}: {
  items: { name: string; price: string; gap: number; before?: number; to?: string }[];
}) {
  const lo = Math.min(-0.05, ...items.map((i) => i.gap)) * 1.08;
  const hi = Math.max(0.05, -lo * 0.32, ...items.map((i) => i.gap * 1.15)); // room to name both sides
  const x = (v: number) => ((v - lo) / (hi - lo)) * 100;
  return (
    <div className="gaps">
      <p className="gapkey" style={{ '--zero': `${x(0)}%` } as React.CSSProperties}>
        <span>ارزان‌تر از ارزش</span>
        <b>ارزش واقعی</b>
        <span>حباب</span>
      </p>
      <ul>
        {items.map((i) => (
          <li key={i.name}>
            <span className="who">
              <b>{i.to ? <Link to={i.to}>{i.name}</Link> : i.name}</b>
              <small>{i.price}</small>
            </span>
            <span className="track" style={{ '--zero': `${x(0)}%` } as React.CSSProperties}>
              <i style={{ left: `${Math.min(x(0), x(i.gap))}%`, width: `${Math.abs(x(i.gap) - x(0))}%` }} />
              {i.before === undefined ? null : <s style={{ left: `${x(i.before)}%` }} title="روز قبل" />}
              <u style={{ left: `${x(i.gap)}%` }} />
            </span>
            <b className="gap">{pct(i.gap)}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}
