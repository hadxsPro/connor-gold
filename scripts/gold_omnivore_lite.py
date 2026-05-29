"""
GOLD OMNIVORE LITE — Version embarquée pour Colab/Kaggle.
Contient les collecteurs essentiels : Wikipedia, RestCountries, RSS, GitHub, Reddit.
Version complète : github.com/hadxs/connor-gold/scripts/gold_omnivore.py
"""
import os, sys, json, time, hashlib, random, re, html, urllib.request, urllib.parse, urllib.error, xml.etree.ElementTree as ET, traceback, threading, gc, math
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
from typing import List, Dict, Optional, Callable, Any

BASE = Path.home() / ".connor" if os.name == "posix" else (Path(os.environ.get("USERPROFILE",".")) / ".connor")
WEBLLM = BASE / "WebLLM"
TRAINING_FILE = WEBLLM / "training_data.jsonl"
OUT_DIR = BASE / "gold_omnivore"
OUT_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = OUT_DIR / "omnivore_lite.log"
UIDS_FILE = WEBLLM / "scraper_uids.json"

def log(m: str):
    t = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[OMNIVORE][{t}] {m}"
    print(line, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f: f.write(line + "\n")

seen_lock = threading.Lock()
seen: set = set()
def load_uids():
    global seen
    if UIDS_FILE.exists():
        try: seen = set(json.loads(UIDS_FILE.read_text("utf-8")).get("uids", []))
        except: seen = set()
def save_uids(force=False):
    with seen_lock:
        if force or len(seen) % 100 == 0:
            UIDS_FILE.write_text(json.dumps({"uids": list(seen), "count": len(seen), "updated": time.time()}), "utf-8")
def make_uid(prefix: str, id_str: str) -> str:
    return hashlib.sha256(f"{prefix}:{id_str}".encode()).hexdigest()[:24]
load_uids()

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
def fetch(url: str, timeout: int = 30, retries: int = 2) -> Optional[str]:
    for _ in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode(r.headers.get_content_charset() or "utf-8", errors="replace")
        except:
            time.sleep(1)
    return None
def fetch_json(url: str, timeout: int = 30) -> Optional[Any]:
    for _ in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", errors="replace"))
        except:
            time.sleep(1)
    return None
def safe_text(text: str, max_len: int = 2000) -> str:
    if not text: return ""
    text = html.unescape(text)
    text = re.sub(r'<[^>]+>', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()[:max_len]

def quick_quality(text: str) -> float:
    if len(text) < 100: return 0.0
    markers = ["because","therefore","since","first","second","however","according to","research","fundamentally","specifically"]
    score = min(1.0, len(text) / 3000) * 0.4
    score += min(1.0, sum(1 for m in markers if m in text.lower()) / 4) * 0.6
    return min(1.0, score)

training_lock = threading.Lock()
stats = {"gold_total": 0, "sources": Counter(), "errors": 0}
stats_lock = threading.Lock()

def make_gold(text: str, topic: str, source: str, domain: str = "general",
              subdomain: str = "", lang: str = "en", difficulty: str = "medium") -> Optional[List[Dict]]:
    if len(text) < 100: return None
    uid = make_uid(source, topic + text[:100])
    if uid in seen: return None
    with seen_lock: seen.add(uid)
    q = quick_quality(text)
    questions = {
        "general": [f"Explain {topic}.", f"What is {topic}?", f"Describe {topic}.", f"Tell me about {topic}.", f"Provide an overview of {topic}."],
        "science": [f"Explain the science of {topic}.", f"Describe mechanisms of {topic}.", f"Summarize research on {topic}.", f"How does {topic} work?", f"Explain {topic}."],
        "technology": [f"Explain how {topic} works.", f"Describe {topic}.", f"Compare {topic} with alternatives.", f"Implement {topic}.", f"Design {topic}."],
        "business": [f"Analyze {topic} business.", f"Describe market for {topic}.", f"Explain economics of {topic}.", f"Strategies for {topic}.", f"Case study {topic}."],
        "health": [f"Explain {topic} medically.", f"Describe treatment of {topic}.", f"Causes of {topic}?", f"Explain to patient.", f"Risk factors {topic}."],
        "culture": [f"Cultural significance of {topic}.", f"History of {topic}.", f"Social impact of {topic}.", f"Variations of {topic}.", f"Traditions of {topic}."],
        "arts": [f"Analyze {topic}.", f"Creative process of {topic}.", f"Historical context of {topic}.", f"Techniques in {topic}.", f"Influence of {topic}."],
        "philosophy": [f"Philosophical arguments on {topic}.", f"Ethical implications of {topic}.", f"How philosophers approach {topic}?", f"Questions {topic} raises.", f"Debates in {topic}."],
        "education": [f"Teach {topic}.", f"Learning outcomes of {topic}.", f"Explain {topic} step by step.", f"Principles of {topic}.", f"Applications of {topic}."],
        "law": [f"Legal analysis of {topic}.", f"Explain law regarding {topic}.", f"Implications of {topic}.", f"Case law {topic}.", f"Framework of {topic}."],
        "environment": [f"Environmental impact of {topic}.", f"Explain {topic} ecologically.", f"Climate aspects of {topic}.", f"Solutions for {topic}.", f"Current state {topic}."],
    }
    qs = questions.get(domain, questions["general"])
    pairs = []
    for i, q_text in enumerate(qs):
        pairs.append({
            "uid": f"{uid}_{i}", "instruction": q_text, "output": text,
            "domain": domain, "subdomain": subdomain, "source": source,
            "difficulty": difficulty, "style": f"{domain}_explanation", "lang": lang,
            "_quality": round(q, 4), "_type": "gold_omnivore", "_gold_certified": q >= 0.6,
            "_topic": topic, "_source_name": source,
            "_scraped_at": datetime.now(timezone.utc).isoformat(),
        })
    return pairs

def append_batch(pairs: List[Dict]) -> int:
    if not pairs: return 0
    with training_lock:
        with open(TRAINING_FILE, "a", encoding="utf-8") as f:
            for p in pairs: f.write(json.dumps(p, ensure_ascii=False) + "\n")
        with stats_lock:
            stats["gold_total"] += len(pairs)
            for p in pairs: stats["sources"][p.get("source","?")] += 1
    return len(pairs)

# COLLECTORS
def collect_wikipedia() -> int:
    cats = ["Science","Technology","Mathematics","Physics","Chemistry","Biology","Computer science","Engineering","Medicine","Astronomy","Neuroscience","Philosophy","Psychology","Economics","History","Literature","Art","Music","Law","Business"]
    all_p = []
    for cat in cats:
        r = fetch_json(f"https://en.wikipedia.org/w/api.php?action=query&list=categorymembers&cmtitle=Category:{urllib.parse.quote(cat)}&cmlimit=max&format=json&cmtype=page", 15)
        if not r: continue
        pages = [m["title"] for m in r.get("query",{}).get("categorymembers",[]) if m.get("ns")==0]
        for title in pages[:10]:
            r2 = fetch_json(f"https://en.wikipedia.org/w/api.php?action=query&titles={urllib.parse.quote(title)}&prop=extracts&exintro=true&explaintext=true&format=json", 10)
            if not r2: continue
            for pid, pd in r2.get("query",{}).get("pages",{}).items():
                txt = pd.get("extract","")
                if len(txt) > 200:
                    p = make_gold(txt, title, "wikipedia", "science", cat.lower().replace(" ","_"), difficulty="medium")
                    if p: all_p.extend(p)
                break
        time.sleep(0.3)
    return append_batch(all_p)

def collect_restcountries() -> int:
    all_p = []
    r = fetch_json("https://restcountries.com/v3.1/all?fields=name,capital,region,subregion,population,languages,currencies,area,continents,timezones", 30)
    if r:
        for c in r[:30]:
            name = c.get("name",{}).get("common","")
            txt = f"Country: {name}. Capital: {', '.join(c.get('capital',[]))}. Region: {c.get('region','')}. Population: {c.get('population',0):,}. Area: {c.get('area',0):,} km². Languages: {', '.join(c.get('languages',{}).values())}. Continent: {', '.join(c.get('continents',[]))}."
            p = make_gold(txt, name, "restcountries", "culture", "geography", difficulty="easy")
            if p: all_p.extend(p)
    return append_batch(all_p)

def collect_github() -> int:
    all_p = []
    for lang in ["python","javascript","typescript","rust","go","java","c++"]:
        r = fetch_json(f"https://api.github.com/search/repositories?q=language:{lang}&sort=stars&order=desc&per_page=3", 15,
                       headers={"Accept":"application/vnd.github.v3+json"})
        if r:
            for repo in r.get("items",[]):
                name = repo.get("full_name","")
                desc = repo.get("description","") or ""
                readme = fetch(f"https://raw.githubusercontent.com/{name}/master/README.md", 10) or ""
                txt = f"Project: {name}\nDescription: {desc}\n{readme[:1000]}"
                if len(txt) > 200:
                    p = make_gold(txt, name, "github", "technology", lang)
                    if p: all_p.extend(p)
        time.sleep(0.5)
    return append_batch(all_p)

def collect_rss() -> int:
    feeds = [
        "https://hnrss.org/frontpage","https://lobste.rs/rss","https://blog.rust-lang.org/feed.xml",
        "https://github.blog/feed/","https://news.ycombinator.com/rss","https://www.techcrunch.com/feed/",
        "https://www.wired.com/feed/rss","https://arstechnica.com/feed/","https://blog.codinghorror.com/rss/",
        "https://stackoverflow.blog/feed/","https://css-tricks.com/feed/","https://www.smashingmagazine.com/feed/",
        "https://hackaday.com/blog/feed/","https://www.quantamagazine.org/feed/","https://www.sciencedaily.com/rss/all.xml",
        "https://feeds.bbci.co.uk/news/rss.xml","https://www.economist.com/feeds/print-sections/79/science-and-technology.xml",
        "https://www.bbc.com/news/technology/rss.xml","https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml",
        "https://rss.nytimes.com/services/xml/rss/nyt/Science.xml",
    ]
    all_p = []
    for url in feeds[:15]:
        r = fetch(url, 15)
        if not r: continue
        entries = re.findall(r'<item>.*?</item>', r, re.DOTALL) or re.findall(r'<entry>.*?</entry>', r, re.DOTALL)
        for entry in entries[:2]:
            title = safe_text(re.search(r'<title>(.*?)</title>', entry))
            desc = safe_text(re.search(r'<description>(.*?)</description>', entry, re.DOTALL), 1500)
            if desc and len(desc) > 200:
                dom = "technology" if any(w in (title or "").lower() for w in ["tech","code","ai","ml","data","cloud","app","digital","software","programming"]) else "general"
                p = make_gold(desc, title or "RSS article", f"rss_{hashlib.md5(url.encode()).hexdigest()[:8]}", dom, "news")
                if p: all_p.extend(p)
        time.sleep(0.3)
    return append_batch(all_p)

def collect_reddit() -> int:
    subs = ["askscience","explainlikeimfive","science","technology","philosophy","history","books","art","music","psychology","space","physics","biology","programming","MachineLearning","economics"]
    all_p = []
    for sub in subs[:8]:
        r = fetch_json(f"https://www.reddit.com/r/{sub}/hot/.json?limit=3", 15, headers={"User-Agent": UA})
        if r:
            for post in r.get("data",{}).get("children",[])[:3]:
                p = post["data"]
                title = p.get("title","")
                txt = (p.get("selftext","") or "")[:2000]
                url = p.get("url","")
                if url and "reddit.com" not in url and not txt:
                    page = fetch(url, 10)
                    if page: txt = safe_text(re.search(r'<body[^>]*>(.*?)</body>', page, re.DOTALL), 1500)
                if txt and len(txt) > 200:
                    pairs = make_gold(txt, title, f"reddit_{sub}", "culture", sub)
                    if pairs: all_p.extend(pairs)
        time.sleep(1)
    return append_batch(all_p)

SOURCES = [
    ("Wiki",        collect_wikipedia,       600,  "science"),
    ("Countries",   collect_restcountries,   1200, "culture"),
    ("GitHub",      collect_github,          300,  "technology"),
    ("RSS",         collect_rss,             300,  "general"),
    ("Reddit",      collect_reddit,          360,  "culture"),
]

last_run: Dict[str, float] = {}
last_run_lock = threading.Lock()

def source_worker(name: str, func: Callable, interval: int, domain: str):
    while True:
        try:
            now = time.time()
            with last_run_lock:
                last = last_run.get(name, 0)
                if now - last < interval:
                    time.sleep(interval - (now - last))
                    continue
                last_run[name] = now
            log(f"[{name}] scraping...")
            count = func()
            if count: log(f"  {name}: +{count} gold")
        except Exception as e:
            log(f"  {name} error: {e}")
            time.sleep(60)

def stats_printer():
    while True:
        time.sleep(30)
        try:
            rate = stats["gold_total"] / ((time.time() - t_start) / 3600) if t_start > 0 else 0
            log(f"STATS: {stats['gold_total']:,} total | {len(stats['sources'])} sources | {rate:,.0f}/h")
        except: pass

t_start = 0.0

def run():
    global t_start
    log("GOLD OMNIVORE LITE — 5 collecteurs essentiels")
    log(f"Output: {TRAINING_FILE}")
    t_start = time.time()
    for name, func, interval, domain in SOURCES:
        t = threading.Thread(target=source_worker, args=(name, func, interval, domain), daemon=True)
        t.start()
    t_stats = threading.Thread(target=stats_printer, daemon=True)
    t_stats.start()
    log(f"{len(SOURCES)} threads running")
    try:
        while True: time.sleep(10)
    except KeyboardInterrupt:
        save_uids(True)
        log(f"Final: {stats['gold_total']:,} gold")

if __name__ == "__main__":
    run()
