// Admin endpoints for the static astrospirit site.
//
// Only /admin and /admin/* reach this script (assets.run_worker_first in
// wrangler.jsonc); every other URL is served straight from static assets.
//
//   GET  /admin       admin page with the "Sync now" button
//   GET  /admin/runs  recent "Sync from WordPress" runs + latest commit on main
//   POST /admin/sync  start the GitHub Action
//
// Secrets (Cloudflare dashboard → Workers & Pages → astrospirit → Settings →
// Variables and Secrets):
//   ADMIN_PASSWORD  password for the admin page (username: admin)
//   GITHUB_TOKEN    fine-grained GitHub token for sidury/astrospirit with
//                   Actions: Read and write, Contents: Read-only

const GH = 'https://api.github.com';
const ADMIN_USER = 'admin';

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === '/admin' || url.pathname.startsWith('/admin/')) {
      try {
        return await admin(request, env, url);
      } catch (err) {
        return json({ error: 'Unexpected error: ' + (err && err.message) }, 500);
      }
    }
    return env.ASSETS.fetch(request);
  },
};

async function admin(request, env, url) {
  if (!env.ADMIN_PASSWORD || !env.GITHUB_TOKEN) return page(notConfigured(env), 503);
  if (!(await authorized(request, env))) {
    return new Response('Sign-in required.', {
      status: 401,
      headers: {
        'WWW-Authenticate': 'Basic realm="Astrospirit admin", charset="UTF-8"',
        'Cache-Control': 'no-store',
      },
    });
  }
  const path = url.pathname.replace(/\/+$/, '') || '/admin';
  if (path === '/admin' && request.method === 'GET') return page(adminBody(env));
  if (path === '/admin/runs' && request.method === 'GET') return json(await status(env));
  if (path === '/admin/sync' && request.method === 'POST') {
    if (!sameOrigin(request, url)) return json({ error: 'Cross-site request refused.' }, 403);
    return startSync(env);
  }
  return json({ error: 'Not found.' }, 404);
}

// ---------------------------------------------------------------- auth
async function authorized(request, env) {
  const h = request.headers.get('Authorization') || '';
  const m = h.match(/^Basic\s+([A-Za-z0-9+/=]+)$/i);
  if (!m) return false;
  let decoded;
  try {
    decoded = new TextDecoder().decode(Uint8Array.from(atob(m[1]), (c) => c.charCodeAt(0)));
  } catch {
    return false;
  }
  const i = decoded.indexOf(':');
  if (i < 0) return false;
  const userOk = await safeEqual(decoded.slice(0, i), ADMIN_USER);
  const passOk = await safeEqual(decoded.slice(i + 1), env.ADMIN_PASSWORD);
  return userOk && passOk;
}

async function safeEqual(a, b) {
  const enc = new TextEncoder();
  const [x, y] = await Promise.all([
    crypto.subtle.digest('SHA-256', enc.encode(a)),
    crypto.subtle.digest('SHA-256', enc.encode(b)),
  ]);
  return crypto.subtle.timingSafeEqual(x, y);
}

// POSTs must come from the admin page itself: browsers resend Basic-auth
// credentials on cross-site requests, so check the origin and require a
// custom header (which a cross-site form cannot send).
function sameOrigin(request, url) {
  if (request.headers.get('X-Requested-With') !== 'astrospirit-admin') return false;
  const origin = request.headers.get('Origin');
  if (origin) return origin === url.origin;
  return request.headers.get('Sec-Fetch-Site') === 'same-origin';
}

// ---------------------------------------------------------------- GitHub
function repo(env) {
  return env.GITHUB_REPO || 'sidury/astrospirit';
}
function workflow(env) {
  return env.SYNC_WORKFLOW || 'sync.yml';
}

async function gh(env, path, init = {}) {
  const res = await fetch(GH + path, {
    ...init,
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'astrospirit-admin',
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
    },
  });
  if (!res.ok) {
    let msg = '';
    try {
      msg = (await res.json()).message || '';
    } catch {}
    const hint =
      res.status === 401 ? ' The GITHUB_TOKEN secret is invalid or expired.'
      : res.status === 403 || res.status === 404
        ? ` Check that GITHUB_TOKEN can access ${repo(env)} with Actions: Read and write and Contents: Read-only.`
        : '';
    const err = new Error(`GitHub returned ${res.status}${msg ? ': ' + msg : ''}.${hint}`);
    err.status = res.status;
    throw err;
  }
  return res.status === 204 ? null : res.json();
}

async function recentRuns(env) {
  const d = await gh(env, `/repos/${repo(env)}/actions/workflows/${workflow(env)}/runs?per_page=6`);
  return (d.workflow_runs || []).map((r) => ({
    id: r.id,
    status: r.status, // queued | in_progress | completed | waiting | requested | pending
    conclusion: r.conclusion, // success | failure | cancelled | ...
    created_at: r.created_at,
    updated_at: r.updated_at,
    html_url: r.html_url,
    event: r.event,
    actor: r.triggering_actor ? r.triggering_actor.login : null,
  }));
}

async function status(env) {
  try {
    const [runs, commits] = await Promise.all([
      recentRuns(env),
      gh(env, `/repos/${repo(env)}/commits?sha=main&per_page=1`),
    ]);
    const c = commits && commits[0];
    return {
      runs,
      latest_commit: c
        ? { sha: c.sha.slice(0, 7), message: c.commit.message.split('\n')[0], date: c.commit.committer.date, url: c.html_url }
        : null,
    };
  } catch (err) {
    return { error: err.message };
  }
}

async function startSync(env) {
  try {
    const active = (await recentRuns(env)).find((r) => r.status !== 'completed');
    if (active) return json({ error: 'A sync is already running.', run: active }, 409);
    await gh(env, `/repos/${repo(env)}/actions/workflows/${workflow(env)}/dispatches`, {
      method: 'POST',
      body: JSON.stringify({ ref: 'main' }),
    });
    return json({ ok: true }, 202);
  } catch (err) {
    return json({ error: err.message }, 502);
  }
}

// ---------------------------------------------------------------- responses
function json(data, statusCode = 200) {
  return new Response(JSON.stringify(data), {
    status: statusCode,
    headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' },
  });
}

function page(body, statusCode = 200) {
  return new Response(SHELL_HEAD + body + SHELL_FOOT, {
    status: statusCode,
    headers: {
      'Content-Type': 'text/html; charset=utf-8',
      'Cache-Control': 'no-store',
      'X-Robots-Tag': 'noindex',
      'X-Frame-Options': 'DENY',
      'Content-Security-Policy':
        "default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; " +
        "font-src https://fonts.gstatic.com; script-src 'unsafe-inline'; connect-src 'self'; " +
        "img-src 'self' data:; frame-ancestors 'none'",
    },
  });
}

function notConfigured(env) {
  const missing = ['ADMIN_PASSWORD', 'GITHUB_TOKEN'].filter((k) => !env[k]).join(' and ');
  return `<div class="admin-card"><h2 class="adm-h">Admin isn't set up yet</h2>
<p class="adm-p">The site owner needs to add ${missing} as secrets on the <b>astrospirit</b> Worker in Cloudflare
(Workers &amp; Pages → astrospirit → Settings → Variables and Secrets).</p></div>`;
}

function adminBody(env) {
  return `<div class="admin-card">
<h2 class="adm-h">Sync from WordPress</h2>
<p class="adm-p">Fetches new and edited posts from <a href="https://vedicastrology865894967.wordpress.com" target="_blank" rel="noopener">the WordPress blog</a>,
rebuilds the pages, and publishes them. A sync takes about a minute; the live site updates about a minute after that.</p>
<button type="button" class="btn-primary" id="sync">Sync now</button>
<p class="adm-msg" id="msg" role="status" aria-live="polite"></p>
</div>
<div class="admin-card adm-gap">
<h3 class="adm-h3">Recent syncs</h3>
<ul class="adm-runs" id="runs"><li class="adm-dim">Loading…</li></ul>
<p class="adm-p adm-small" id="commit"></p>
</div>
<script>
(function () {
  var btn = document.getElementById('sync'), msg = document.getElementById('msg');
  var list = document.getElementById('runs'), commitEl = document.getElementById('commit');
  var timer = null, startedAt = 0;
  var LABEL = { queued: 'Queued', in_progress: 'Running', waiting: 'Waiting', requested: 'Queued', pending: 'Queued',
                success: 'Done', failure: 'Failed', cancelled: 'Cancelled', skipped: 'Skipped', timed_out: 'Timed out' };
  function when(s) { return new Date(s).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function render(d) {
    list.textContent = '';
    if (d.error) { list.appendChild(el('li', 'adm-err', d.error)); return null; }
    if (!d.runs.length) list.appendChild(el('li', 'adm-dim', 'No syncs yet.'));
    d.runs.forEach(function (r) {
      var key = r.status === 'completed' ? (r.conclusion || 'completed') : r.status;
      var li = el('li');
      li.appendChild(el('span', 'adm-pill adm-' + key, LABEL[key] || key));
      li.appendChild(el('span', 'adm-when', when(r.created_at) + (r.actor ? ' · ' + r.actor : '')));
      var a = el('a', 'adm-log', 'log'); a.href = r.html_url; a.target = '_blank'; a.rel = 'noopener';
      li.appendChild(a);
      list.appendChild(li);
    });
    commitEl.textContent = d.latest_commit ? 'Latest site update: “' + d.latest_commit.message + '” · ' + when(d.latest_commit.date) : '';
    return d.runs[0] || null;
  }
  function refresh() {
    return fetch('/admin/runs', { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (d) {
      var latest = render(d);
      var active = latest && latest.status !== 'completed';
      btn.disabled = !!active;
      if (active) { msg.textContent = 'Sync running…'; schedule(); }
      else if (startedAt && latest && new Date(latest.created_at).getTime() >= startedAt - 60000) {
        startedAt = 0;
        msg.textContent = latest.conclusion === 'success'
          ? 'Sync finished. If anything changed on WordPress, the live site updates in about a minute.'
          : 'Sync ' + (LABEL[latest.conclusion] || latest.conclusion || 'ended').toLowerCase() + ' — open the log for details.';
      } else if (startedAt) { schedule(); }   // dispatched, run not listed yet
      return d;
    }).catch(function () { msg.textContent = 'Could not load sync status.'; });
  }
  function schedule() { clearTimeout(timer); timer = setTimeout(refresh, 5000); }
  btn.addEventListener('click', function () {
    btn.disabled = true; msg.textContent = 'Starting sync…';
    fetch('/admin/sync', { method: 'POST', headers: { 'X-Requested-With': 'astrospirit-admin' } })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok) { msg.textContent = res.d.error || 'Could not start the sync.'; btn.disabled = false; if (res.d.run) schedule(); return; }
        startedAt = Date.now(); msg.textContent = 'Sync started. Waiting for GitHub…'; schedule();
      })
      .catch(function () { msg.textContent = 'Could not reach the server.'; btn.disabled = false; });
  });
  refresh();
})();
</script>`;
}

const SHELL_HEAD = `<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Admin — Vedic Astrology</title><meta name="robots" content="noindex"><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,400;0,500;0,600;1,400&family=Inter:wght@400;500;600&family=Noto+Serif+Telugu:wght@400;500;600&family=Noto+Sans+Telugu:wght@400;500;600&display=swap" rel="stylesheet"><link rel="stylesheet" href="/assets/css/style.css?v=1782265674"><style>
.adm-gap{margin-top:22px}.adm-h{font-family:var(--serif);font-size:30px;color:#fff;margin:0 0 10px}.adm-h3{font-family:var(--serif);font-size:23px;color:#fff;margin:0 0 12px}
.adm-p{color:var(--text-dim);font-size:18px;line-height:1.6;margin:0}.adm-small{font-family:var(--sans);font-size:14px;margin-top:14px}
.adm-msg{font-family:var(--sans);font-size:15px;color:var(--gold);min-height:1.4em;margin:14px 0 0}
.btn-primary:disabled{opacity:.55;cursor:default;background:var(--gold)}
.adm-runs{list-style:none;padding:0;margin:0;font-family:var(--sans);font-size:14px}
.adm-runs li{display:flex;align-items:center;gap:12px;padding:10px 0;border-top:1px solid var(--border)}.adm-runs li:first-child{border-top:none}
.adm-when{color:var(--text-dim);flex:1;min-width:0}.adm-log{color:var(--gold)}.adm-dim{color:var(--text-faint)}.adm-err{color:#ff9a9a}
.adm-pill{font-size:12px;font-weight:600;letter-spacing:.3px;border-radius:999px;padding:3px 10px;background:rgba(255,255,255,.08);color:var(--text)}
.adm-success{background:rgba(80,200,120,.16);color:#8fe0a8}.adm-failure,.adm-timed_out{background:rgba(255,110,110,.16);color:#ff9a9a}
.adm-in_progress,.adm-queued,.adm-pending,.adm-requested,.adm-waiting{background:rgba(232,198,106,.16);color:var(--gold)}
</style></head><body><header class="site-header"><nav class="nav"><a class="brand" href="/index.html"><span class="glyph">✦</span><span><b>Vedic Astrology</b><small>by IVRSRAO</small></span></a><div class="nav-links"><a href="/index.html">Home</a><a href="/all-articles.html">Articles</a><a href="/series.html">Series</a><a href="/analysis.html">Analysis</a><a href="/contact.html">Contact</a><a href="/admin" class="on">Admin</a></div></nav></header><section class="hero small"><h1>Admin</h1></section><main class="admin-wrap">`;

const SHELL_FOOT = `</main><footer class="site-footer"><div class="planets">☉ ☽ ☿ ♀ ♂ ♃ ♄ ☊ ☋</div><p><a href="/index.html">Home</a> · <a href="/all-articles.html">All Articles</a> · <a href="/series.html">Series</a> · <a href="/analysis.html">Analysis</a> · <a href="/contact.html">Contact</a></p><p>© 2026 IVRSRAO · Vedic Astrology · ivrsrao.com</p><p style="opacity:0.6;">Ad-free. Built for reading.</p></footer></body></html>`;
