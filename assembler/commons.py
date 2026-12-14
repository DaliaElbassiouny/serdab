"""
سرداب — صور حرة من Wikimedia Commons

الترتيب مقصود:
  1) التصنيف (categorymembers) — مش بيستخدم محرك البحث، فمستحيل يطلّع too-busy
  2) prefixsearch — بحث بالعنوان، برضه من غير محرك البحث
  3) البحث العادي (CirrusSearch) — آخر حل، وبيقع وقت الزحمة
كل صورة بترجع بالرخصة واسم المصوّر للنسب.
"""
import re, time
import requests

API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "SerdabBot/1.0 (+https://github.com/DaliaElbassiouny/serdab)"}

OK_PREFIX = ("cc0", "cc by", "cc-by", "public domain", "pd-", "attribution")
BAD_WORDS = ("nc", "nd", "noncommercial", "noderivatives", "noderivs")
BAD_PHRASES = ("fair use", "non-free", "nonfree", "all rights reserved")


def _allowed(lic: str) -> bool:
    l = (lic or "").strip().lower()
    if not l:
        return False
    if any(p in l for p in BAD_PHRASES):
        return False
    words = re.split(r"[\s\-]+", l)
    if any(w in BAD_WORDS for w in words):
        return False
    return l.startswith(OK_PREFIX)


def _call(params, diag, label):
    p = dict(params, action="query", format="json",
             prop="imageinfo", iiprop="url|size|extmetadata", iiurlwidth="1600")
    try:
        r = requests.get(API, params=p, headers=UA, timeout=45)
        body = r.json()
    except Exception as e:
        diag["attempts"].append({"mode": label, "exc": str(e)[:120]})
        return {}
    err = (body.get("error") or {}).get("code")
    pages = (body.get("query") or {}).get("pages") or {}
    diag["attempts"].append({"mode": label, "http": r.status_code,
                             "err": err, "raw": len(pages)})
    return pages


def _collect(pages, limit, min_width, diag):
    out = []
    for p in pages.values():
        ii = (p.get("imageinfo") or [{}])[0]
        if not ii:
            continue
        if (ii.get("width") or 0) < min_width:
            diag["rejected"].append(("small", p.get("title", "")[:40], ii.get("width")))
            continue
        meta = ii.get("extmetadata") or {}
        lic = (meta.get("LicenseShortName") or {}).get("value", "")
        if not _allowed(lic):
            diag["rejected"].append(("licence", p.get("title", "")[:40], lic))
            continue
        artist = re.sub(r"<[^>]+>", " ", (meta.get("Artist") or {}).get("value", ""))
        artist = re.sub(r"\s+", " ", artist).strip()[:60]
        out.append({
            "url": ii.get("thumburl") or ii.get("url"),
            "title": p.get("title", ""),
            "artist": artist,
            "licence": lic,
            "credit": "Wikimedia Commons" + (f" — {artist}" if artist else "") + f" — {lic}",
        })
        if len(out) >= limit:
            break
    return out


def search(query, limit=6, min_width=900, categories=None):
    """بيرجّع (نتايج، تشخيص). categories: أسماء تصنيفات إضافية نجرّبها."""
    diag = {"attempts": [], "rejected": []}
    q = (query or "").strip()

    # 1) التصنيفات — الأضمن
    # بنجرّب الاسم كامل وبعدين نقصّره كلمة كلمة:
    # "Damanhur Egypt street" -> "Damanhur Egypt" -> "Damanhur"
    cats = list(categories or [])
    clean = re.sub(r"[,\u060c]", " ", q)
    clean = re.sub(r"\b(in|at|of|the)\b", " ", clean, flags=re.I)
    words = [w for w in clean.split() if w]
    for k in range(len(words), 0, -1):
        cand = " ".join(words[:k])
        if cand not in cats:
            cats.append(cand)
    seen = set()
    for c in cats:
        c = c.strip()
        if not c or c.lower() in seen:
            continue
        seen.add(c.lower())
        title = c if c.lower().startswith("category:") else f"Category:{c}"
        pages = _call({"generator": "categorymembers", "gcmtitle": title,
                       "gcmtype": "file", "gcmlimit": str(limit * 4)},
                      diag, f"category:{c[:24]}")
        got = _collect(pages, limit, min_width, diag)
        if got:
            return got, diag

    # 2) prefixsearch — برضه من غير محرك البحث
    pages = _call({"generator": "prefixsearch", "gpssearch": q,
                   "gpsnamespace": "6", "gpslimit": str(limit * 4)},
                  diag, "prefix")
    got = _collect(pages, limit, min_width, diag)
    if got:
        return got, diag

    # 3) البحث العادي — آخر حل، مع إعادة محاولة
    for i in range(2):
        pages = _call({"generator": "search", "gsrsearch": f"filetype:bitmap {q}",
                       "gsrnamespace": "6", "gsrlimit": str(limit * 4)},
                      diag, "search")
        got = _collect(pages, limit, min_width, diag)
        if got:
            return got, diag
        time.sleep(1.5 * (i + 1))

    return [], diag
