// Persian copy with Latin digits. Money arrives in rial; people read toman.
export const LRI = '\u2066';
export const PDI = '\u2069';
const iso = (t: string) => `${LRI}${t}${PDI}`;
const cache = new Map<number, Intl.NumberFormat>();
const nf = (digits: number) => {
  let f = cache.get(digits);
  if (!f) cache.set(digits, (f = new Intl.NumberFormat('en-US', { maximumFractionDigits: digits })));
  return f;
};
export const num = (v: unknown): number | null => {
  if (v === null || v === undefined || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};
export const n = (v: number, digits = 0) => iso(nf(digits).format(v));
export const pct = (v: number, digits = 1, sign = true) => {
  const body = nf(digits).format(Math.abs(v) * 100);
  const mark = body === '0' ? '' : v < 0 ? '−' : sign ? '+' : ''; // a minus is never dropped
  return iso(`${mark}${body}%`);
};
export const toman = (rial: number) => n(rial / 10);
export function money(rial: number, sign = false) {
  const t = Math.abs(rial) / 10;
  const mark = rial < 0 ? '−' : sign && rial > 0 ? '+' : '';
  const [value, unit] =
    t >= 1e12
      ? [nf(t >= 1e14 ? 0 : 1).format(t / 1e12), 'همت']
      : t >= 1e9
        ? [nf(0).format(t / 1e9), 'میلیارد']
        : [nf(0).format(t / 1e6), 'میلیون'];
  return `${iso(mark + value)} ${unit}`;
}
export const tone = (v: number | null | undefined) => (!v ? 'flat' : v > 0 ? 'up' : 'down');

const jf = (o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('fa-IR-u-nu-latn', { timeZone: 'UTC', ...o });
const DAY = jf({ day: 'numeric', month: 'long' });
const WEEK = jf({ weekday: 'long' });
const MONTH = jf({ month: 'long' });
const YEAR = jf({ year: 'numeric' });
const at = (s: string) => new Date(`${s}T00:00:00Z`);
export const day = (s: string) => DAY.format(at(s));
export const weekday = (s: string) => WEEK.format(at(s));
export const monthYear = (s: string) => `${MONTH.format(at(s))} ${YEAR.format(at(s)).replace(/\D/g, '')}`;
export const list = (words: string[]) =>
  words.length < 2 ? words.join('') : `${words.slice(0, -1).join('، ')} و ${words[words.length - 1]}`;
export const clean = (s: string) =>
  s
    .replace(/\u200c/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();

const SECTORS: Record<string, string> = {
  'فراورده‌های نفتی، کک و سوخت هسته‌ای': 'پالایشی',
  'محصولات شیمیایی': 'شیمیایی',
  'شرکت‌های چند رشته‌ای صنعتی': 'چند رشته‌ای',
  'استخراج کانه‌های فلزی': 'معدنی',
  'بانک‌ها و موسسات اعتباری': 'بانک',
  'مواد و محصولات دارویی': 'دارویی',
  سرمایه‌گذاری‌ها: 'سرمایه‌گذاری',
  'سیمان، آهک و گچ': 'سیمان',
  'محصولات غذایی و آشامیدنی به جز قند و شکر': 'غذایی',
  'خودرو و ساخت قطعات': 'خودرو',
  'عرضه برق، گاز، بخار و آب گرم': 'برق و گاز',
  'بیمه و صندوق بازنشستگی به جز تامین اجتماعی': 'بیمه',
  'خرده‌فروشی، به‌استثنای وسایل نقلیه موتوری': 'خرده‌فروشی',
  'خدمات فنی و مهندسی': 'فنی مهندسی',
  'حمل و نقل، انبارداری و ارتباطات': 'حمل و نقل',
  'رایانه و فعالیت‌های وابسته به آن': 'رایانه',
  'سایر محصولات کانی غیرفلزی': 'کانی غیرفلزی',
  'ساخت محصولات فلزی': 'محصولات فلزی',
  'فعالیت‌های کمکی به نهادهای مالی واسط': 'نهادهای مالی',
  'سایر واسطه‌گری‌های مالی': 'واسطه‌گری مالی',
  'انبوه‌سازی، املاک و مستغلات': 'ساختمان',
  'زراعت و خدمات وابسته': 'زراعت',
};
export const sectorName = (s: string | null) => (s ? SECTORS[s] || clean(s) : 'سایر');

const MONTHS = 'فروردین اردیبهشت خرداد تیر مرداد شهریور مهر آبان آذر دی بهمن اسفند'.split(' ');
/** A Solar Hijri date as Codal writes it, 1405-10-09. */
export const jday = (s: string) => {
  const [, m, d] = s.split('-').map(Number);
  return `${n(d)} ${MONTHS[m - 1] ?? ''}`;
};
