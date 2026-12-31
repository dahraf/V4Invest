import { useCallback, useEffect, useState } from 'react';

export type Dims = (number | null)[];
export interface Row {
  instrument_id: string;
  symbol: string;
  name: string;
  sector: string | null;
  instrument_type: string;
  price: string;
  last_trade_date: string;
  value: string | null;
  market_cap: string | null;
  pe: number | null;
  eps: number | null;
  sector_pe: number | null;
  price_to_sales: string | null;
  dims: Dims | null;
  spark: string[] | null;
  preliminary: boolean;
  composite: number | null;
  freshness: string;
  change_1d: number | null;
  change_7d: number | null;
  change_30d: number | null;
  net_individual: string | null;
  low_1y?: string;
  high_1y?: string;
  fund_type?: string;
  at_limit?: 'up' | 'down';
  rank: number;
}
export interface Market {
  summary: {
    advancers: number;
    decliners: number;
    unchanged: number;
    net_individual: string;
    stock_value: string;
    at_limit_up: number;
    at_limit_down: number;
    full_scores: number;
    last_trade_date: string;
  };
  rows: Row[];
}
export interface Notice {
  tracing_no: string;
  l18: string;
  title: string;
  date_send: string;
  time_send: string;
  link: string;
}
export interface Markets {
  indices: {
    day: string;
    tse: { index: number; index_change: number; index_equalWeight: number; index_equalWeight_change: number };
    tse_history: { d: string; v: number; e?: number }[];
  };
  codal: { rows: Notice[] };
}
export interface Nav {
  day: string;
  time: string;
  nav: number;
  price: number;
  bubble: number;
  history: { d: string; v: number }[];
}
export interface Gold {
  exchange: {
    title: string;
    price: number;
    change: number;
    bubble: number | null;
    history: { d: string; v: number; f: number | null }[];
  }[];
  street:
    { code: string; title: string; price: number; change: number | null; history: { d: string; v: number }[] }[] | null;
  nav: Record<string, Nav>;
}
export interface Found {
  file: string;
  symbol: string;
  name: string;
  sector: string | null;
  type: string;
  k_symbol: string;
  k_names: string[];
}
export interface Fact {
  value: string;
  period_end: string;
  period_months?: number;
}
export interface Dossier {
  instrument_id: string;
  identity: { symbol: string; name: string; market: string | null; sector: string | null; instrument_type: string };
  score: {
    composite: number | null;
    preliminary: boolean;
    metrics: Record<string, { value: number; score: number | null; method: string }>;
  } | null;
  fundamentals: Record<string, (Fact & { basis?: Fact[] }) | null>;
  quote: { yesterday_close?: string | null } | null;
  chart: { d: string; c: string; v?: string }[];
  flow_days: { d: string; n: number }[];
  holders: { holders: { name: string; percent: string }[] } | null;
  codal: Notice[] | null;
  options: { l18: string; type: string; price_strike: number; day_remain: number | null; pc: number }[] | null;
}

const BASE = import.meta.env.VITE_PREVIEW ? './data/' : `${import.meta.env.BASE_URL}data/`;
const store = new Map<string, Promise<unknown>>();
const read = (name: string): Promise<unknown> =>
  fetch(`${BASE}${name}.json`).then((r) => {
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  });
/** The preview may hold only a few hundred files, so its dossiers travel in 24 packs. */
const PACKED = Boolean(import.meta.env.VITE_PREVIEW);
async function unpack(file: string) {
  const pack = [...file].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 24, 0);
  const found = ((await load(`pack/${pack}`)) as Record<string, unknown>)[file];
  if (!found) throw new Error('missing');
  return found;
}
export function load<T>(name: string): Promise<T> {
  let p = store.get(name);
  if (!p) {
    p = PACKED && name.startsWith('dossier/') ? unpack(name.slice(8)) : read(name);
    store.set(name, p);
    p.catch(() => store.delete(name)); // a failed read may be tried again
  }
  return p as Promise<T>;
}

export type State<T> = { status: 'loading' } | { status: 'error'; retry: () => void } | { status: 'ready'; data: T };
export function useLoad<T>(key: string, get: () => Promise<T>): State<T> {
  const [state, setState] = useState<{ key: string; value: State<T> }>({ key: '', value: { status: 'loading' } });
  const [turn, setTurn] = useState(0);
  const retry = useCallback(() => setTurn((t) => t + 1), []);
  useEffect(() => {
    let live = true;
    setState({ key, value: { status: 'loading' } });
    get().then(
      (data) => live && setState({ key, value: { status: 'ready', data } }),
      () => live && setState({ key, value: { status: 'error', retry } }),
    );
    return () => {
      live = false;
    };
    // `get` is rebuilt on every render; `key` names what it reads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, turn]);
  return state.key === key ? state.value : { status: 'loading' };
}

const WATCH = 'v4invest.watch';
const listeners = new Set<() => void>();
const readWatch = (): string[] => {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(WATCH) || '[]');
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
};
let watched = readWatch();
export function useWatch() {
  const [, tick] = useState(0);
  useEffect(() => {
    const f = () => tick((t) => t + 1);
    listeners.add(f);
    return () => void listeners.delete(f);
  }, []);
  const toggle = (symbol: string) => {
    watched = watched.includes(symbol) ? watched.filter((s) => s !== symbol) : [...watched, symbol];
    try {
      localStorage.setItem(WATCH, JSON.stringify(watched));
    } catch {
      // Private browsing: the list lasts for this visit only.
    }
    listeners.forEach((f) => f());
  };
  return { watched, toggle };
}
