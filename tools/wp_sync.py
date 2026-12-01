#!/usr/bin/env python3
"""Sync the astrospirit static site with the WordPress blog.

Fetches every published post from vedicastrology865894967.wordpress.com,
adds new posts, applies edits to existing ones, and regenerates the
listings, related-essay links, series and the Analysis page.  The current
site in this repo is the template: only the article-driven parts change.

  python3 tools/wp_sync.py            sync in place
  python3 tools/wp_sync.py --check    report what would change; exit 1 if anything would

Run by the "Sync from WordPress" GitHub Action (the Sync button on /admin).
Standard library only.
"""
import argparse, hashlib, html, json, math, os, re, sys, urllib.parse, urllib.request
from collections import Counter, OrderedDict
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WP_SITE = 'vedicastrology865894967.wordpress.com'
WP_API = f'https://public-api.wordpress.com/rest/v1.1/sites/{WP_SITE}/posts/'
UA = 'astrospirit-sync (+https://github.com/sidury/astrospirit)'
TE = re.compile('[ఀ-౿]')          # Telugu block
esc = lambda s: html.escape(s, quote=True)


def read(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as f:
        return f.read()


# ---------------------------------------------------------------- vocabulary
# Aliases in definition order (the order "matched" lists keep).  The extra
# aliases at the end of some lists were added for the Dec 2026 sync.
ALIAS_ORDER = {
    'sun': ['Sun', 'Surya', 'సూర్య', 'రవి'],
    'moon': ['Moon', 'Chandra', 'చంద్ర'],
    'mars': ['Mars', 'Kuja', 'అంగారక', 'కుజ', 'మంగళ'],
    'mercury': ['Mercury', 'బుధ', 'Budha'],
    'jupiter': ['Jupiter', 'Guru', 'Brihaspati', 'గురు', 'బృహస్పతి'],
    'venus': ['Venus', 'Shukra', 'శుక్ర'],
    'saturn': ['Saturn', 'Shani', 'శని'],
    'rahu': ['Rahu', 'రాహు'],
    'ketu': ['Ketu', 'కేతు'],
    'krishna': ['Krishna', 'కృష్ణ'],
    'shiva': ['Shiva', 'Rudra', 'శివ', 'మహాదేవ'],
    'vishnu': ['Vishnu', 'Narayana', 'విష్ణు', 'నారాయణ'],
    'rama': ['Rama', 'రామ'],
    'hanuman': ['Hanuman', 'Anjaneya', 'హనుమ'],
    'ganesha': ['Ganesha', 'Ganesh', 'Ganapati', 'Vinayaka', 'గణేశ', 'గణపతి', 'వినాయక'],
    'venkateshwara': ['Venkateshwara', 'Venkateswara', 'Balaji', 'Srinivasa', 'వేంకటేశ్వర', 'వెంకటేశ్వర', 'శ్రీనివాస'],
    'devi': ['Devi', 'Shakti', 'Durga', 'Parvati', 'Kali', 'Lakshmi', 'Saraswati', 'దేవి', 'శక్తి', 'దుర్గ', 'పార్వతి'],
    'subramanya': ['Skanda', 'Subrahmanya', 'Kartikeya', 'Subramanya', 'Murugan', 'సుబ్రహ్మణ్య', 'కార్తికేయ'],
    'karma': ['karma', 'karmic', 'కర్మ'],
    'house': ['house', 'bhava', 'భావ', 'స్థాన'],
    'dasha': ['dasha', 'dasa', 'mahadasha', 'antardasha', 'దశ'],
    'nakshatra': ['nakshatra', 'nakshatras', 'నక్షత్ర'],
    'yoga': ['yoga', 'యోగ'],
    'lagna': ['lagna', 'ascendant', 'లగ్న'],
    'rashi': ['rashi', 'rasi', 'zodiac sign', 'రాశి'],
    'remedy': ['remedy', 'remedies', 'remedial', 'పరిహార', 'నివారణ'],
    'mantra': ['mantra', 'mantras', 'japa', 'మంత్ర', 'జప'],
    'dosha': ['dosha', 'doshas', 'దోష'],
    'transit': ['transit', 'transits', 'gochara', 'గోచార'],
    'aspect': ['aspect', 'aspects', 'దృష్టి'],
}
THEMES = OrderedDict([
    ('Career', ['career', 'profession', 'professional', 'job', 'వృత్తి']),
    ('Health', ['health', 'disease', 'illness', 'immunity', 'ఆరోగ్య', 'వ్యాధి', 'రోగ']),
    ('Karma', None),   # = the Karma entity
    ('Devotion', ['devotion', 'devotional', 'devotee', 'devotees', 'bhakti', 'worship', 'worshiping',
                  'prayer', 'god', 'divine', 'భక్తి', 'భక్త', 'పూజ']),
])
# Category + glyph for posts that are new to the site (first match wins).
# Existing articles keep the category already on their page.
NEW_POST_RULES = [
    (r'bhagavad|\bgita\b|geetha', 'Bhagavad Gita', '♃'),
    (r'medical|immunity|health|disease', 'Medical Astrology', '⚕'),
    (r'career|\bjobs?\b|profession|unemploy', 'Career', '♄'),
    (r'habit|daily|routine', 'Daily Practice', '☽'),
    (r'\blord\b|goddess|sai baba|krishna|shiva|\brama\b|hanuman|ganesh|venkatesh|vishnu|devi\b|durga|lakshmi|'
     r'sahasranama|rudram|chalisa|ramayana', 'Deities', '🕉'),
    (r'\bkarma', 'Karma', '☋'),
    (r'saturn|shani', 'Planets', '♄'), (r'jupiter|\bguru\b', 'Planets', '♃'), (r'\brahu\b', 'Planets', '☊'),
    (r'\bketu\b', 'Planets', '☋'), (r'\bsun\b|surya', 'Planets', '☉'), (r'\bmoon\b|chandra', 'Planets', '☽'),
    (r'\bmars\b|kuja', 'Planets', '♂'), (r'mercury|budha', 'Planets', '☿'), (r'venus|shukra', 'Planets', '♀'),
    (r'dasha|house|lagna|nakshatra|transit|muhurta|horoscope|trine', 'Techniques', '✦'),
]


def classify(title):
    if TE.search(title):
        return 'Telugu Series', 'ॐ'
    for rx, cat, glyph in NEW_POST_RULES:
        if re.search(rx, title, flags=re.I):
            return cat, glyph
    return 'Vedic Astrology', '✦'


def count_alias(text, a):
    if TE.search(a):
        return text.count(a)
    return len(re.findall(r'(?<![A-Za-z0-9])' + re.escape(a) + r'(?![A-Za-z0-9])', text, flags=re.I))


# ---------------------------------------------------------------- WordPress
def fetch_posts():
    posts, page, found = [], 1, None
    while found is None or len(posts) < found:
        q = urllib.parse.urlencode({'number': 100, 'page': page, 'status': 'publish', 'order_by': 'date'})
        req = urllib.request.Request(WP_API + '?' + q, headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=90) as r:
            d = json.load(r)
        found = d['found']
        if not d['posts']:
            break
        posts += d['posts']
        page += 1
    if len(posts) != found:
        sys.exit(f'WordPress returned {len(posts)} of {found} posts; aborting without changes.')
    return [p for p in posts if p.get('type', 'post') == 'post' and p.get('status', 'publish') == 'publish']


def clean_title(t):
    t = re.sub(r'\s+', ' ', html.unescape(t).replace('\xa0', ' ')).strip()
    return t.strip('“”"\' ').strip()


def text_of(c):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', c))).strip()


def desc_of(c, n=150):
    t = re.sub(r'^by\s+ivrsrao\.?\s*', '', text_of(c), flags=re.I)
    return t if len(t) <= n else t[:n].rsplit(' ', 1)[0].rstrip() + '…'


def fmt_date(d):
    return f'{d:%B} {d.day}, {d.year}'


def img_name(url):
    url = html.unescape(url)
    return hashlib.md5(url.encode()).hexdigest()[:12] + os.path.splitext(url.split('?')[0])[1]


class Images:
    """Copies WordPress images into assets/img (named by md5 of the source URL)."""
    def __init__(self, check):
        self.check, self.new, self.failed = check, [], []

    def local(self, url):
        name = img_name(url)
        dest = os.path.join(ROOT, 'assets/img', name)
        if not os.path.exists(dest):
            try:
                req = urllib.request.Request(html.unescape(url), headers={'User-Agent': UA})
                with urllib.request.urlopen(req, timeout=90) as r:
                    data = r.read()
            except Exception as e:                       # keep the remote image rather than fail the sync
                self.failed.append(f'{url} ({e})')
                return None
            if not self.check:
                with open(dest, 'wb') as f:
                    f.write(data)
            self.new.append('assets/img/' + name)
        return '/assets/img/' + name


def transform_body(c, images):
    def img(m):
        t = m.group(0)
        src = re.search(r'\ssrc="([^"]+)"', t).group(1)
        loc = images.local(src) if src.startswith('http') else src
        if not loc:
            return t
        t = re.sub(r'\s(srcset|sizes)="[^"]*"', '', t)
        t = t.replace(f' src="{src}"', f' src="{loc}"')
        t = re.sub(r'\sdata-(large|medium)-file="[^"]*"', f' data-large-file="{loc}"', t, count=1)
        return re.sub(r'\sdata-medium-file="[^"]*"', '', t)
    c = re.sub(r'<img\b[^>]*>', img, c)
    n = iter(range(1, 10000))
    return re.sub(r'wp-block-gallery-\d+', lambda m: f'wp-block-gallery-{next(n)}', c)


def norm(b):
    """Body fingerprint that ignores image-tag attribute order and gallery numbering."""
    def img(m):
        src = re.search(r'\ssrc="([^"]+)"', m.group(0)).group(1)
        return '<IMG %s>' % ('/assets/img/' + img_name(src) if src.startswith('http') else src)
    b = re.sub(r'<img\b[^>]*>', img, b)
    b = re.sub(r'wp-block-gallery-\d+', 'wp-block-gallery-N', b)
    return re.sub(r'\s+', ' ', b).strip()


# ---------------------------------------------------------------- current site
class Site:
    def __init__(self):
        self.pages = {p: read(p) for p in ['index.html', 'all-articles.html', 'series.html', 'analysis.html']}
        self.articles = {}
        for fn in sorted(os.listdir(os.path.join(ROOT, 'articles'))):
            if fn.endswith('.html'):
                self.articles[fn[:-5]] = read('articles/' + fn)
        s = self.pages['analysis.html']
        i = s.find('window.GRAPH_DATA=') + len('window.GRAPH_DATA=')
        self.graph = json.JSONDecoder().raw_decode(s, i)[0]
        ref = next(iter(self.articles.values()))
        self.art_head = ref[ref.find('<link rel="preconnect"'):ref.find('<article ')]
        self.art_share = ref[ref.find('<div class="share">'):ref.find('<div class="prevnext">')]
        self.art_tail = ref[ref.find('<p style="margin-top:30px;"><a class="back"'):]
        self.footer = ref[ref.find('<footer class="site-footer">'):ref.find('</footer>') + 9]

    def old_articles(self):
        out = []
        for slug, s in self.articles.items():
            i = s.find('<div class="wp-content">') + len('<div class="wp-content">')
            j = s.find('<div class="share">')
            glyph, cat = re.search(r'<p class="kicker">(.*?)</p>', s).group(1).split(' ', 1)
            meta = re.search(r'<p class="meta">.*?· (\w+ \d+, \d{4}) ·', s).group(1)
            pid = re.search(r'<meta name="wp-post-id" content="(\d+)">', s)
            out.append(dict(slug=slug, pid=int(pid.group(1)) if pid else None,
                            title=html.unescape(re.search(r'<h1>(.*?)</h1>', s).group(1)),
                            date=datetime.strptime(meta, '%B %d, %Y').strftime('%Y-%m-%d'),
                            glyph=glyph, category=html.unescape(cat), body=s[i:s[:j].rfind('</div>')]))
        return out


def entities(site):
    out = []
    for n in site.graph['nodes']:
        if n['type'] in ('planet', 'deity', 'technique'):
            out.append(dict(id=n['id'], type=n['type'], key=n['key'], canonical=n['canonical'], label=n['label'],
                            glyph=n['glyph'], aliases=ALIAS_ORDER[n['key']], x=n['x'], y=n['y']))
    return out


def load_articles(site, posts, images, log):
    old = site.old_articles()
    by_id = {o['pid']: o for o in old if o['pid']}
    claimed, used = set(), set(o['slug'] for o in old)
    arts = []
    for p in posts:
        title, day = clean_title(p['title']), p['date'][:10]
        o = by_id.get(p['ID'])
        if not o:   # pages written before post IDs were recorded: match by date + title, then by date alone
            same_day = [x for x in old if x['date'] == day and not x['pid'] and x['slug'] not in claimed]
            o = next((x for x in same_day if x['title'] == title), None) or (same_day[0] if len(same_day) == 1 else None)
        if o:
            claimed.add(o['slug'])
            slug, cat, glyph = o['slug'], o['category'], o['glyph']
            if norm(o['body']) == norm(p['content']):
                body = o['body']
            else:
                body = transform_body(p['content'], images)
                log.append(f'updated  {slug}.html — "{title}" (edited on WordPress {p["modified"][:10]})')
            if o['title'] != title:
                log.append(f'retitled {slug}.html — "{o["title"]}" → "{title}"')
        else:
            slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')
            if not slug or slug in used:
                slug = f'post-{p["ID"]}'
            used.add(slug)
            cat, glyph = classify(title)
            body = transform_body(p['content'], images)
            log.append(f'added    {slug}.html — "{title}" ({day}, category {cat})')
        d = datetime.strptime(day, '%Y-%m-%d').date()
        arts.append(dict(pid=p['ID'], slug=slug, title=title, dt=p['date'], date=day, d=d, year=d.year,
                         category=cat, glyph=glyph, lang='te' if TE.search(title) else 'en',
                         desc=desc_of(body), read=max(1, round(len(text_of(body).split()) / 200)), body=body,
                         raw=title + '. ' + html.unescape(re.sub(r'<[^>]+>', ' ', body)),
                         url=f'/articles/{slug}.html'))
    for o in old:
        if o['slug'] not in claimed and o['pid'] not in {p['ID'] for p in posts}:
            log.append(f'WARNING  {o["slug"]}.html is no longer published on WordPress; left in place')
            # keep it, rebuilt from its current page
            d = datetime.strptime(o['date'], '%Y-%m-%d').date()
            arts.append(dict(pid=o['pid'], slug=o['slug'], title=o['title'], dt=o['date'] + 'T00:00:00', date=o['date'],
                             d=d, year=d.year, category=o['category'], glyph=o['glyph'],
                             lang='te' if TE.search(o['title']) else 'en', desc=desc_of(o['body']),
                             read=max(1, round(len(text_of(o['body']).split()) / 200)), body=o['body'],
                             raw=o['title'] + '. ' + html.unescape(re.sub(r'<[^>]+>', ' ', o['body'])),
                             url=f'/articles/{o["slug"]}.html'))
    arts.sort(key=lambda a: a['dt'], reverse=True)              # newest first
    return arts


# ---------------------------------------------------------------- derived data
def analyse(arts, ents):
    ment = {}
    for a in arts:
        m = {}
        for e in ents:
            hits = {al: c for al in e['aliases'] if (c := count_alias(a['raw'], al))}
            if hits:
                m[e['id']] = (sum(hits.values()), list(hits))
        ment[a['slug']] = m
        a['themes'] = {t: ('entity:karma' in m) if w is None else any(count_alias(a['raw'], x) for x in w)
                       for t, w in THEMES.items()}
    return ment


def snippet(t, matched):
    tl = t.lower()
    j = min(p for p in (tl.find(a.lower()) for a in matched) if p >= 0)
    s = max(0, j - 60)
    e = min(len(t), s + 180)
    return ('…' if s > 0 else '') + ' '.join(t[s:e].split()) + ('…' if e < len(t) else '')


SERIES_RE = [re.compile(r'^(.*?)\s*\(\s*(?:part|భాగము|భాగం|పార్ట్)\s*-?\s*(\d+)\s*\)\s*$', re.I),
             re.compile(r'^(.*?)\s*-\s*(\d+)$')]


def series_of(arts):
    groups = OrderedDict()
    for a in sorted(arts, key=lambda a: a['dt']):
        for rx in SERIES_RE:
            m = rx.match(a['title'])
            if m and m.group(1).strip():
                groups.setdefault(m.group(1).strip().lower(), []).append((int(m.group(2)), a, m.group(1).strip()))
                break
    out = []
    for parts in groups.values():
        if len(parts) >= 2:
            parts.sort(key=lambda t: t[0])
            out.append(dict(name=parts[0][2], parts=[(n, a) for n, a, _ in parts]))
    for s in out:
        for _, a in s['parts']:
            a['series'] = s['name']
    return out


# ---------------------------------------------------------------- page builders
HEAD_PRE = ('<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" '
            'content="width=device-width, initial-scale=1.0"><title>')


def card(a):
    return (f'<a class="card" data-cls="cat-{a["category"]} lang-{a["lang"]}" data-title="{esc(a["title"].lower())}" '
            f'data-date="{a["date"]}" href="{a["url"]}"><span class="badge">{a["category"]}</span>'
            f'<div class="card-glyph">{a["glyph"]}</div><div class="date">{fmt_date(a["d"])}</div>'
            f'<h3>{esc(a["title"])}</h3><p>{esc(a["desc"])}</p><span class="read">Read essay →</span></a>')


def article_page(site, a, i, arts, ment, labels):
    pid = f'<meta name="wp-post-id" content="{a["pid"]}">' if a['pid'] else ''
    h = [HEAD_PRE, esc(a['title']), ' — Vedic Astrology</title><meta name="description" content="', esc(a['desc']),
         '">', pid, site.art_head,
         f'<article class="article container" lang="{a["lang"]}"><p class="kicker">{a["glyph"]} {a["category"]}</p>',
         f'<h1>{esc(a["title"])}</h1><p class="meta">By <span>IVRSRAO</span> · {fmt_date(a["d"])} · {a["read"]} min read</p>',
         '<div class="wp-content">', a['body'], '</div>', site.art_share, '<div class="prevnext">']
    if i > 0:
        h.append(f'<a class="pn prev" href="{arts[i - 1]["url"]}"><span>← Newer</span>{esc(arts[i - 1]["title"])}</a>')
    if i < len(arts) - 1:
        h.append(f'<a class="pn next" href="{arts[i + 1]["url"]}"><span>Older →</span>{esc(arts[i + 1]["title"])}</a>')
    h.append('</div>')
    ea = set(ment[a['slug']])
    cands = [(b, ea & set(ment[b['slug']])) for b in arts if b is not a and ea & set(ment[b['slug']])]
    cands.sort(key=lambda t: t[0]['dt'], reverse=True)
    cands.sort(key=lambda t: (-len(t[1]), -(t[0]['category'] == a['category'])))
    if cands:
        h.append('<div class="linked-mentions"><p class="section-label" style="text-align:left;">Linked Mentions</p>'
                 '<h3>Related essays</h3><p class="bl-note">These links are generated from shared literal mentions, '
                 'not inferred interpretations.</p><div class="bl-grid">')
        for b, sh in cands[:6]:
            ls = sorted(labels[x] for x in sh)
            s = ', '.join(ls[:6]) + (f' +{len(ls) - 6}' if len(ls) > 6 else '')
            h.append(f'<a class="bl-card" href="{b["url"]}"><div class="bl-date">{fmt_date(b["d"])} · {b["category"]}</div>'
                     f'<h4>{esc(b["title"])}</h4><div class="bl-shares">Shares: {s}</div></a>')
        h.append('</div></div>')
    h.append(site.art_tail)
    return ''.join(h)


def cat_order_newest(arts):
    out = []
    for a in arts:
        if a['category'] not in out:
            out.append(a['category'])
    return out


def index_page(site, arts, series):
    s = site.pages['index.html']
    pre = s[:s.find('<section class="stats">')]
    post = s[s.find('<div class="divider"></div><section class="contact-cta">'):]
    cats = cat_order_newest(arts)
    en = sum(a['lang'] == 'en' for a in arts)
    yrs = [a['year'] for a in arts]
    stats = [(len(arts), 'Articles'), (en, 'in English'), (len(arts) - en, 'in తెలుగు'), (len(cats), 'Categories'),
             (len(series), 'Series'), (f'{min(yrs)}–{max(yrs)}', 'Years')]
    h = [pre, '<section class="stats"><div class="container wide"><div class="stat-grid">']
    h += [f'<div class="stat"><b>{v}</b><span>{k}</span></div>' for v, k in stats]
    h.append('</div></div></section><main class="container wide"><p class="section-label">Recent Writing</p>'
             '<h2 class="section-title">Latest Essays</h2><div class="cards">')
    h += [card(a) for a in arts[:6]]
    h.append(f'</div><div style="text-align:center;margin:44px 0;"><a class="btn-outline" href="/all-articles.html">'
             f'Browse all {len(arts)} articles →</a></div><div class="divider"></div><p class="section-label">Explore</p>'
             '<h2 class="section-title">Topics</h2><div class="cat-tiles">')
    h += [f'<a class="cat-tile" href="/all-articles.html#cat-{c}">{c}</a>' for c in cats]
    h += ['</div>', post]
    return ''.join(h)


def all_articles_page(site, arts):
    s = site.pages['all-articles.html']
    h = [s[:s.find('<div class="filters">')],
         '<div class="filters"><button class="filter-btn active" data-f="all">All</button>'
         '<button class="filter-btn" data-f="lang-en">English</button>'
         '<button class="filter-btn" data-f="lang-te">తెలుగు</button>']
    h += [f'<button class="filter-btn" data-f="cat-{c}">{c}</button>' for c in cat_order_newest(arts)]
    h.append(f'</div><p class="count-note"><span id="count">{len(arts)}</span> articles · verbatim, ad-free</p>'
             '<div class="cards" id="cards">')
    h += [card(a) for a in arts]
    h += ['</div>', s[s.find('</main>'):]]
    return ''.join(h)


def series_page(site, series):
    s = site.pages['series.html']
    h = [s[:s.find('<div class="series-grid">')], '<div class="series-grid">']
    for sr in series:
        h.append(f'<div class="series-card"><h3>{esc(sr["name"])} <em>· {len(sr["parts"])} parts</em></h3>'
                 '<div class="series-links">')
        for n, a in sr['parts']:
            h.append(f'<a href="{a["url"]}"><span class="pnum">{n}</span><span class="ptitle">{esc(a["title"])}</span>'
                     f'<span class="pdate">{fmt_date(a["d"])}</span></a>')
        h.append('</div></div>')
    h += ['</div>', s[s.find('</main>'):]]
    return ''.join(h)


def graph(arts, ents, ment, generated_at):
    asc = sorted(arts, key=lambda a: a['date'])
    cats = []
    for a in asc:
        if a['category'] not in cats:
            cats.append(a['category'])
    cat_ang = {c: i * 360 / len(cats) for i, c in enumerate(cats)}
    node_arts = sorted(arts, key=lambda a: (a['category'], a['date']))
    eorder = {e['id']: i for i, e in enumerate(ents)}
    groups = OrderedDict()
    for a in node_arts:
        groups.setdefault(a['category'], []).append(a)
    pos = {}
    for c, L in groups.items():
        step = 360 / len(cats) * 0.82 / (len(L) + 1)
        for i, a in enumerate(L):
            ang = math.radians(cat_ang[c] + (i - (len(L) - 1) / 2) * step)
            r = 430 if i % 2 == 0 else 412
            pos[a['slug']] = (round(500 + r * math.cos(ang), 1), round(500 + r * math.sin(ang), 1))
    lab = {e['id']: e for e in ents}
    nodes, edges = [], []
    for a in node_arts:
        top = sorted(ment[a['slug']].items(), key=lambda kv: (-kv[1][0], eorder[kv[0]]))[:6]
        t = a['title']
        nodes.append(OrderedDict(id='article:' + a['slug'], type='article', slug=a['slug'], title=t,
                                 short_title=t if len(t) <= 35 else t[:34] + '…', category=a['category'],
                                 date=a['date'], year=a['year'], url=a['url'], glyph=a['glyph'], lang=a['lang'],
                                 x=pos[a['slug']][0], y=pos[a['slug']][1],
                                 top_entities=[OrderedDict(label=lab[k]['label'], type=lab[k]['type'], count=v[0])
                                               for k, v in top]))
    for c in cats:
        a_ = math.radians(cat_ang[c])
        nodes.append(OrderedDict(id='category:' + c, type='category', label=c, glyph='✦',
                                 article_count=sum(a['category'] == c for a in arts), url=f'/all-articles.html#cat-{c}',
                                 x=round(500 + 250 * math.cos(a_), 1), y=round(500 + 250 * math.sin(a_), 1)))
    for e in ents:
        rows = [(a, ment[a['slug']][e['id']]) for a in arts if e['id'] in ment[a['slug']]]
        rows.sort(key=lambda t: -t[1][0])
        e['rows'], e['article_count'] = rows, len(rows)
        e['mention_count'] = sum(v[0] for _, v in rows)
        e['found'] = sorted({al for _, v in rows for al in v[1]})
        nodes.append(OrderedDict(id=e['id'], type=e['type'], key=e['key'], canonical=e['canonical'], label=e['label'],
                                 glyph=e['glyph'], mention_count=e['mention_count'], article_count=len(rows),
                                 aliases=e['found'], x=e['x'], y=e['y'],
                                 articles=[OrderedDict(slug=a['slug'], title=a['title'], category=a['category'],
                                                       date=a['date'], url=a['url'], count=v[0], matched=v[1],
                                                       snippet=snippet(a['raw'], v[1])) for a, v in rows]))
    for a in arts:
        for e in ents:
            if e['id'] in ment[a['slug']]:
                w, mt = ment[a['slug']][e['id']]
                edges.append(OrderedDict(source='article:' + a['slug'], target=e['id'], type='mentions', weight=w,
                                         matched=mt))
    for a in arts:
        edges.append(OrderedDict(source='article:' + a['slug'], target='category:' + a['category'],
                                 type='in_category', weight=1))
    co = Counter()
    for a in arts:
        ids = sorted(ment[a['slug']])
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                co[(ids[i], ids[j])] += 1
    for (s, t), w in co.items():
        if w >= 2:
            edges.append(OrderedDict(source=s, target=t, type='co_occurs', weight=w))
    return OrderedDict(generated_at=generated_at, node_count=len(nodes), edge_count=len(edges), nodes=nodes,
                       edges=edges)


PATHS = [
    ('Devotional path', 'Essays on the deities and the path of devotion.'),
    ('Medical astrology path', 'How planets and houses map to health and the body.'),
    ('Karma & Saturn path', 'Discipline, consequence, and the lessons of Shani.'),
    ('Beginner foundations path', 'Core techniques and concepts to start with.'),
    ('Remedies path', 'Mantras, remedies, and practical correctives.'),
]


def path_reason(name, a, m):
    if name == 'Devotional path':
        if a['category'] in ('Deities', 'Bhagavad Gita'):
            return 'Category: ' + a['category']
        if a['themes']['Devotion']:
            return 'Mentions devotion / bhakti'
    elif name == 'Medical astrology path':
        if a['category'] == 'Medical Astrology':
            return 'Category: Medical Astrology'
        sr = a.get('series', '')
        if sr and ('medical' in sr.lower() or 'వైద్య' in sr):
            return 'Part of series: ' + sr
        if a['themes']['Health']:
            return 'Mentions health / disease'
    elif name == 'Karma & Saturn path':
        if 'entity:saturn' in m and 'entity:karma' in m:
            return 'Mentions Saturn and Karma'
        if a['category'] == 'Karma':
            return 'Category: Karma'
    elif name == 'Beginner foundations path':
        if a['category'] in ('Vedic Astrology', 'Techniques'):
            return 'Category: ' + a['category']
    elif name == 'Remedies path':
        hit = [k for k in ('remedy', 'mantra') if 'entity:' + k in m]
        if hit:
            return 'Mentions ' + ' / '.join(hit)
    return None


def analysis_page(site, arts, ents, ment, data):
    s = site.pages['analysis.html']
    h = [s[:s.find('<div class="graph-fallback">')], '<div class="graph-fallback">']
    for e in sorted(ents, key=lambda e: -e['article_count'])[:12]:
        h.append(f'<div class="fb-group"><h4>{e["glyph"]} {e["canonical"]} <em>· {e["article_count"]} articles</em></h4><ul>')
        h += [f'<li><a href="{a["url"]}">{esc(a["title"])}</a></li>' for a, _ in e['rows'][:8]]
        h.append('</ul></div>')
    h.append('</div></details><div class="divider"></div><p class="section-label">By Theme</p>'
             '<h2 class="section-title">Theme Distribution</h2><div class="analysis-bars">')
    cc = Counter(a['category'] for a in arts)
    mx = max(cc.values())
    for c in sorted(cat_order_newest(arts), key=lambda c: -cc[c]):
        h.append(f'<a class="bar-row" href="/all-articles.html#cat-{c}"><span class="bar-label">{c}</span>'
                 f'<span class="bar-track"><span class="bar-fill" style="width:{cc[c] / mx * 100:.1f}%"></span></span>'
                 f'<span class="bar-val">{cc[c]}</span></a>')
    h.append('</div><div class="divider"></div><p class="section-label">By Planet</p><h2 class="section-title">Planet Frequency</h2>'
             '<table class="planet-ranking"><thead><tr><th></th><th>Planet</th><th>Names found</th><th>Articles</th>'
             '<th>Mentions</th></tr></thead><tbody>')
    planets = [e for e in ents if e['type'] == 'planet']
    for e in sorted(planets, key=lambda e: -e['article_count']):
        h.append(f'<tr class=""><td class="pg">{e["glyph"]}</td><td>{e["canonical"]}</td><td class="al">{", ".join(e["found"])}</td>'
                 f'<td class="num">{e["article_count"]}</td><td class="num">{e["mention_count"]}</td></tr>')
    h.append('</tbody></table><div class="divider"></div><p class="section-label">Cross-Reference</p>'
             '<h2 class="section-title">Planet × Life-Theme</h2><p class="matrix-note">Each cell counts articles where both '
             'the planet and the theme are literally mentioned. Empty cells mean no such article exists — nothing is '
             'inferred.</p><div class="matrix-wrap"><table class="theme-matrix"><thead><tr><th></th>')
    h += [f'<th>{t}</th>' for t in THEMES]
    h.append('</tr></thead><tbody>')
    for e in planets:
        h.append(f'<tr><th class="pg">{e["glyph"]} {e["canonical"]}</th>')
        for t in THEMES:
            n = sum(1 for a in arts if e['id'] in ment[a['slug']] and a['themes'][t])
            h.append(f'<td class="mc on" data-planet="{e["canonical"]}" data-theme="{t}" title="{n} article(s) mention both">{n}</td>'
                     if n else f'<td class="mc" data-planet="{e["canonical"]}" data-theme="{t}" title="No article mentions both"></td>')
        h.append('</tr>')
    h.append('</tbody></table></div><div class="divider"></div><p class="section-label">Guided</p>'
             '<h2 class="section-title">Reading Paths</h2><div class="reading-paths">')
    asc = sorted(arts, key=lambda a: a['date'])
    for name, blurb in PATHS:
        h.append(f'<div class="path-card"><h3>{esc(name)}</h3><p>{blurb}</p><ol>')
        for a in asc:
            r = path_reason(name, a, ment[a['slug']])
            if r:
                h.append(f'<li><a href="{a["url"]}"><span class="step-t">{esc(a["title"])}</span>'
                         f'<span class="step-r">{esc(r)}</span></a></li>')
        h.append('</ol></div>')
    h.append('</div><div class="divider"></div><p class="section-label">Over Time</p><h2 class="section-title">Timeline</h2>'
             '<div class="timeline">')
    by_year = OrderedDict()
    for a in arts:
        by_year.setdefault(a['year'], Counter())[a['category']] += 1
    mx = max(sum(c.values()) for c in by_year.values())
    for y in sorted(by_year):
        c = by_year[y]
        n = sum(c.values())
        h.append(f'<div class="tl-row"><span class="tl-year">{y}</span><span class="tl-bar" style="width:{n / mx * 100:.1f}%">'
                 f'</span><span class="tl-meta">{n} articles · {", ".join(k for k, _ in c.most_common(2))}</span></div>')
    h.append('</div></main>' + site.footer + '<script>window.GRAPH_DATA=' + json.dumps(data, ensure_ascii=False) +
             ';</script><script src="/assets/js/analysis-graph.js" defer></script></body></html>')
    return ''.join(h)


# ---------------------------------------------------------------- main
def build(posts, check=False):
    site = Site()
    log, images = [], Images(check)
    arts = load_articles(site, posts, images, log)
    ents = entities(site)
    ment = analyse(arts, ents)
    labels = {e['id']: e['canonical'] for e in ents}
    series = series_of(arts)
    files = OrderedDict()
    for i, a in enumerate(arts):
        files[f'articles/{a["slug"]}.html'] = article_page(site, a, i, arts, ment, labels)
    files['index.html'] = index_page(site, arts, series)
    files['all-articles.html'] = all_articles_page(site, arts)
    files['series.html'] = series_page(site, series)
    # keep the old generated_at when nothing on the Analysis page changed, so a no-op sync changes nothing
    old_date = site.graph['generated_at']
    page = analysis_page(site, arts, ents, ment, graph(arts, ents, ment, old_date))
    if page != site.pages['analysis.html']:
        today = datetime.now(timezone.utc).date().isoformat()
        page = analysis_page(site, arts, ents, ment, graph(arts, ents, ment, today))
    files['analysis.html'] = page
    old = dict(site.pages, **{f'articles/{k}.html': v for k, v in site.articles.items()})
    changed = [p for p, c in files.items() if old.get(p) != c]
    if not check:
        for p in changed:
            with open(os.path.join(ROOT, p), 'w', encoding='utf-8') as f:
                f.write(files[p])
    return arts, series, log, changed, images


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--check', action='store_true', help='report what would change without writing')
    args = ap.parse_args()
    posts = fetch_posts()
    arts, series, log, changed, images = build(posts, check=args.check)
    print(f'WordPress: {len(posts)} published posts. Site: {len(arts)} articles, {len(series)} series.')
    for line in log:
        print(line)
    for url in images.failed:
        print(f'WARNING  could not download image, kept remote URL: {url}')
    if images.new:
        print(f'{len(images.new)} new image(s) saved to assets/img')
    if changed:
        print(f'{len(changed)} page(s) {"would change" if args.check else "updated"}:', ', '.join(changed[:12]) +
              (' …' if len(changed) > 12 else ''))
    else:
        print('Already in sync — nothing to change.')
    if args.check and (changed or images.new):
        sys.exit(1)


if __name__ == '__main__':
    main()
