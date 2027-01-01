// Keeps the design system whole: sizes, spaces, corners, weights and colours come from the tokens in style.css.
import { readFileSync } from 'node:fs';

const css = readFileSync(new URL('./src/style.css', import.meta.url), 'utf8');
const rules = css.slice(css.indexOf('*,\n::before'));
const first = css.slice(0, css.indexOf('*,\n::before')).split('\n').length;
const raw = [
  [/^\s*font-size:.*\d(px|rem)/, 'a font size outside the scale'],
  [
    /^\s*(margin|padding|gap|row-gap|column-gap)[a-z-]*:(?!.*(200px|76px)).*?(?<![\d.])([3-9]|\d{2,})(\.\d+)?px/,
    'a space off the 4-point grid',
  ],
  [/^\s*border-radius:.*\dpx/, 'a corner outside the tokens'],
  [/^\s*font-weight: (?!400)\d/, 'a weight outside the tokens'],
  [/^\s*z-index: \d/, 'a layer outside the tokens'],
  [/^\s*(?!--)[a-z-]+:.*#[0-9a-f]{3,8}\b/i, 'a colour outside the tokens'],
];
const bad = rules
  .split('\n')
  .flatMap((l, i) => raw.filter(([t]) => t.test(l)).map(([, why]) => `style.css:${first + i} ${why}: ${l.trim()}`));
if (bad.length) {
  console.error(bad.join('\n'));
  process.exit(1);
}
console.log('Design tokens: clean');
