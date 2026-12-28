#!/usr/bin/env python3
"""build.py: draws this profile's pictures (assets/*.svg) and writes README.md.

The profile looks like the portfolio, a game launcher: a hero, a library, a loadout, patch
notes and trophies. Its text and its art (the covers, the world behind each title) are
read from the portfolio, so the two cannot disagree. Run it after they change there:

    python3 tools/build.py [path to the portfolio repo, default ../portfolio]

It needs Google Chrome (to measure text) and the network (to fetch the display font, which is
embedded in each picture, as the art is: a picture on GitHub cannot load another file)."""
import base64, html, json, pathlib, re, subprocess, sys, tempfile, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORTFOLIO = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "portfolio"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

# The portfolio's own colours (its app/globals.css).
INK, RAIL, PANEL, TEXT, SOFT, DIM, FAINT, ACCENT, CORAL = "#0f0c14", "#1a1621", "#231e2c", "#f3eef8", "#d8d0e2", "#aea5bb", "#8f869d", "#ff7a66", "#ff5d47"
TONE = {"live": "#57d39b", "dev": "#ffb224", "shipped": "#6ca8ff", "idle": "#9a90b0"}
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,monospace"
CANVAS = {"sans": '-apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif', "mono": 'ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace', "display": "U"}

# What he has done, each backed by a title of the portfolio: (title's slug, trophy, detail).
TROPHIES = [
    ("solstale", "Shipped a game on Steam", "Solstale, a 2D action platformer I designed, programmed and published."),
    ("firmfy", "Three products in production", "Firmfy, verdelaw.com and LaneQuarters are live."),
    ("firmfy", "A Word editor in the browser", "Firmfy Draft, built on a fork of ONLYOFFICE Docs."),
    ("kavat", "A Linux distribution of my own", "Kavat OS, on Arch, with its own parts written in Rust."),
]
PHRASES = ["Full-stack software engineer.", "I build whole product modules.", "From game dev to products people work in."]

esc = lambda s: html.escape(str(s), quote=True)


# ---------- the portfolio's content ----------
def one(pattern, text, flags=re.S):
    m = re.search(pattern, text, flags)
    return m.group(1) if m else ""

def unquote(s):
    return s.replace('\\"', '"').replace("\\'", "'")

def read_profile():
    s = (PORTFOLIO / "content/profile.ts").read_text()
    p = {k: unquote(one(rf'\b{k}:\s*"((?:[^"\\]|\\.)*)"', s)) for k in ["name", "role", "location", "email", "github", "linkedin", "site", "now", "headline", "sub"]}
    p["about"] = [unquote(x) for x in re.findall(r'"((?:[^"\\]|\\.)*)"', one(r"about:\s*\[(.*?)\],\s*howIWork", s))]
    skills = s[s.index("skills: ["):s.index("experience: [")]
    cuts = [m.start() for m in re.finditer(r'group:\s*"', skills)] + [len(skills)]
    p["skills"] = [(one(r'group:\s*"([^"]+)"', skills[a:b]), re.findall(r'name:\s*"([^"]+)"', skills[a:b])) for a, b in zip(cuts, cuts[1:])]
    return p

def read_titles():
    index = (PORTFOLIO / "content/titles/index.ts").read_text()
    files = dict(re.findall(r'import \{ (\w+) \} from "\./([\w-]+)";', index))
    out = []
    for var in re.findall(r"\b(\w+),", one(r"titles: Title\[\] = \[(.*?)\];", index)):
        s = (PORTFOLIO / f"content/titles/{files[var]}.ts").read_text()
        out.append({
            "slug": one(r'slug:\s*"([^"]+)"', s), "name": one(r'name:\s*"([^"]+)"', s), "shelf": one(r'shelf:\s*"([^"]+)"', s),
            "short": one(r'short:\s*"([^"]+)"', s), "tone": one(r'status:\s*\{\s*tone:\s*"(\w+)"', s),
            "tagline": unquote(one(r'tagline:\s*"((?:[^"\\]|\\.)*)"', s)),
            "colors": re.findall(r"#[0-9A-Fa-f]{6}", one(r"colors:\s*\[(.*?)\]", s)),
            "notes": [(d, unquote(t)) for d, t in re.findall(r'date:\s*"(\d{4}-\d{2}-\d{2})",\s*text:\s*"((?:[^"\\]|\\.)*)"', s)],
        })
    return out


# ---------- the display font, embedded, and the width of every text ----------
def fetch_font(chars):
    url = "https://fonts.googleapis.com/css2?family=Unbounded:wght@800&text=" + urllib.parse.quote("".join(sorted(set(chars))))
    css = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30).read().decode()
    data = urllib.request.urlopen(one(r"src:\s*url\(([^)]+)\)", css), timeout=30).read()
    return '@font-face{font-family:"U";font-weight:800;src:url(data:font/woff2;base64,' + base64.b64encode(data).decode() + ') format("woff2")}'

class Widths:
    """Text widths, measured by Chrome. The first pass only records what is asked."""
    def __init__(self): self.asked, self.known = {}, None
    def __call__(self, text, size, fam="sans", weight=600):
        key = f"{weight} {size}px {CANVAS[fam]}|{text}"
        if self.known is None: self.asked[key] = (f"{weight} {size}px {CANVAS[fam]}", text); return 0.0
        return self.known[key]
    def measure(self, font_css):
        page = ("<!doctype html><style>" + font_css + "</style><body><script>document.fonts.load('800 40px U').then(function(){var c=document.createElement('canvas').getContext('2d'),o={},q="
                + json.dumps(self.asked) + ";for(var k in q){c.font=q[k][0];o[k]=c.measureText(q[k][1]).width}document.body.innerHTML='<pre id=o>'+JSON.stringify(o).replace(/</g,'\\\\u003c')+'</pre>'})</script>")
        with tempfile.TemporaryDirectory() as tmp:
            f = pathlib.Path(tmp) / "measure.html"; f.write_text(page)
            dom = subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/profile", "--virtual-time-budget=4000", "--dump-dom", f.as_uri()], capture_output=True, text=True, timeout=120).stdout
        self.known = json.loads(html.unescape(one(r'<pre id="?o"?>(.*?)</pre>', dom)))
        assert len(self.known) == len(self.asked) and all(v > 0 for v in self.known.values()), "Chrome did not measure every text"

W = Widths()
FONT = ""


# ---------- drawing ----------
def text(x, y, s, size, fam="sans", weight=600, fill=TEXT, anchor="", track=0.0, pin=True, extra=""):
    """One line of text. pin fixes its width to what Chrome measured, so it lays out the same on every system."""
    family = {"sans": SANS, "mono": MONO, "display": "U"}[fam]
    length = ""
    if pin and fam != "display":
        w = W(s, size, fam, weight) + track * size * max(len(s) - 1, 0)
        length = f' textLength="{w:.1f}"' if w else ""
    a = f' text-anchor="{anchor}"' if anchor else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size}" font-weight="{weight}" fill="{fill}"{a}{length}{extra}>{esc(s)}</text>'

def width(s, size, fam="sans", weight=600, track=0.0):
    return W(s, size, fam, weight) + track * size * max(len(s) - 1, 0)

def fit(s, size, limit, fam="display", weight=800):
    """The largest size, up to `size`, at which the text is no wider than `limit`."""
    w = W(s, size, fam, weight)
    return size if w <= limit or not w else round(size * limit / w, 1)

def glyph(d, x, y, scale, stroke, sw=1.6, opacity=1):
    return f'<path d="{esc(d)}" transform="translate({x} {y}) scale({scale})" fill="none" stroke="{stroke}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" opacity="{opacity}"/>'

def wrap(s, limit):
    lines, cur = [], ""
    for word in s.split():
        if cur and len(cur) + 1 + len(word) > limit: lines.append(cur); cur = word
        else: cur = (cur + " " + word).strip()
    return lines + [cur] if cur else lines

def svg(w, h, body, label, font=True):
    style = f"<style>{FONT}</style>" if font else ""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{esc(label)}">{style}{body}</svg>\n'

def art(path):
    """One of the portfolio's pictures, embedded."""
    return "data:image/webp;base64," + base64.b64encode((PORTFOLIO / "public" / path).read_bytes()).decode()

def shade(ident, x1, y1, x2, y2, dark):
    """The dark that keeps words readable over a picture: from the first point to nothing at the second."""
    return (f'<linearGradient id="{ident}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"><stop offset="0" stop-color="{INK}" stop-opacity="{dark}"/>'
            f'<stop offset="1" stop-color="{INK}" stop-opacity="0"/></linearGradient>')


def hero(p, titles):
    featured = [t for t in titles if t["shelf"] == "featured"]
    d = [f'<defs><clipPath id="c"><rect width="1200" height="430" rx="28"/></clipPath><clipPath id="case"><rect width="132" height="198" rx="7"/></clipPath>{shade("left", 0, 0, 0.66, 0, 0.92)}{shade("foot", 0, 1, 0, 0.3, 0.8)}</defs>'
         f'<g clip-path="url(#c)"><rect width="1200" height="430" fill="{INK}"/>'
         # the portfolio's first screen, drifting
         f'<image href="{art("worlds/home.webp")}" width="1320" height="430" x="-60" preserveAspectRatio="xMidYMid slice"><animate attributeName="x" values="-60;0;-120;-60" dur="40s" repeatCount="indefinite"/></image>'
         '<rect width="1200" height="430" fill="url(#left)"/><rect width="1200" height="430" fill="url(#foot)"/>']
    # the featured titles, held like a hand of game cases that opens
    mid = (len(featured) - 1) / 2
    at = lambda angle: f"{angle:.1f} 955 920"
    for n, t in enumerate(featured):
        angle = (n - mid) * 5.8
        d.append(f'<g transform="rotate({at(angle)})"><animateTransform attributeName="transform" type="rotate" values="{at(0)};{at(0)};{at(angle * 1.12)};{at(angle)}" keyTimes="0;.2;.75;1" calcMode="spline" keySplines="0 0 1 1;.2 .7 .2 1;.4 0 .4 1" dur="1.5s" fill="freeze"/>'
                 f'<g transform="translate(889 216)"><g clip-path="url(#case)"><image href="{art("covers/" + t["slug"] + ".webp")}" width="132" height="198"/><rect width="132" height="9" fill="{CORAL}"/></g>'
                 '<rect x=".5" y=".5" width="131" height="197" rx="6.5" fill="none" stroke="#fff" stroke-opacity=".2"/></g></g>')
    # who, and what he is doing now
    d.append(f'<circle cx="72" cy="97" r="6" fill="{TONE["live"]}"/><circle cx="72" cy="97" r="6" fill="none" stroke="{TONE["live"]}" stroke-width="2"><animate attributeName="r" values="6;16" dur="2.4s" repeatCount="indefinite"/><animate attributeName="opacity" values=".7;0" dur="2.4s" repeatCount="indefinite"/></circle>')
    d.append(text(92, 102.5, p["now"].upper(), 15, "mono", 500, SOFT, track=0.14))
    size = fit(p["name"], 66, 610)
    d.append(text(62, 182, p["name"], size, "display", 800))
    # the headline types itself, one phrase after another; the first is what a still picture shows
    n = len(PHRASES)
    for i, phrase in enumerate(PHRASES):
        w = width(phrase, 27)
        a, b, c = 0.30 / n, 0.80 / n, 0.95 / n      # typed, held, erased: shares of the whole cycle
        times = f"0;{a:.3f};{b:.3f};{c:.3f};1"
        begin = f"{i * 4}s"
        first = w if i == 0 else 0
        d.append(f'<clipPath id="p{i}"><rect x="62" y="208" height="40" width="{first:.1f}"><animate attributeName="width" values="0;{w:.1f};{w:.1f};0;0" keyTimes="{times}" dur="{n * 4}s" begin="{begin}" repeatCount="indefinite"/></rect></clipPath>')
        d.append(f'<g clip-path="url(#p{i})">' + text(62, 237, phrase, 27) + "</g>")
        d.append(f'<rect y="213" width="3" height="30" fill="{ACCENT}" x="{62 + first + 5:.1f}" opacity="{1 if i == 0 else 0}"><animate attributeName="x" values="67;{67 + w:.1f};{67 + w:.1f};67;67" keyTimes="{times}" dur="{n * 4}s" begin="{begin}" repeatCount="indefinite"/>'
                 f'<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;{c:.3f};{c + 0.001:.3f};1" dur="{n * 4}s" begin="{begin}" repeatCount="indefinite"/></rect>')
    sentences = re.split(r"(?<=\.)\s+", p["sub"])        # a full stop inside a word (Next.js) ends nothing
    d.append(text(62, 290, " ".join(sentences[:2]), 18, "sans", 400, SOFT))
    d.append(text(62, 316, " ".join(sentences[2:]), 18, "sans", 400, SOFT))
    for x, (k, v) in zip([62, 300, 500], [("Role", "Full-stack engineer"), ("Based in", p["location"]), ("Speaks", "English · Spanish")]):
        d.append(text(x, 366, k.upper(), 12, "mono", 500, FAINT, track=0.14) + text(x, 391, v, 17))
    d.append("</g>")
    return svg(1200, 430, "".join(d), f'{p["name"]}, {p["role"]}. {p["now"]}.')


def button(label, primary=False, icon=""):
    s = label.upper()
    w = width(s, 15, "display", 800, 0.05)
    total = round(w + (64 if icon else 48) + (4 if icon else 0))
    fill, ink = (ACCENT, INK) if primary else (PANEL, TEXT)
    body = f'<rect x="1" y="1" width="{total - 2}" height="54" rx="13" fill="{fill}" stroke="#fff" stroke-opacity="{0 if primary else .14}"/>'
    x = 24
    if icon: body += glyph(icon, 20, 16, 1, ink, 2.2); x = 52
    body += f'<text x="{x}" y="33.5" font-family="U" font-size="15" font-weight="800" fill="{ink}" letter-spacing=".75">{esc(s)}</text>'
    return svg(total, 56, body, label)


def card(t, n):
    c = t["colors"]
    size = fit(t["name"], 40, 400)
    label = t["short"].upper()
    width(label, 15, "mono", 600, 0.08)                                    # asked in the first pass too, in case it is needed
    small = 18 if width(label, 18, "mono", 600, 0.08) <= 396 else 15       # a long status line is set smaller, never cut
    d = [f'<defs><clipPath id="c"><rect width="480" height="270" rx="22"/></clipPath>{shade("foot", 0, 1, 0.25, 0.2, 0.92)}{shade("top", 0, 0, 0, 0.42, 0.72)}'
         '<linearGradient id="s" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".22"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient></defs>',
         f'<g clip-path="url(#c)"><rect width="480" height="270" fill="{c[1]}"/><image href="{art("worlds/" + t["slug"] + ".webp")}" width="480" height="270" preserveAspectRatio="xMaxYMid slice"/>'
         '<rect width="480" height="270" fill="url(#foot)"/><rect width="480" height="270" fill="url(#top)"/>',
         f'<circle cx="38" cy="43" r="6" fill="{TONE.get(t["tone"], FAINT)}"/>', text(54, 49.5, label, small, "mono", 600, "#ffffff", track=0.08, extra=' fill-opacity=".86"'),
         text(32, 222, t["name"], size, "display", 800), f'<rect x="32" y="238" width="46" height="4" rx="2" fill="{c[2]}"/>',
         # a shine passes over it now and then
         f'<rect x="-200" y="-40" width="150" height="360" fill="url(#s)" transform="skewX(-20)"><animate attributeName="x" values="-200;-200;760;760" keyTimes="0;0.78;0.93;1" dur="8s" begin="{n * 0.7:.1f}s" repeatCount="indefinite"/></rect>',
         '<rect x=".75" y=".75" width="478.5" height="268.5" rx="21.5" fill="none" stroke="#fff" stroke-opacity=".12" stroke-width="1.5"/></g>']
    return svg(480, 270, "".join(d), f'{t["name"]}. {t["short"]}.')


def loadout(p):
    d, y = [], 34
    for g, (group, items) in enumerate(p["skills"]):
        if g: d.append(f'<rect x="40" y="{y - 17}" width="1120" height="1" fill="#fff" opacity=".09"/>'); y += 0
        d.append(text(40, y + 26, group.upper(), 14, "mono", 500, FAINT, track=0.14))
        x, row = 262, y
        for item in items:
            w = width(item, 18) + 32
            if x + w > 1160: x, row = 262, row + 50
            d.append(f'<rect x="{x:.1f}" y="{row}" width="{w:.1f}" height="40" rx="10" fill="{PANEL}" stroke="#fff" stroke-opacity=".06"/>' + text(x + 16, row + 26.5, item, 18))
            x += w + 10
        y = row + 40 + 34
    h = y - 17 + 18
    body = f'<rect x=".75" y=".75" width="1198.5" height="{h - 1.5}" rx="24" fill="{RAIL}" stroke="#fff" stroke-opacity=".07" stroke-width="1.5"/>' + "".join(d)
    return svg(1200, h, body, "Loadout. " + ". ".join(f"{g}: {', '.join(i)}" for g, i in p["skills"]) + ".", font=False)


def news(titles):
    by = {t["slug"]: t for t in titles}
    notes = sorted(((d, t, note) for t in titles for d, note in t["notes"]), key=lambda x: x[0], reverse=True)[:4]
    months = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
    left, y = [text(36, 54, "PATCH NOTES", 14, "mono", 500, FAINT, track=0.14)], 92
    for date, t, note in notes:
        when = f"{months[int(date[5:7]) - 1]} {int(date[8:])}, {date[:4]}"
        left.append(f'<rect x="36" y="{y - 14}" width="16" height="16" rx="5" fill="{t["colors"][0]}" stroke="{t["colors"][2]}" stroke-opacity=".7"/>' + text(62, y, t["name"], 17) +
                    text(604, y, when, 13, "mono", 500, FAINT, anchor="end", pin=False))
        for k, line in enumerate(wrap(note, 62)[:2]):
            left.append(text(36, y + 27 + k * 23, line, 16, "sans", 400, DIM, pin=False))
        y += 96
    h = y - 96 + 27 + 23 + 34
    right, y = [text(700, 54, "TROPHIES", 14, "mono", 500, FAINT, track=0.14)], 78
    star = "M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"
    for slug, title, detail in TROPHIES:
        c = by[slug]["colors"]
        right.append(f'<rect x="700" y="{y}" width="50" height="50" rx="13" fill="{c[2]}" fill-opacity=".16"/>' + glyph(star, 713, y + 13, 1, c[2], 1.8) + text(766, y + 21, title, 17))
        for k, line in enumerate(wrap(detail, 48)[:2]):
            right.append(text(766, y + 43 + k * 21, line, 15, "sans", 400, DIM, pin=False))
        y += (h - 78 - 20) / len(TROPHIES)
    panel = lambda x, w: f'<rect x="{x + .75}" y=".75" width="{w - 1.5}" height="{h - 1.5}" rx="24" fill="{RAIL}" stroke="#fff" stroke-opacity=".07" stroke-width="1.5"/>'
    label = "Patch notes: " + " ".join(f"{t['name']}, {d}: {n}." for d, t, n in notes) + " Trophies: " + " ".join(f"{a}: {b}" for _, a, b in TROPHIES)
    return svg(1200, round(h), panel(0, 640) + panel(664, 536) + "".join(left) + "".join(right), label, font=False)


# ---------- the page ----------
def readme(p, titles):
    site = "https://" + p["site"]
    cards = "\n".join(f'  <a href="{site}/{t["slug"]}"><img src="assets/title-{t["slug"]}.svg" width="32%" alt="{esc(t["name"])}. {esc(t["short"])}. {esc(t["tagline"])}"></a>' for t in titles)
    linkedin = f'\n  <a href="{p["linkedin"]}"><img src="assets/btn-linkedin.svg" height="44" alt="LinkedIn"></a>' if p["linkedin"] else ""
    skills = ". ".join(f"{g}: {', '.join(i)}" for g, i in p["skills"])
    return f"""<a href="{site}"><img src="assets/hero.svg" width="100%" alt="{esc(p['name'])}, {esc(p['role'])}. {esc(p['now'])}. {esc(p['sub'])}"></a>

<p align="center">
  <a href="{site}"><img src="assets/btn-portfolio.svg" height="44" alt="Open the portfolio"></a>
  <a href="{site}/resume"><img src="assets/btn-resume.svg" height="44" alt="Résumé"></a>
  <a href="mailto:{p['email']}"><img src="assets/btn-email.svg" height="44" alt="Email me"></a>{linkedin}
</p>

{p['about'][0]}

{p['about'][1]}

### Library

Each one opens in [my portfolio]({site}), with what I built in it and how.

<p align="center">
{cards}
</p>

### Loadout

<a href="{site}/#skills"><img src="assets/loadout.svg" width="100%" alt="{esc(skills)}"></a>

### Patch notes and trophies

<a href="{site}"><img src="assets/news.svg" width="100%" alt="The latest patch notes of my projects, and four trophies: a game shipped on Steam, three products in production, a Word editor in the browser and a Linux distribution of my own."></a>

### The last year, played

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/walberh96/walberh96/output/snake-dark.svg">
  <img src="https://raw.githubusercontent.com/walberh96/walberh96/output/snake.svg" width="100%" alt="My contributions of the last year, eaten by a snake.">
</picture>

<sub>This page is drawn by a script from the same content as my portfolio, so the two cannot disagree. {p['location']} · {p['email']}</sub>
"""


def build(p, titles):
    files = {"hero.svg": hero(p, titles), "loadout.svg": loadout(p), "news.svg": news(titles),
             "btn-portfolio.svg": button("Open the portfolio", True, "M8 5.5v13l11-6.5z"), "btn-resume.svg": button("Résumé"), "btn-email.svg": button("Email me")}
    if p["linkedin"]: files["btn-linkedin.svg"] = button("LinkedIn")
    for n, t in enumerate(titles): files[f"title-{t['slug']}.svg"] = card(t, n)
    return files


if __name__ == "__main__":
    profile, titles = read_profile(), read_titles()
    assert profile["site"] and len(titles) >= 5 and all(len(t["colors"]) == 3 for t in titles), "could not read the portfolio's content"
    display = profile["name"] + "".join(t["name"] for t in titles) + "OPEN THE PORTFOLIO RÉSUMÉ EMAIL ME LINKEDIN"
    FONT = fetch_font(display)
    build(profile, titles)          # first pass: only asks for the widths it needs
    W.measure(FONT)
    out = ROOT / "assets"; out.mkdir(exist_ok=True)
    for old in out.glob("*.svg"): old.unlink()
    files = build(profile, titles)
    for name, body in files.items(): (out / name).write_text(body)
    (ROOT / "README.md").write_text(readme(profile, titles))
    print(f"OK: {len(files)} pictures, {len(titles)} titles, README.md, for {profile['site']}")
