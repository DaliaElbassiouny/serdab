"""
mode = "clip": يقص جزء قصير من فيديو، يعدّله، ويرفعه.
  {url, start, end, upload_url?, keep_audio?, frame?, enter?, grade?, zoom?, source?, titles?, hits?}

frame   شكل العرض، من LOOKS في looks.py. "card" إطار بيفرّق المقطع عن مشاهد الـAI
enter   دخلة المقطع، من ENTERS في looks.py
grade   true يقرّب ألوان المقطع من جو الحلقة
zoom    true زووم هادي طول المقطع
hits    زووم وهزة وومضة على لحظات معينة، من looks.py
source  اسم القناة صاحبة المقطع، بيتكتب صغير تحت
titles  كتابة متحركة، نفس عناصر titles.py، والوقت محسوب من أول المقطع
"""
import glob
import hashlib
import json
import os
import re
import subprocess
import time
import requests
from yt_dlp import YoutubeDL
from yt_dlp.utils import download_range_func
import looks

WORK = "/tmp/job"
MAX_SECONDS = 60
MAX_SPEECH_SECONDS = 600
COMMONS = "https://upload.wikimedia.org/"
COMMONS_CACHE = "/tmp/commons"
COMMONS_MAX_BYTES = 450_000_000
COMMONS_UA = "SeeraClips/1.0 ({}) python-requests/" + requests.__version__


def commons_file(url, contact=None):
    """ملف Commons كامل بطلب واحد. بيفضل محفوظ عشان الخطوات اللي بعدها ماتنزّلوش تاني.

    contact: وسيلة تواصل بتطلبها سياسة Wikimedia في الـ User-Agent. COMMONS_CONTACT في إعدادات
    RunPod ليه الأولوية لو موجود."""
    os.makedirs(COMMONS_CACHE, exist_ok=True)
    url = url.split("?")[0]
    path = f"{COMMONS_CACHE}/{hashlib.sha1(url.encode()).hexdigest()}"
    if os.path.exists(path):
        os.utime(path)
        return path
    for old in sorted(glob.glob(f"{COMMONS_CACHE}/*"), key=os.path.getmtime)[:-3]:
        os.remove(old)
    agent = COMMONS_UA.format(re.sub(r"[^\w@.:/+-]", "", os.environ.get("COMMONS_CONTACT") or contact or "") or "video assembler")
    for attempt in range(4):
        with requests.get(url, headers={"User-Agent": agent}, stream=True, timeout=60) as r:
            if r.status_code in (429, 503) and attempt < 3:
                wait = r.headers.get("Retry-After", "")
                time.sleep(min(int(wait) if wait.isdigit() else 10 * (attempt + 1), 60))
                continue
            if r.status_code != 200:
                raise RuntimeError(f"Commons HTTP {r.status_code}: " +
                                   " ".join(re.sub(r"<style.*?</style>|<[^>]+>", " ", r.text, flags=re.S).split())[:500])
            if int(r.headers.get("Content-Length") or 0) > COMMONS_MAX_BYTES:
                raise RuntimeError("Commons: الملف أكبر من المسموح")
            with open(path + ".part", "wb") as f:
                for block in r.iter_content(1 << 20):
                    f.write(block)
        os.replace(path + ".part", path)
        return path


def commons(url, start, seconds, height, audio_only, contact=None):
    """جزء من ملف على Wikimedia Commons."""
    out = f"{WORK}/src.mkv"
    video = ["-vn"] if audio_only else ["-map", "0:v:0", "-map", "0:a:0?", "-vf",
                                        f"scale=-2:'min({height},trunc(ih/2)*2)'",
                                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                                        "-pix_fmt", "yuv420p", "-threads", "2"]
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}",
                        "-i", commons_file(url, contact), "-t", f"{seconds:.3f}", *video,
                        "-c:a", "aac", "-b:a", "160k", out], capture_output=True, text=True)
    if r.returncode or os.path.getsize(out) < 2000:
        raise RuntimeError("Commons: المقطع طلع فاضي. " + r.stderr.strip()[-400:])
    return out


def download(inp, height=1080, audio_only=False):
    """ينزّل الجزء المطلوب بس، ويرجّع الملف وطوله وبيانات الفيديو."""
    start, end = float(inp["start"]), float(inp["end"])
    if start < 0 or end <= start:
        raise ValueError("clip needs 0 <= start < end")
    seconds = end - start
    limit = MAX_SPEECH_SECONDS if audio_only else MAX_SECONDS
    if seconds > limit:
        raise ValueError(f"clip is longer than {limit} seconds")
    if inp["url"].startswith(COMMONS):
        return commons(inp["url"], start, seconds, height, audio_only, inp.get("contact")), seconds, {
            "source": inp["url"], "start": start, "end": end}

    opts = {
        "format": f"bv*[height<={height}]+ba/b[height<={height}]/b",
        "outtmpl": f"{WORK}/src.%(ext)s",
        "merge_output_format": "mkv",
        "noplaylist": True,
        "quiet": True,
        "download_ranges": download_range_func(None, [(start, end)]),
        "force_keyframes_at_cuts": True,
    }
    with YoutubeDL(opts) as y:
        info = y.extract_info(inp["url"], download=True)

    files = glob.glob(f"{WORK}/src.*")
    if not files:
        raise RuntimeError("الفيديو مانزلش")
    return files[0], seconds, {"title": info.get("title"), "channel": info.get("channel"),
                               "source": info.get("webpage_url"), "start": start, "end": end}


def cut(inp):
    looks.pick(inp)     # يقف هنا لو الشكل غلط، قبل التحميل
    looks.clean_hits(inp.get("hits"), MAX_SECONDS)
    src, seconds, info = download(inp)
    out = looks.render(src, f"{WORK}/clip.mp4", inp, seconds)
    out, n = looks.finish(out, inp, seconds)
    return out, {**info, "titles": n}


def original_track(info):
    """لينك json3 لكلام الفيديو بلغته الأصلية: ترجمة صاحب القناة الأول، وبعدها التفريغ الأوتوماتيك."""
    auto, manual = info.get("automatic_captions") or {}, info.get("subtitles") or {}
    orig = next((k for k in auto if k.endswith("-orig")), None)
    lang = (info.get("language") or (orig or "").replace("-orig", "") or "").split("-")[0]
    names = [(auto, orig)] if orig else []
    if lang:
        names = [(manual, k) for k in manual if k.split("-")[0] == lang] + names + [(auto, lang)]
    elif len(manual) == 1:
        names.append((manual, next(iter(manual))))
    for tracks, name in names:
        for f in tracks.get(name) or []:
            if f.get("ext") == "json3":
                return f["url"], lang or name
    return None, lang


def parse_words(data):
    """[[بداية, نهاية, كلمة], ...] بالثواني من ملف json3."""
    words = []
    for e in data.get("events") or []:
        t0, stop = e.get("tStartMs", 0), e.get("tStartMs", 0) + e.get("dDurationMs", 0)
        segs = [x for x in e.get("segs") or [] if x.get("utf8", "").strip()]
        if not segs:
            continue
        if len(segs) == 1:      # ترجمة مكتوبة: السطر كله بوقت واحد، فبيتوزع على كلماته
            parts = segs[0]["utf8"].split()
            step = (stop - t0) / len(parts)
            words += [[t0 + step * i, t0 + step * (i + 1), p] for i, p in enumerate(parts)]
        else:
            words += [[t0 + x.get("tOffsetMs", 0), stop, x["utf8"].strip()] for x in segs]
    words.sort(key=lambda w: w[0])
    for a, b in zip(words, words[1:]):
        a[1] = min(a[1], b[0], a[0] + 1500)
    if words:
        words[-1][1] = min(words[-1][1], words[-1][0] + 1500)
    return [[round(a / 1000, 2), round(b / 1000, 2), w] for a, b, w in words]


def words(inp):
    """mode = "words": كلام الفيديو كله بتوقيته، من غير تحميل الفيديو. {url}"""
    with YoutubeDL({"quiet": True, "noplaylist": True, "skip_download": True}) as y:
        info = y.extract_info(inp["url"], download=False)
        url, lang = original_track(info)
        got = parse_words(json.loads(y.urlopen(url).read())) if url else []
    return {"title": info.get("title"), "channel": info.get("channel"), "language": lang,
            "duration": info.get("duration"), "words": got[:int(inp.get("max_words", 2500))]}


def peek(inp):
    """mode = "peek": صورة واحدة فيها ٤ لقطات من المقطع، عشان يتراجع قبل القص. {url, start, end}"""
    src, seconds, info = download(inp, height=480)
    out = f"{WORK}/peek.jpg"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vf",
                    f"fps={4 / seconds:.5f},scale=640:360:force_original_aspect_ratio=decrease,"
                    "pad=640:360:(ow-iw)/2:(oh-ih)/2,tile=2x2",
                    "-frames:v", "1", "-q:v", "4", out], check=True)
    return out, info


FONT = "/app/Cairo.ttf"


def scan(inp, probe):
    """mode = "scan": صورة واحدة للفيديو كله، وعلى كل لقطة الثانية بتاعتها، ومعاها أماكن القطعات. {url}"""
    src = commons_file(inp["url"], inp.get("contact"))
    seconds = probe(src)
    n = min(100, max(12, int(seconds / 1.5)))
    step, out = seconds / n, f"{WORK}/scan.jpg"
    font = f"fontfile={FONT}:" if os.path.exists(FONT) else ""
    text = (f"drawtext={font}text='%{{eif\\:t+{step / 2:.3f}\\:d}}':x=4:y=4:fontsize=22:"
            "fontcolor=yellow:box=1:boxcolor=black@0.8:boxborderw=3")
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-nostats", "-threads", "2", "-i", src, "-an", "-filter_complex",
                        f"[0:v]scale=240:136:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=240:136:(ow-iw)/2:(oh-ih)/2,setsar=1,split[a][b];"
                        f"[a]trim=start={step / 2:.3f},setpts=PTS-STARTPTS,fps={1 / step:.6f}:round=up,{text},"
                        f"tile=10x{-(-n // 10)}[v];[b]select='gt(scene,0.35)',showinfo[c]",
                        "-map", "[v]", "-frames:v", "1", "-q:v", "4", out, "-map", "[c]", "-f", "null", "-"],
                       capture_output=True, text=True)
    if r.returncode or not os.path.exists(out):
        raise RuntimeError("scan: " + r.stderr.strip()[-600:])
    cuts = [round(float(t), 2) for t in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    return out, {"duration": round(seconds, 2), "step": round(step, 2), "cuts": cuts[:400]}
