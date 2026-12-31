import { flushSync } from 'react-dom';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { pct, tone } from './format';
import type { Dims, Row } from './data';

export const DIMENSIONS = ['روند', 'کم‌ریسکی', 'نقدشوندگی', 'ارزندگی', 'کیفیت سود', 'پول حقیقی'];
export const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

/** Run a state change as one short transition, where the browser can. */
export function glide(change: () => void) {
  if (reduced() || !document.startViewTransition) return change();
  // Frames do not run while the browser waits for the change, so React must apply it at once.
  const run = document.startViewTransition(() => flushSync(change));
  run.ready.catch(() => undefined); // a skipped animation still shows the result
}

export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const box = new ResizeObserver(([e]) => setWidth(Math.round(e.contentRect.width)));
    box.observe(ref.current);
    return () => box.disconnect();
  }, []);
  return [ref, width] as const;
}

/** A move always carries its sign and an arrow, so it never depends on colour alone. */
export function Move({ value, digits = 1 }: { value: number | null | undefined; digits?: number }) {
  if (value === null || value === undefined) return <span className="move flat">بدون داده</span>;
  return (
    <span className={`move ${tone(value)}`}>
      <svg viewBox="0 0 10 10" aria-hidden="true">
        {value ? <path d={value > 0 ? 'M5 1.5 9.2 8.5H.8z' : 'M5 8.5.8 1.5h8.4z'} /> : <path d="M1 4h8v2H1z" />}
      </svg>
      {pct(value, digits)}
    </span>
  );
}

export function Seg<K extends string>({
  label,
  options,
  value,
  onChange,
  disabled,
}: {
  label: string;
  options: Record<K, string>;
  value: K;
  onChange: (k: K) => void;
  disabled?: K[];
}) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {(Object.keys(options) as K[]).map((k) => (
        <button
          key={k}
          type="button"
          aria-pressed={k === value}
          disabled={disabled?.includes(k)}
          onClick={() => onChange(k)}
        >
          {options[k]}
        </button>
      ))}
    </div>
  );
}

/** The V4 score at row size: six columns, one per measure; a gap means no data yet. */
export function Print({
  dims,
  score,
  preliminary,
}: {
  dims: Dims | null;
  score: number | null;
  preliminary?: boolean;
}) {
  if (!dims || score === null) return <span className="print none">بدون امتیاز</span>;
  return (
    <span
      className="print"
      title={DIMENSIONS.map((d, i) => `${d}: ${dims[i] === null ? 'داده ندارد' : Math.round(dims[i])}`).join('، ')}
    >
      <svg viewBox="0 0 41 20" aria-hidden="true">
        {dims.map((v, i) =>
          v === null ? (
            <rect key={i} x={i * 7} y="19" width="5" height="1" className="gap" />
          ) : (
            <rect key={i} x={i * 7} y={20 - Math.max(2, v / 5)} width="5" height={Math.max(2, v / 5)} rx="1" />
          ),
        )}
      </svg>
      <b>{preliminary ? 'اولیه' : Math.round(score)}</b>
    </span>
  );
}

export function LimitTag({ row }: { row: Pick<Row, 'at_limit' | 'freshness'> }) {
  if (row.freshness !== 'fresh') return <span className="tag idle">متوقف</span>;
  if (row.at_limit === 'up') return <span className="tag up">سقف روز</span>;
  if (row.at_limit === 'down') return <span className="tag down">کف روز</span>;
  return null;
}

export function Spark({ values, up }: { values: number[]; up: boolean }) {
  if (values.length < 5) return <span className="spark" />;
  const lo = Math.min(...values);
  const span = Math.max(...values) - lo || 1;
  const d = values
    .map((v, i) => `${i ? 'L' : 'M'}${(i / (values.length - 1)) * 76 + 2} ${26 - ((v - lo) / span) * 22}`)
    .join('');
  return (
    <svg className={`spark ${up ? 'up' : 'down'}`} viewBox="0 0 80 30" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

export function Star({ on, name, onToggle }: { on: boolean; name: string; onToggle: () => void }) {
  return (
    <button type="button" className="star" aria-pressed={on} aria-label={`${name} در واچ‌لیست`} onClick={onToggle}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="m12 3.2 2.7 5.7 6.2.8-4.600 4.300 1.200 6.200L12 17.200l-5.500 3 1.200-6.200L3.100 9.700l6.200-.8z" />
      </svg>
    </button>
  );
}

export function Section({
  id,
  ground = 'plain',
  question,
  answer,
  note,
  wide,
  tools,
  children,
}: {
  id: string;
  ground?: 'plain' | 'soft' | 'gold';
  question: string;
  answer: ReactNode;
  note?: ReactNode;
  wide?: boolean;
  tools?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section id={id} className={`ground ${ground}`} aria-labelledby={`${id}-h`}>
      <div className={wide ? 'in stack' : 'in pair'}>
        <header className="say">
          <div>
            <p className="ask">{question}</p>
            <h2 id={`${id}-h`}>{answer}</h2>
            {note ? <p className="note">{note}</p> : null}
          </div>
          {tools}
        </header>
        <div className="proof">{children}</div>
      </div>
    </section>
  );
}

/** Where am I on this long page, and one tap to any part of it. Stays under the header. */
export function Guide({ parts, lead }: { parts: [string, string][]; lead?: ReactNode }) {
  const [at, setAt] = useState('');
  const bar = useRef<HTMLDivElement>(null);
  const ids = parts.map((p) => p[0]).join();
  useEffect(() => {
    // Measured by hand: an IntersectionObserver ignores its margins inside another site's frame.
    let wait = 0;
    const look = () => {
      wait = 0;
      const line = Math.min(innerHeight * 0.4, 240); // the part under the header, on any screen height
      const end = scrollY > 0 && scrollY + innerHeight >= document.documentElement.scrollHeight - 4;
      const parts = ids.split(',');
      setAt(
        (end
          ? parts
          : parts.filter((id) => (document.getElementById(id)?.getBoundingClientRect().top ?? 1e9) <= line)
        ).at(-1) || '',
      );
    };
    const later = () => {
      wait ||= requestAnimationFrame(look);
    };
    look();
    addEventListener('scroll', later, { passive: true });
    addEventListener('resize', later);
    return () => {
      cancelAnimationFrame(wait);
      removeEventListener('scroll', later);
      removeEventListener('resize', later);
    };
  }, [ids]);
  useEffect(() => {
    const row = bar.current;
    const on = row?.querySelector<HTMLElement>('[aria-current]');
    if (row && on) row.scrollTo({ left: on.offsetLeft - (row.clientWidth - on.offsetWidth) / 2 });
  }, [at]);
  return (
    <nav className="guide" aria-label="بخش‌های این صفحه">
      <div className="in">
        {lead ? <p>{lead}</p> : null}
        <div ref={bar}>
          {parts.map(([id, name]) => (
            <button
              key={id}
              type="button"
              aria-current={at === id || undefined}
              onClick={() =>
                document.getElementById(id)?.scrollIntoView({ behavior: reduced() ? 'auto' : 'smooth', block: 'start' })
              }
            >
              {name}
            </button>
          ))}
        </div>
      </div>
    </nav>
  );
}

/** The first few of a list, and a button that says how many there are and shows them all. */
export function More<T>({
  items,
  first,
  what,
  count = items.length,
  children,
}: {
  items: T[];
  first: number;
  what: string;
  count?: number;
  children: (shown: T[]) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      {children(open ? items : items.slice(0, first))}
      {items.length > first ? (
        <button type="button" className="more" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? 'نمایش کمتر' : `نمایش هر ${count} ${what}`}
        </button>
      ) : null}
    </>
  );
}

export function Skeleton({ label }: { label: string }) {
  return (
    <div className="skeleton" role="status" aria-label={label}>
      <div className="hero">
        <div className="in">
          <i style={{ width: '46%', height: 44 }} />
          <i style={{ width: '72%', height: 18 }} />
          <i style={{ height: 260 }} />
        </div>
      </div>
      <div className="in">
        <i style={{ width: '32%', height: 30 }} />
        <i style={{ height: 340 }} />
      </div>
    </div>
  );
}

export function Notice({ title, text, action }: { title: string; text: string; action?: ReactNode }) {
  return (
    <div className="in notice" role="status">
      <svg viewBox="0 0 120 60" aria-hidden="true">
        {[34, 20, 46, 12, 28, 40].map((h, i) => (
          <rect key={i} x={i * 20 + 3} y={58 - h} width="14" height={h} rx="3" />
        ))}
        <path d="M0 59h120" />
      </svg>
      <h1>{title}</h1>
      <p>{text}</p>
      {action}
    </div>
  );
}
export const Failed = ({ retry }: { retry: () => void }) => (
  <Notice
    title="داده‌ها باز نشد"
    text="اتصال اینترنت را بررسی کن و دوباره بزن. چیزی از واچ‌لیستت پاک نشده است."
    action={
      <button type="button" className="primary" onClick={retry}>
        دوباره
      </button>
    }
  />
);
