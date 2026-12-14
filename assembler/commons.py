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


def search(query, limit=6, min_width=900, tries=3):
    """بيدوّر ويرجّع (نتايج، تشخيص). بيجرّب تاني لو محرك البحث مزحوم،
    وبيرجع لواجهة أخف (opensearch على الكاتيجوري) لو فضل يرفض."""
    import time

    diag = {"attempts": [], "rejected": []}

    def _collect(pages):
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
            import re
            artist = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", "")).strip()[:60]
            out.append({
                "url": ii.get("thumburl") or ii.get("url"),
                "title": p.get("title", ""),
                "artist": artist,
                "licence": lic,
                "credit": ("Wikimedia Commons" + (" — " + artist if artist else "") + " — " + lic),
            })
            if len(out) >= limit:
                break
        return out

    base = {
        "action": "query", "format": "json",
        "prop": "imageinfo", "iiprop": "url|size|extmetadata",
        "iiurlwidth": "1600",
    }

    # محاولات البحث العادي مع انتظار متزايد
    for i in range(tries):
        params = dict(base, generator="search",
                      gsrsearch=f"filetype:bitmap {query}",
                      gsrnamespace="6", gsrlimit=str(limit * 3))
        try:
            r = requests.get(API, params=params, headers=UA, timeout=45)
            body = r.json()
        except Exception as e:
            diag["attempts"].append({"mode": "search", "exc": str(e)[:120]})
            time.sleep(1.5 * (i + 1))
            continue

        err = (body.get("error") or {}).get("code")
        pages = (body.get("query") or {}).get("pages") or {}
        diag["attempts"].append({"mode": "search", "http": r.status_code,
                                 "err": err, "raw": len(pages)})
        if pages:
            got = _collect(pages)
            if got:
                return got, diag
        if err and "too-busy" in err:
            time.sleep(1.5 * (i + 1))
            continue
        break

    # بديل: البحث بالعنوان (prefixsearch) — مش بيستخدم محرك CirrusSearch
    try:
        params = dict(base, generator="prefixsearch",
                      gpssearch=query, gpsnamespace="6",
                      gpslimit=str(limit * 3))
        r = requests.get(API, params=params, headers=UA, timeout=45)
        body = r.json()
        pages = (body.get("query") or {}).get("pages") or {}
        diag["attempts"].append({"mode": "prefix", "http": r.status_code,
                                 "raw": len(pages)})
        got = _collect(pages)
        if got:
            return got, diag
    except Exception as e:
        diag["attempts"].append({"mode": "prefix", "exc": str(e)[:120]})

    return [], diag
