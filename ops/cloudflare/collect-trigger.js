// Cloudflare Worker (free plan): starts the "Collect market data" workflow on time.
// GitHub runs scheduled workflows late or not at all; a Cloudflare cron fires within a minute.
// It only asks GitHub to run the workflow; it never calls BrsApi and holds no market data.
// Secret GH_TOKEN: a fine-grained GitHub token for dahraf/V4Invest with only "Actions: read and write".
// Cron (UTC): 10:30 and 14:00, Saturday to Wednesday = 14:00 and 17:30 Tehran.
const DISPATCH = 'https://api.github.com/repos/dahraf/V4Invest/actions/workflows/collect.yml/dispatches';

export default {
  async scheduled(event, env, ctx) {
    if (!env.GH_TOKEN) {
      console.log('GH_TOKEN is not set; nothing dispatched');
      return;
    }
    const response = await fetch(DISPATCH, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${env.GH_TOKEN}`,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'v4invest-collect-trigger',
      },
      body: JSON.stringify({ ref: 'main' }),
    });
    console.log(`dispatch ${event.cron}: HTTP ${response.status}`);
    if (response.status !== 204) throw new Error(`GitHub answered HTTP ${response.status}`);
  },
  async fetch() {
    return new Response('Not found', { status: 404 });
  },
};
