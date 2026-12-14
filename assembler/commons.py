"""
سرداب — بحث عن صور حرة في Wikimedia Commons
بيرجّع صور مرخّصة للاستخدام التجاري بس، ومعاها اسم المصوّر والرخصة للنسب.
"""
import requests

API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "SerdabBot/1.0 (youtube channel; contact via github.com/DaliaElbassiouny/serdab)"}

# رخص بتسمح بالاستخدام التجاري. أي حاجة تانية (NonCommercial / NoDerivatives / Fair use) بترفض.
OK_PREFIX = ("cc0", "cc by", "cc-by", "public domain", "pd-", "attribution")
BAD_PARTS = ("nc", "noncommercial", "nd", "noderiv", "fair use", "non-free")


def _allowed(lic: str) -> bool:
    l = (lic or "").strip().lower()
    if not l:
        return False
    if any(b in l.replace("-", " ").split() or b in l for b in BAD_PARTS):
        return False
    return l.startswith(OK_PREFIX)


def search(query, limit=6, min_width=900):
    """بيدوّر ويرجّع [{url, title, artist, licence, credit}] — المسموح بس."""
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f'filetype:bitmap {query}', "gsrnamespace": "6",
        "gsrlimit": str(limit * 3),
        "prop": "imageinfo",
        "iiprop": "url|size|extmetadata",
        "iiurlwidth": "1600",
    }
    r = requests.get(API, params=params, headers=UA, timeout=45)
    r.raise_for_status()
    body = r.json()
    pages = (body.get("query") or {}).get("pages") or {}

    diag = {"http": r.status_code, "raw": len(pages),
            "keys": list(body.keys()),
            "err": (body.get("error") or {}).get("code"),
            "rejected": []}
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
        artist = (meta.get("Artist") or {}).get("value", "")
        # شيل أي HTML من اسم المصوّر
        import re
        artist = re.sub(r"<[^>]+>", "", artist).strip()[:60]
        out.append({
            "url": ii.get("thumburl") or ii.get("url"),
            "title": p.get("title", ""),
            "artist": artist,
            "licence": lic,
            "credit": ("Wikimedia Commons" + (" — " + artist if artist else "") + " — " + lic),
        })
        if len(out) >= limit:
            break
    return out, diag
