import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { load, useLoad, type Found, type Market } from './data';
import { clean, toman } from './format';
import { LimitTag, Move } from './ui';

const fold = (s: string) =>
  s
    .toLowerCase()
    .replace(/ي/g, 'ی')
    .replace(/ك/g, 'ک')
    .replace(/[\u200c\s]+/g, ' ')
    .trim();
const TYPES: Record<string, string> = { stock: 'سهم', fund: 'صندوق', rights: 'حق تقدم', certificate: 'گواهی کالا' };

export default function Search({ onClose }: { onClose: () => void }) {
  const box = useRef<HTMLDialogElement>(null);
  const go = useNavigate();
  const [text, setText] = useState('');
  const [at, setAt] = useState(0);
  const state = useLoad('search', () => Promise.all([load<Found[]>('search'), load<Market>('market-balanced')]));
  useEffect(() => box.current?.showModal(), []);
  const rows = useMemo(
    () => new Map(state.status === 'ready' ? state.data[1].rows.map((r) => [r.symbol, r]) : []),
    [state],
  );
  const hits = useMemo(() => {
    if (state.status !== 'ready') return [];
    const q = fold(text);
    const known = state.data[0].filter((f) => rows.has(f.symbol));
    const rank = (f: Found) => rows.get(f.symbol)?.rank ?? 9999;
    if (!q)
      return known
        .filter((f) => f.type === 'stock')
        .sort((a, b) => rank(a) - rank(b))
        .slice(0, 7);
    const score = (f: Found) => {
      const s = fold(f.symbol);
      if (s === q) return 0;
      if (s.startsWith(q)) return 1;
      if (f.k_names.some((k) => fold(k).startsWith(q))) return 2;
      if (s.includes(q)) return 3;
      return f.k_names.some((k) => fold(k).includes(q)) ? 4 : 9;
    };
    return (
      known
        .map((f) => ({ f, s: score(f) }))
        .filter((x) => x.s < 9)
        // a company before the many funds named after its industry
        .map((x) => ({ f: x.f, s: x.s && x.f.type !== 'stock' ? x.s + 1.5 : x.s }))
        .sort((a, b) => a.s - b.s || rank(a.f) - rank(b.f))
        .slice(0, 9)
        .map((x) => x.f)
    );
  }, [state, rows, text]);
  const open = (f?: Found) => {
    if (!f) return;
    onClose();
    void go(`/s/${encodeURIComponent(f.symbol)}`, { viewTransition: true });
  };
  return (
    <dialog
      ref={box}
      className="finder"
      aria-label="جست‌وجوی نماد"
      onClose={onClose}
      onClick={(e) => e.target === box.current && onClose()}
    >
      <div>
        <input
          type="search"
          autoFocus
          value={text}
          placeholder="نام نماد یا شرکت"
          aria-label="نام نماد یا شرکت"
          role="combobox"
          aria-expanded="true"
          aria-controls="hits"
          aria-activedescendant={hits[at] ? `hit${at}` : undefined}
          onChange={(e) => {
            setText(e.target.value);
            setAt(0);
          }}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
              e.preventDefault();
              setAt((i) => Math.max(0, Math.min(hits.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1))));
            } else if (e.key === 'Enter') open(hits[at]);
            else if (e.key === 'Escape') onClose();
          }}
        />
        {!text ? <p className="note">بزرگ‌ترین‌های بازار</p> : null}
        <ul id="hits" role="listbox">
          {hits.map((f, i) => {
            const r = rows.get(f.symbol);
            return (
              <li
                key={f.file}
                id={`hit${i}`}
                role="option"
                aria-selected={i === at}
                onClick={() => open(f)}
                onPointerEnter={() => setAt(i)}
              >
                <span className="who">
                  <b>
                    {f.symbol} {r ? <LimitTag row={r} /> : null}
                  </b>
                  <small>
                    {TYPES[f.type] || 'نماد'}، {clean(f.name)}
                  </small>
                </span>
                {r ? (
                  <>
                    <span className="fig">{toman(Number(r.price))}</span>
                    <Move value={r.change_1d} />
                  </>
                ) : null}
              </li>
            );
          })}
        </ul>
        {state.status === 'ready' && !hits.length ? (
          <p className="note">چیزی با «{text}» پیدا نشد. نام کوتاه‌تر را امتحان کن.</p>
        ) : null}
        {state.status === 'loading' ? <p className="note">فهرست نمادها در حال باز شدن است.</p> : null}
        {state.status === 'error' ? <p className="note">فهرست نمادها باز نشد. اتصال اینترنت را بررسی کن.</p> : null}
      </div>
    </dialog>
  );
}
