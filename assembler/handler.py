"""
سرداب — عامل المونتاج على RunPod Serverless (CPU)

mode = "assemble":
  {video_url, voice_urls:[...], music_url, upload_url?, lead?, tail?, music_gain?}
  يركّب التعليق الصوتي على الفيديو الصامت ويحط الموسيقى في فترات السكوت بس.

mode = "poster":
  {face_url, title, subtitle, year, upload_url?}
"""
import os, json, subprocess, tempfile, base64, shutil
import requests, runpod
import arabic, commons, clip, looks, titles, timeline, episode as ep

WORK = "/tmp/job"


def sh(cmd, **kw):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"cmd failed: {cmd}\n{r.stderr[-2000:]}")
    return r.stdout.strip()


def probe(path):
    return float(sh(f'ffprobe -v error -show_entries format=duration '
                    f'-of default=nw=1:nk=1 "{path}"'))


UA = {"User-Agent": "SerdabBot/1.0 (+https://github.com/DaliaElbassiouny/serdab)"}


def fetch(url, path):
    with requests.get(url, stream=True, timeout=600, headers=UA) as r:
        r.raise_for_status()
        with open(path, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    if os.path.getsize(path) == 0:
        raise RuntimeError(f"empty download: {url}")

    # جوجل درايف بيرجّع صفحة HTML (تسجيل دخول / تحذير فيروسات) لما الملف
    # مش متاح بالرابط. من غير الفحص ده بنحفظ HTML باسم .mp3 وبعدين
    # بيقع في مكان تاني برسالة ملهاش علاقة.
    with open(path, "rb") as f:
        head = f.read(512).lstrip()[:200].lower()
    if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
        raise RuntimeError(
            "الملف اللي اتنزّل صفحة HTML مش ملف وسائط — غالبًا فولدر درايف "
            "مش متاح بالرابط، فجوجل رجّع صفحة تسجيل دخول بدل الملف. "
            f"({os.path.basename(path)})")
    return path


def deliver(path, upload_url):
    """يرفع الناتج على رابط جاهز بعته n8n، أو يرجّعه base64 لو صغير."""
    size = os.path.getsize(path)
    if upload_url:
        with open(path, "rb") as f:
            r = requests.put(upload_url, data=f,
                             headers={"Content-Type": "application/octet-stream"},
                             timeout=1800)
        r.raise_for_status()
        return {"uploaded": True, "bytes": size,
                "response": r.text[:500]}
    if size > 9_000_000:
        raise RuntimeError(f"no upload_url and file too big to return ({size} bytes)")
    with open(path, "rb") as f:
        return {"uploaded": False, "bytes": size,
                "base64": base64.b64encode(f.read()).decode()}


# ---------------------------------------------------------------- assemble
def assemble(inp):
    lead = float(inp.get("lead", 2.0))
    tail = float(inp.get("tail", 0.0))
    gain = float(inp.get("music_gain", 1.0))
    voice_urls = inp["voice_urls"]
    if not voice_urls:
        raise ValueError("voice_urls is empty")

    video = fetch(inp["video_url"], f"{WORK}/silent.webm")
    voices = [fetch(u, f"{WORK}/v{i}.mp3") for i, u in enumerate(voice_urls)]
    music = fetch(inp["music_url"], f"{WORK}/score.mp3") if inp.get("music_url") else None

    vdur = probe(video)
    durs = [probe(v) for v in voices]
    n = len(durs)
    speech = sum(durs)

    # المسافة بين كل مقطع والتاني عشان الكلام يتوزّع على الفيديو كله
    gap = (vdur - lead - tail - speech) / (n - 1) if n > 1 else 0.0
    if gap < 0:
        gap = 0.0  # الكلام أطول من الفيديو — نرصّه ورا بعض

    # مواضع المقاطع + نوافذ السكوت
    offsets, windows, t = [], [], lead
    if lead > 0.5:
        windows.append((0.0, lead))
    for i, d in enumerate(durs):
        offsets.append(t)
        t += d
        if i < n - 1 and gap > 0.5:
            windows.append((t, gap))
            t += gap
    if tail > 0.5:
        windows.append((t, tail))

    # قصّ الموسيقى على نوافذ السكوت بس
    segs = []
    if music:
        for k, (s, L) in enumerate(windows):
            out = f"{WORK}/seg{k}.mp3"
            fo = max(L - 0.7, 0.1)
            sh(f'ffmpeg -y -v error -ss {s:.3f} -t {L:.3f} -i "{music}" '
               f'-af "afade=t=in:st=0:d=0.5,afade=t=out:st={fo:.3f}:d=0.7" '
               f'-c:a libmp3lame -q:a 4 "{out}"')
            segs.append((out, s))

    # بناء الفلتر
    ins = f'-i "{video}" ' + " ".join(f'-i "{v}"' for v in voices)
    if segs:
        ins += " " + " ".join(f'-i "{p}"' for p, _ in segs)

    parts, labels = [], []
    for i, off in enumerate(offsets):
        ms = int(off * 1000)
        parts.append(f"[{i+1}:a]adelay={ms}|{ms}[v{i}]")
        labels.append(f"[v{i}]")
    for j, (_, s) in enumerate(segs):
        idx = n + 1 + j
        ms = int(s * 1000)
        parts.append(f"[{idx}:a]adelay={ms}|{ms},volume={gain}[m{j}]")
        labels.append(f"[m{j}]")

    count = len(labels)
    fc = ";".join(parts) + ";" + "".join(labels) + \
         f"amix=inputs={count}:duration=longest,volume={count}," \
         f"alimiter=limit=0.95[out]"

    # الكتابة العربية: كل عنصر {t, dur, main, accent}
    caps = inp.get("captions") or []
    vmap, vfilters, extra_in = "0:v", [], ""
    if caps:
        prev = "[0:v]"
        for k, c in enumerate(caps):
            png = f"{WORK}/cap{k}.png"
            arabic.caption_png(png, c.get("main", ""), c.get("accent"),
                               size=int(c.get("size", 74)))
            extra_in += f' -i "{png}"'
            idx = n + 1 + len(segs) + k
            t0 = float(c.get("t", 0)); t1 = t0 + float(c.get("dur", 3.5))
            lbl = f"[cv{k}]"
            vfilters.append(f"{prev}[{idx}:v]overlay=0:0:"
                            f"enable='between(t,{t0:.2f},{t1:.2f})'{lbl}")
            prev = lbl
        vmap = prev.strip("[]")

    out = f"{WORK}/episode.webm"
    vpart = (";" + ";".join(vfilters)) if vfilters else ""
    vcodec = "-c:v libvpx-vp9 -crf 30 -b:v 0 -row-mt 1" if caps else "-c:v copy"
    sh(f'ffmpeg -y -v error {ins}{extra_in} -filter_complex "{fc}{vpart}" '
       f'-map "{vmap if caps else "0:v"}" -map "[out]" {vcodec} '
       f'-c:a libopus -b:a 112k -shortest "{out}"')

    res = deliver(out, inp.get("upload_url"))
    res.update({"captions": len(caps), "video_duration": round(vdur, 2), "speech": round(speech, 2),
                "gap": round(gap, 3), "beats": n, "music_windows": len(segs)})
    return res



# ----------------------------------------------------------------- archive
def archive(inp):
    """يدوّر على صورة حرة في Commons ويحطها في إطار مع كتابة عربي."""
    q = inp.get("query") or inp.get("q")
    if not q:
        raise ValueError("archive needs a query")
    hits, diag = commons.search(q, limit=int(inp.get("limit", 5)),
                                categories=inp.get("categories"))
    if not hits:
        return {"found": False, "query": q, "diag": diag}
    pick = hits[0]
    raw = fetch(pick["url"], f"{WORK}/arch_src")
    out = f"{WORK}/archive.jpg"
    arabic.archive_card(raw, out,
                        main=inp.get("main"),
                        accent=inp.get("accent"),
                        credit=pick["credit"])
    res = deliver(out, inp.get("upload_url"))
    res.update({"found": True, "query": q, "source": pick["title"],
                "licence": pick["licence"], "artist": pick["artist"],
                "credit": pick["credit"],
                "alternatives": [h["title"] for h in hits[1:]]})
    return res


# ----------------------------------------------------------------- episode
def episode(inp):
    """الحلقة كاملة: صور ثابتة بحركة + صوت + كتابة عربي."""
    out, info = ep.build(inp, fetch)
    res = deliver(out, inp.get("upload_url"))
    res.update(info)
    return res


def caption_only(inp):
    """كتابة عربي على خلفية شفافة — PNG جاهز للتركيب."""
    out = f"{WORK}/caption.png"
    arabic.caption_png(out, inp.get("main", ""), inp.get("accent"),
                       size=int(inp.get("size", 74)))
    return deliver(out, inp.get("upload_url"))


# ------------------------------------------------------------------ poster
def poster(inp):
    face = fetch(inp["face_url"], f"{WORK}/face.png")
    out = f"{WORK}/poster.jpg"
    sh(f'python /app/poster.py "{face}" "{inp.get("title","")}" '
       f'"{inp.get("subtitle","")}" "{inp.get("year","")}" "{out}"')
    return deliver(out, inp.get("upload_url"))


def handler(event):
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK, exist_ok=True)
    inp = event.get("input", {})
    mode = inp.get("mode", "assemble")
    try:
        if mode == "assemble":
            return assemble(inp)
        if mode == "poster":
            return poster(inp)
        if mode == "probe":
            out, info = ep.probe(inp, fetch)
            res = deliver(out, inp.get("upload_url"))
            res.update(info)
            return res
        if mode == "episode":
            return episode(inp)
        if mode == "clip":
            out, info = clip.cut(inp)
            res = deliver(out, inp.get("upload_url"))
            res.update(info)
            return res
        if mode == "words":
            return clip.words(inp)
        if mode == "peek":
            out, info = clip.peek(inp)
            res = deliver(out, inp.get("upload_url"))
            res.update(info)
            return res
        if mode == "scan":
            out, info = clip.scan(inp, probe)
            res = deliver(out, inp.get("upload_url"))
            res.update(info)
            return res
        if mode == "audio":
            out, info = looks.audio(inp, fetch, probe)
            res = deliver(out, inp.get("upload_url"))
            res.update(info)
            return res
        if mode == "style":
            out, info = looks.style(inp, fetch, probe)
            res = deliver(out, inp.get("upload_url"))
            res.update(info)
            return res
        if mode == "text":
            out, info = titles.text(inp, fetch, probe)
            res = deliver(out, inp.get("upload_url"))
            res.update(info)
            return res
        if mode == "timeline":
            out, info = timeline.build(inp, fetch, probe)
            res = deliver(out, inp.get("upload_url"))
            res.update(info)
            return res
        if mode == "thumb":
            out, info = titles.thumb(inp, fetch)
            res = deliver(out, inp.get("upload_url"))
            res.update(info)
            return res
        if mode == "archive":
            return archive(inp)
        if mode == "caption":
            return caption_only(inp)
        return {"error": f"unknown mode: {mode}"}
    except Exception as e:
        return {"error": (str(e) or repr(e))[:3000]}
    finally:
        shutil.rmtree(WORK, ignore_errors=True)


runpod.serverless.start({"handler": handler})
