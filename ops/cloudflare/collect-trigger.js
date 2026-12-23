// Cloudflare Worker (free plan): starts the "Collect market data" workflow on time.
// GitHub runs scheduled workflows late or not at all; a Cloudflare cron fires within a minute.
// It only asks GitHub to run the workflow; it never calls BrsApi and holds no market data.
// Secret GH_TOKEN: a fine-grained GitHub token for dahraf/V4Invest with only "Actions: read and write".
// Cron (UTC): 10:30 and 14:00, Saturday to Wednesday = 14:00 and 17:30 Tehran.
//
// It also stands between the Codal collector on the owner's devices (tools/codal) and this repository:
//   GET  /codal/work        what is due (data/codal-work.json of the site)
//   POST /codal/upload      a zip of collected letters; needs the owner's code in X-Code
//   GET  /codal/file/<id>   the import workflow picks an upload up; ids are random and expire after two days
// It never calls Codal. Bindings: UPLOADS (KV), CODE_SHA256 (hash of the owner's code). Address: invest-sync.v4hub.store.
const DISPATCH = 'https://api.github.com/repos/dahraf/V4Invest/actions/workflows/collect.yml/dispatches';

const WORK = 'https://dahraf.github.io/V4Invest/data/codal-work.json';
const IMPORT = 'https://api.github.com/repos/dahraf/V4Invest/actions/workflows/codal-import.yml/dispatches';
const MAX_BYTES = 20_000_000;
const say = (status, text) => new Response(text, { status, headers: { 'Cache-Control': 'no-store' } });
const hex = (buffer) => [...new Uint8Array(buffer)].map((b) => b.toString(16).padStart(2, '0')).join('');

async function sync(request, env) {
  const { pathname } = new URL(request.url);
  if (request.method === 'GET' && pathname === '/codal/work') {
    const answer = await fetch(WORK, { cf: { cacheTtl: 120 } });
    if (!answer.ok) return say(502, 'work list unavailable');
    return new Response(answer.body, { headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' } });
  }
  const file = pathname.match(/^\/codal\/file\/([0-9a-f]{32})$/);
  if (request.method === 'GET' && file) {
    const body = await env.UPLOADS.get(`upload/${file[1]}`, 'stream');
    return body ? new Response(body, { headers: { 'Content-Type': 'application/zip', 'Cache-Control': 'no-store' } }) : say(404, 'not found');
  }
  if (request.method === 'POST' && pathname === '/codal/upload') {
    const code = new TextEncoder().encode((request.headers.get('X-Code') || '').slice(0, 100));
    const [given, wanted] = [hex(await crypto.subtle.digest('SHA-256', code)), env.CODE_SHA256];
    if (given.length !== wanted.length || !crypto.subtle.timingSafeEqual(new TextEncoder().encode(given), new TextEncoder().encode(wanted))) return say(401, 'wrong code');
    if (Number(request.headers.get('Content-Length')) > MAX_BYTES) return say(413, 'too large');
    const body = await request.arrayBuffer();
    const head = new Uint8Array(body.slice(0, 2));
    if (body.byteLength > MAX_BYTES || head[0] !== 0x50 || head[1] !== 0x4b) return say(400, 'not a zip');
    const id = hex(crypto.getRandomValues(new Uint8Array(16)));
    await env.UPLOADS.put(`upload/${id}`, body, { expirationTtl: 172800 });
    const answer = await fetch(IMPORT, {
      method: 'POST',
      headers: { Authorization: `Bearer ${env.GH_TOKEN}`, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'v4invest-codal-sync' },
      body: JSON.stringify({ ref: 'main', inputs: { upload: id } }),
    });
    console.log(`upload ${body.byteLength} bytes, dispatch HTTP ${answer.status}`);
    return answer.status === 204 ? say(202, 'accepted') : say(502, 'could not start the import');
  }
  return say(404, 'not found');
}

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
  fetch: sync,
};
