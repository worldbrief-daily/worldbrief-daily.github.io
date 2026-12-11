import json, os, re, html, datetime, urllib.request, urllib.parse
import xml.etree.ElementTree as ET

KEY = os.environ["GEMINI_API_KEY"]
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
CONFLICT = os.environ.get("MODE") == "conflict"
FEEDS = ["https://feeds.bbci.co.uk/news/world/rss.xml",
         "https://www.aljazeera.com/xml/rss/all.xml",
         "https://news.un.org/feed/subscribe/en/news/all/rss.xml"]
UA = {"User-Agent": "WorldBriefBot/1.0 (personal news blog)"}

NEWS = ("Pick the 3 most important distinct stories (prefer ones several outlets cover). "
        "Skip stories already published. Write 120-200 words each.")
WAR = ("Pick up to 3 important stories about armed conflicts or military tension. Skip a story already "
       "published unless there is a new development. Write 200-300 words each, in four short paragraphs "
       "starting 'What happened:' (who attacked or acted against whom), 'Strategy:' (each country's stated "
       "aims and moves), 'Other countries:' (their reactions) and 'What next:' (only announced plans or "
       "forecasts the items attribute to someone, naming who). Attribute disputed claims to whoever made "
       "them. If the items do not say, write 'Not reported yet.' Never guess. No graphic detail.")

def get(url, data=None, headers={}):
    req = urllib.request.Request(url, data=data, headers={**UA, **headers})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()

def headlines():
    items = []
    for feed in FEEDS:
        try:
            for i in list(ET.fromstring(get(feed)).iter("item"))[:30]:
                items.append({"title": i.findtext("title", ""), "url": i.findtext("link", ""),
                              "summary": re.sub("<[^>]+>", "", i.findtext("description", ""))[:500]})
        except Exception as e:
            print("Feed failed:", feed, e)
    return items

def write_posts(items, old_titles):
    prompt = ("You edit a neutral international current affairs blog. " + (WAR if CONFLICT else NEWS) +
        f" Already published: {old_titles}. Use your own words and ONLY facts in the items. "
        'Return a JSON array of {"title","body" (paragraphs separated by newlines),"sources":[item urls],'
        '"image_query":"country or place name"}.\n' + json.dumps(items))
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}}
    res = json.loads(get(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
        json.dumps(body).encode(), {"Content-Type": "application/json", "x-goog-api-key": KEY}))
    return json.loads(res["candidates"][0]["content"]["parts"][0]["text"])

def picture(query):
    q = urllib.parse.urlencode({"action": "query", "format": "json", "generator": "search",
        "gsrsearch": query + " filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 1,
        "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 1200})
    try:
        page = next(iter(json.loads(get("https://commons.wikimedia.org/w/api.php?" + q))["query"]["pages"].values()))
        info = page["imageinfo"][0]
        meta = info["extmetadata"]
        author = html.unescape(re.sub("<[^>]+>", "", meta.get("Artist", {}).get("value", "Wikimedia Commons")))[:80]
        return {"image": info["thumburl"], "image_page": info["descriptionurl"],
                "credit": f'{author}, {meta.get("LicenseShortName", {}).get("value", "see file page")}'}
    except Exception as e:
        print("No picture:", query, e)
        return {}

old = json.load(open("posts.json", encoding="utf-8"))
items = headlines()
if not items:
    raise SystemExit("No news fetched")
known = {i["url"] for i in items}
today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5))).date().isoformat()
new = []
for p in write_posts(items, [x["title"] for x in old[:20]]):
    p["sources"] = [u for u in p["sources"] if u in known]
    if not p["sources"]:
        continue
    place = p.pop("image_query", "world")
    p.update(picture(place + (" map" if CONFLICT else "")))
    if CONFLICT:
        p["title"] = "Conflict watch: " + p["title"]
    p["date"] = today
    new.append(p)
json.dump((new + old)[:90], open("posts.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("Added", len(new), "posts")
