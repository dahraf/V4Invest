# Design criteria for every page

Farhad's twelve (2027-01-01) and what was added to them. Check a new page against all of them before showing it.

| Criterion | Rule here |
| --- | --- |
| Visual hierarchy | One answer per section: question, headline answer, proof, detail |
| Column grid | One column on phones; thirds on desktop (words 1, proof 2), the same edges on every row |
| Spacing | 4-point grid, `--s*` only |
| Type scale | Nine sizes `--t-*`, three weights |
| Colour contrast | 4.5:1 for text, both themes (axe) |
| Alignment | Numbers in columns with tabular figures; one right edge |
| Component consistency | Same list, tabs, button and tag everywhere (`ui.tsx`) |
| Design tokens | No raw value in a rule; `tokens.mjs` fails the check |
| Depth and soft shadows | Only what floats casts a shadow: guide, map bar, search |
| Micro interactions | Press, star, tab change; each answers an action |
| Breakpoints | 320, 360, 390, 768, 1024, 1440, 1920 |
| Colour meaning | Green and red for direction only, never alone: sign and arrow too |
| Persian and right to left | Persian text, Latin digits kept in their own direction, charts run left to right |
| Every state | Loading, empty, failed, stale, halted, at the limit, short history |
| Honest numbers | Source, date, unit; missing is never zero; words agree with the chart |
| Chart choice | The form answers the question; zero baseline for bars; no double axis |
| Progressive detail | First the few that matter, then a button with the full count |
| Finding the way | Guide on long pages, search from anywhere, a path to peers, working Back |
| Touch | 44 px targets, nothing only on hover |
| Access | Keyboard, focus, screen reader, 130 % text, reduced motion |
| Speed | Measured on a mid-range phone and slow network |
| Words | Plain Persian, a hard term explained where it stands |
| Trust | How the score is made, its record, no promise of profit |
| Personal | Watchlist first; later alerts, portfolio, chosen columns |
| Tested with people | Five people find three things without help |
