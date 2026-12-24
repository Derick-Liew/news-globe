"""Collect world news and write the files the app reads:

  public/data/latest.json                 the last 24 hours
  public/data/hours/2026-12-23T08.json    one file per past hour (UTC), for the hour search
  public/data/index.json                  which hours are saved

Data: GDELT 2.1 Global Knowledge Graph (free, credit required: https://www.gdeltproject.org/).
Usage: python collector/collect.py [--days 30] [--fill 24]
  --days  how many days of hours to keep; --fill  the most missing hours to collect in one run
"""
import argparse, html, io, json, math, re, sys, urllib.error, urllib.request, zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).parent
CACHE = HERE / "cache"
DATA = HERE.parent / "public" / "data"
HOURS = DATA / "hours"
STAMP = "%Y%m%d%H%M%S"
PER_COUNTRY = 12  # stories kept per country
BASE = "https://data.gdeltproject.org/gdeltv2/"

COUNTRIES = dict(l.strip().split("\t")[:2] for l in (HERE / "countries.txt").read_text("utf-8", "replace").splitlines() if "\t" in l)

# Newsrooms with editors and a corrections process. Only these can make an event "Confirmed".
TRUSTED = set("""reuters.com apnews.com afp.com bbc.com bbc.co.uk theguardian.com nytimes.com washingtonpost.com wsj.com
ft.com bloomberg.com economist.com cnn.com npr.org pbs.org cbsnews.com nbcnews.com abcnews.go.com abcnews.com usatoday.com
latimes.com bostonglobe.com politico.com politico.eu axios.com cnbc.com time.com aljazeera.com dw.com france24.com rfi.fr
euronews.com independent.co.uk telegraph.co.uk thetimes.co.uk news.sky.com irishtimes.com rte.ie cbc.ca ctvnews.ca
globalnews.ca theglobeandmail.com thestar.com abc.net.au smh.com.au theage.com.au sbs.com.au rnz.co.nz nzherald.co.nz
stuff.co.nz straitstimes.com channelnewsasia.com thestar.com.my malaymail.com bernama.com freemalaysiatoday.com
scmp.com japantimes.co.jp nhk.or.jp kyodonews.net asahi.com koreaherald.com koreatimes.co.kr yna.co.kr taipeitimes.com
bangkokpost.com thejakartapost.com rappler.com inquirer.net philstar.com thehindu.com indianexpress.com hindustantimes.com
timesofindia.indiatimes.com ndtv.com dawn.com thedailystar.net timesofisrael.com haaretz.com jpost.com arabnews.com
thenationalnews.com kyivindependent.com themoscowtimes.com news24.com dailymaverick.co.za premiumtimesng.com punchng.com
nation.africa mg.co.za batimes.com.ar mercopress.com""".split())
# "Official" needs feeds taken directly from the responsible agency (USGS, WHO...). None are connected yet.

TOPICS = {  # topic: (headline words, GDELT theme prefixes)
    "Disasters": (r"earthquakes?|quake|floods?|flooding|flooded|hurricane|cyclone|typhoon|tornado(es)?|storms?|wildfires?|fires?|blaze|volcano|eruption|tsunami|landslides?|avalanche|drought|heatwave|blizzard|crash(es|ed)?|derail\w*|collapsed?|explosion|blast|capsiz\w*|sinks|sank|evacuat\w*",
                  ("NATURAL_DISASTER", "MANMADE_DISASTER")),
    "Conflict": (r"war|airstrikes?|strikes? on|missiles?|drones?|troops|military|ceasefire|truce|invasion|rebels?|militants?|hostages?|terror\w*|bomb\w*|shelling|navy|army|nuclear|attack(s|ed)?|tankers?",
                 ("ARMEDCONFLICT", "TERROR", "CEASEFIRE", "MILITARY")),
    "Crime": (r"murder\w*|shooting|shot|gunman|stabb\w*|arrest\w*|police|charged|sentenced|jailed|prison|convicted|trial|court|judge|kidnap\w*|fraud|trafficking|suspects?|killed|killing|homicide|lawsuit|sues",
              ("CRISISLEX_C07", "ARREST", "TRIAL")),
    "Health": (r"virus|outbreak|vaccines?|disease|epidemic|pandemic|cholera|measles|flu|covid|mers|ebola|mpox|cancer|hospitals?|health|fda",
               ("HEALTH_PANDEMIC", "TAX_DISEASE", "MEDICAL")),
    "Politics": (r"president|prime minister|minister|parliament|congress|senate|senators?|elections?|votes?|voting|government|govt|sanctions?|treaty|diplomat\w*|summit|protest\w*|un|united nations|eu|nato|trump|putin|xi|netanyahu|zelensky\w*|white house|supreme court|immigration|ice|visas?|governor|mayor|pope|policy|law|bill|secretary.general|pm|tariffs?",
                 ("ELECTION", "PROTEST", "EPU_POLICY", "SANCTIONS")),
    "Business": (r"stocks?|shares|markets?|econom\w*|inflation|bank|rates?|oil|trade|merger|acqui\w+|billion|deal|layoffs|jobs|earnings|gdp|prices?|wall street|bitcoin|crypto",
                 ("ECON_STOCKMARKET", "ECON_INFLATION", "ECON_TRADE")),
    "Science": (r"nasa|space|scientists?|researchers?|study|climate|asteroid|satellites?|rocket|ai|artificial intelligence|fossils?|species|moon|mars|astronauts?|telescope",
                ("SCIENCE", "ENV_CLIMATECHANGE")),
}
TOPIC_RE = {k: re.compile(rf"\b({v[0]})\b", re.I) for k, v in TOPICS.items()}
# Agreed scope: no celebrity, film or sport. Also drops lists, shopping, adverts and press-release spam.
SKIP = re.compile(r"""\b(nfl|nba|nhl|mlb|ncaa|ufc|wwe|fifa|uefa|ipl|cricket|football|soccer|basketball|baseball|hockey|tennis|golf|rugby|
quarterback|touchdown|playoffs?|premier\ league|champions\ league|world\ cup|bowl|innings|wickets?|odi|t20|test\ match|coach|roster|fantasy|vs\.?|
striker|midfielder|goalkeeper|transfer\ window|super\ bowl|grand\ prix|formula\ 1|f1|olympics?|afcon|league|tournament|
box\ office|movies?|film|trailer|netflix|disney|actor|actress|singer|rapper|album|song|concert|celebrit\w+|kardashian|taylor\ swift|beyonc\w+|
grammy\w*|oscars?|emmys?|golden\ globes?|hollywood|bollywood|tv\ show|season\ \d|episode|premiere|recap|spoilers?|review|avengers|
horoscopes?|50\ cent|jackass|oil\ change|zodiac|recipes?|lottery|powerball|mega\ millions|jackpot|crossword|wordle|obituar\w+|deals?\ of|best\ .*\ deals|gift\ guide|coupon|
how\ to|things\ to|market\ size|market\ report|forecast\ to\ 20\d\d|shareholder|investors?\ alert|class\ action|nasdaq|nyse|price\ target|
weather\ forecast|photos?\ of|quiz|podcast|santa|christmas\ (gifts?|movies?|lights|tree|songs?))\b""", re.I | re.X)
SKIP_URL = re.compile(r"/(sports?|football|cricket|entertainment|celebrit\w+|lifestyle|movies?|music|horoscopes?|obituar\w+|recipes?|opinions?|press-?releases?|tv|showbiz|culture)/", re.I)
STOP = set("""a an the and or of to in on at for with from by as is are was were be been it its this that after before over under into
out up down off new says say said will would could can may more than about how why what when where who his her their our your you he she they we
i not no amid us year years day days first one two news live update updates latest report reports breaking video watch here have has had just
but if so all man woman people get gets make makes against during while two three""".split())


def day_slots():
    """The 15-minute files of the last 24 hours. Each file is named after the END of its 15 minutes."""
    t = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    t -= timedelta(minutes=t.minute % 15)
    return [(t - timedelta(minutes=15 * i)).strftime(STAMP) for i in range(96)]


def hour_slots(h):
    return [(h + timedelta(minutes=15 * i)).strftime(STAMP) for i in range(1, 5)]


def when(stamp):
    return datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc)


def parse(raw):
    out = []
    for line in raw.decode("utf-8", "replace").split("\n"):
        c = line.split("\t")
        if len(c) < 27 or not c[4].startswith("http"):
            continue
        m = re.search(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", c[26])
        if not m:
            continue
        locs = []
        for l in c[10].split(";"):
            p = l.split("#")
            if len(p) == 9 and p[5] and p[6]:
                locs.append([int(p[0]), p[1], p[2], round(float(p[5]), 3), round(float(p[6]), 3), int(p[8] or 0)])
        themes = sorted({t for t in c[7].split(";") if any(t.startswith(x) for v in TOPICS.values() for x in v[1])})
        out.append({"t": c[1], "d": c[3].lower(), "u": c[4], "h": html.unescape(m[1]).strip(), "l": locs, "k": themes})
    return out


def load(slot, keep=True):
    """Articles of one 15-minute file. None means the file could not be read, so gaps are reported and not hidden."""
    f = CACHE / f"{slot}.json"
    if f.exists():
        return json.loads(f.read_text("utf-8"))
    for attempt in range(2):
        try:
            with urllib.request.urlopen(BASE + slot + ".gkg.csv.zip", timeout=40) as r:
                z = zipfile.ZipFile(io.BytesIO(r.read()))
            rows = parse(z.read(z.namelist()[0]))
            if keep:
                f.write_text(json.dumps(rows, ensure_ascii=False), "utf-8")
            return rows
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except (OSError, zipfile.BadZipFile):
            pass
    return None


def clean(h):
    h = re.sub(r"\s+", " ", h).strip()
    for sep in (" | ", " – ", " — ", " - ", " � ", " :: ", " « ", " » "):  # drop "| Site Name" endings
        head, s, _ = h.partition(sep) if sep == " | " else h.rpartition(sep)
        if s and len(head) >= 25:
            h = head
    if " | " in h and len(h.split(" | ")[0]) < 25:  # "Arab News | Headline"
        h = h.split(" | ", 1)[1]
    return h.strip(" -|–—�")


def tokens(h):
    w = re.findall(r"[a-z0-9]+", re.sub(r"['’]s\b", "", h.lower()))
    return {re.sub(r"(ing|ed|es|s)$", "", x) if len(x) > 5 else x for x in w if x not in STOP and len(x) > 1}


def cluster(arts):
    """Greedy grouping of similar headlines (TF-IDF cosine against each group's average)."""
    df = Counter(t for a in arts for t in a["w"])
    n = len(arts)
    idf = {t: math.log(n / c) for t, c in df.items()}
    groups, index = [], defaultdict(set)
    for a in sorted(arts, key=lambda a: a["t"]):
        norm = math.sqrt(sum(idf[t] ** 2 for t in a["w"])) or 1
        v = {t: idf[t] / norm for t in a["w"]}
        cand = Counter(g for t in v if df[t] < n * 0.05 for g in index[t])
        best, score = None, 0.42
        for g, shared in cand.items():
            if shared < 2:
                continue
            c = groups[g]
            s = sum(x * c["v"].get(t, 0) for t, x in v.items()) / c["n"]
            if s > score:
                best, score = g, s
        if best is None:
            best = len(groups)
            groups.append({"a": [], "v": defaultdict(float), "n": 1})
        g = groups[best]
        g["a"].append(a)
        for t, x in v.items():
            g["v"][t] += x
            index[t].add(best)
        g["n"] = math.sqrt(sum(x * x for x in g["v"].values()))
    return [(g["a"], g["v"], idf) for g in join([g for g in groups if len(g["a"]) >= 2])]


def join(groups):
    """Join groups that turned out to be the same event, until nothing changes."""
    while True:
        kept, by_word = [], defaultdict(set)
        for g in sorted(groups, key=lambda g: -len(g["a"])):
            top = sorted(g["v"], key=g["v"].get, reverse=True)[:8]
            near = Counter(k for t in top for k in by_word[t])
            host, best = None, 0
            for k, shared in near.most_common(20):
                h = kept[k]
                s = sum(x * h["v"].get(t, 0) for t, x in g["v"].items()) / (g["n"] * h["n"])
                # Same words, or the same main names in both (Trump + Eisenkot + Israel).
                if (s > 0.45 and shared >= 2 or s > 0.33 and shared >= 4) and s > best:
                    host, best = h, s
            if host:
                host["a"] = host["a"] + g["a"]
                for t, x in g["v"].items():
                    host["v"][t] += x
                host["n"] = math.sqrt(sum(x * x for x in host["v"].values()))
            else:
                for t in top:
                    by_word[t].add(len(kept))
                kept.append(g)
        if len(kept) == len(groups):
            return kept
        groups = kept


GAZA = {"Gaza", "Gaza City", "Gaza Strip", "Khan Younis", "Khan Yunis", "Rafah", "Deir Al-Balah", "Jabalia"}  # GDELT files these under Israel
NOT_PLACE = re.compile(r"red cross|university|airport|college|hospital|church", re.I)


CENTRES = {}  # country code -> map position, learned from the articles


def locate(arts):
    """Vote per article, so one long article cannot decide the place. Falls back to the country when unsure."""
    country, place, info = Counter(), Counter(), {}
    for a in arts:
        if not a["l"]:
            continue
        title, w = a["h"].lower(), Counter()
        first = min(l[5] for l in a["l"])
        for l in a["l"]:
            name = l[1].split(",")[0]
            if NOT_PLACE.search(name):
                continue
            s = 1 + (2 if l[5] == first else 0)
            if m := re.search(rf"\b(in |at |near |on |across |hits? |off |inside )?(the |southern |northern |eastern |western |central )?{re.escape(name.lower())}\b", title):
                s += 16 if m[1] else 6  # "in Ukraine" says where; "Russian missiles" only says who
            w[(l[2], None if l[0] == 1 else name)] += s
            if l[0] != 1:
                info[(l[2], name)] = l
        tot = sum(w.values())
        if not tot:
            continue
        for (cc, name), s in w.items():
            country[cc] += s / tot
            if name:
                place[(cc, name)] += s / tot
    if not country:
        return None
    cc, votes = country.most_common(1)[0]
    total = sum(country.values())
    if votes / total < 0.4:
        return None  # sources disagree about the country: do not guess
    cname = COUNTRIES.get(cc, cc)
    inside = [(p[1], v) for p, v in place.most_common() if p[0] == cc]
    if inside and inside[0][0] in GAZA and sum("gaza" in a["h"].lower() for a in arts) >= len(arts) * 0.3:
        return {"country": "Gaza Strip", "place": "Gaza Strip", "lat": 31.42, "lon": 34.36, "precision": "region"}
    # The country comes first. A city or state is shown only when most reports agree and a headline names it.
    if inside and inside[0][1] / votes >= 0.4 and any(inside[0][0].lower() in a["h"].lower() for a in arts):
        l = info[(cc, inside[0][0])]
        if inside[0][0][:6].lower() != cname[:6].lower() and inside[0][0] not in GAZA:
            return {"country": cname, "place": f"{inside[0][0]}, {cname}", "lat": l[3], "lon": l[4], "precision": "city" if l[0] in (3, 4) else "region"}
    if cc not in CENTRES:
        return None
    return {"country": cname, "place": cname, "lat": CENTRES[cc][0], "lon": CENTRES[cc][1], "precision": "country"}


def topic(arts):
    s = Counter()
    for a in arts:
        for k, r in TOPIC_RE.items():
            s[k] += 2 * len({m[0].lower() for m in r.findall(a["h"])}) + 0.3 * any(x.startswith(TOPICS[k][1]) for x in a["k"])
    k, v = s.most_common(1)[0]
    return k if v / len(arts) >= 1 else None


def trusted(d):
    return d in TRUSTED or any(d.endswith("." + t) for t in TRUSTED)


def build(group, now):
    arts, _, idf = group
    seen = {}
    for a in sorted(arts, key=lambda a: a["t"]):
        seen.setdefault(a["d"], a)  # one vote per outlet
    arts = list(seen.values())
    where, what = locate(arts), topic(arts)
    if not where or not what:
        return None
    # The same headline on many sites is one wire story, so it counts as one report.
    reports = len({frozenset(a["w"]) for a in arts})
    # How alike the headlines are, counting repeated wire copies once (1 = identical, 0 = unrelated).
    vec, uniq = defaultdict(float), {frozenset(a["w"]) for a in arts}
    for w in uniq:
        n = math.sqrt(sum(idf[t] ** 2 for t in w))
        for t in w:
            vec[t] += idf[t] / n
    alike = (sum(x * x for x in vec.values()) - len(uniq)) / max(1, len(uniq) * (len(uniq) - 1))
    if len(uniq) == 1:
        alike = 1
    if alike < 0.31:
        return None  # many different local stories, not one event
    good = [a for a in arts if trusted(a["d"])]
    # Only trusted headlines that clearly tell this same story count towards "Confirmed".
    size = math.sqrt(sum(x * x for x in vec.values()))
    fits = lambda w: sum(idf[t] * vec[t] for t in w) / (size * math.sqrt(sum(idf[t] ** 2 for t in w))) >= 0.45
    confirmed_by = len({w for a in good if fits(w := frozenset(a["w"]))})
    label = ("Confirmed" if confirmed_by >= 3
             else "Developing" if good else "Unverified")
    mean = Counter(t for a in arts for t in a["w"])
    # Loose groups (many local stories that only share common words) have no words most headlines agree on.
    if sum(c >= len(arts) * 0.5 for c in mean.values()) < 2:
        return None
    pick = max(good or arts, key=lambda a: ("�" not in a["h"], sum(mean[t] for t in a["w"]) / (len(a["w"]) + 3)))
    age = (now - when(max(a["t"] for a in arts))).total_seconds() / 3600
    order = sorted(arts, key=lambda a: (a is not pick, not trusted(a["d"]), a["t"]))
    return {"title": pick["h"], "topic": what, "label": label, **where, "first": when(min(a["t"] for a in arts)).isoformat(),
            "outlets": len(arts), "reports": reports, "score": round((reports + 2 * confirmed_by) * (1 if good else 0.4) * 0.5 ** (age / 12), 2),
            "sources": [{"name": a["d"], "url": a["u"], "title": a["h"], "trusted": trusted(a["d"])} for a in order[:12]]}


def make(files, now):
    """Turn raw articles into ranked events, with every country kept."""
    arts, urls = [], set()
    for a in (a for g in files for a in g):
        if a["u"] in urls or SKIP_URL.search(a["u"]):
            continue
        urls.add(a["u"])
        h = clean(a["h"])
        w = tokens(h)
        if len(w) >= 4 and not SKIP.search(h):
            arts.append({**a, "h": h, "w": w})
            for l in a["l"]:
                if l[0] == 1:
                    CENTRES[l[2]] = l[3:5]
    events = sorted((e for g in cluster(arts) if len({a["d"] for a in g[0]}) >= 2 and (e := build(g, now))), key=lambda e: -e["score"])
    keep, per = [], Counter()
    for e in events:
        c = e["country"]
        # Two outlets are enough only for countries that get little coverage.
        if per[c] >= PER_COUNTRY or (e["outlets"] < 3 and per[c] >= 3):
            continue
        per[c] += 1
        keep.append({"id": len(keep) + 1, **e})
    return keep, len(urls)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")
    tmp.replace(path)  # the app never sees a half-written file


def save_hour(h, now):
    names = hour_slots(h)
    with ThreadPoolExecutor(4) as ex:
        got = [g for g in ex.map(lambda n: load(n, keep=now - h < timedelta(hours=25)), names) if g is not None]
    # GDELT is sometimes late: wait for a complete hour, but accept gaps after three hours.
    if not got or (len(got) < 4 and now - h < timedelta(hours=4)):
        return False
    events, n = make(got, h + timedelta(hours=1))
    write(HOURS / f"{h:%Y-%m-%dT%H}.json", {"from": h.isoformat(), "to": (h + timedelta(hours=1)).isoformat(), "articles": n,
                                            "missingFiles": 4 - len(got), "events": events})
    return True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--fill", type=int, default=24)
    o = p.parse_args()
    CACHE.mkdir(exist_ok=True)
    now = datetime.now(timezone.utc)

    names = day_slots()
    with ThreadPoolExecutor(4) as ex:
        got = {n: g for n, g in zip(names, ex.map(load, names)) if g is not None}
    if not got:
        sys.exit("No GDELT files could be downloaded; nothing was changed.")
    end = when(max(got))
    events, n = make(got.values(), end)
    write(DATA / "latest.json", {"from": when(min(got)).isoformat(), "to": end.isoformat(), "articles": n,
                                 "missingFiles": len(names) - len(got), "events": events})
    print(f"latest: {n} articles, {len(got)}/{len(names)} files, {len(events)} events, {len({e['country'] for e in events})} countries")

    this_hour = now.replace(minute=0, second=0, microsecond=0)
    wanted = [this_hour - timedelta(hours=i) for i in range(1, o.days * 24 + 1)]
    keep = {f"{h:%Y-%m-%dT%H}" for h in wanted}
    HOURS.mkdir(parents=True, exist_ok=True)
    for f in HOURS.glob("*.json"):
        if f.stem not in keep:
            f.unlink()
    todo = [h for h in wanted if not (HOURS / f"{h:%Y-%m-%dT%H}.json").exists()][: o.fill]
    done = sum(save_hour(h, now) for h in todo)
    have = sorted(f.stem for f in HOURS.glob("*.json"))
    write(DATA / "index.json", {"hours": have})
    print(f"hours: {done} of {len(todo)} added, {len(have)} saved")

    old = (now - timedelta(hours=27)).strftime(STAMP)
    for f in CACHE.glob("*.json"):
        if f.stem < old:
            f.unlink()


if __name__ == "__main__":
    main()
