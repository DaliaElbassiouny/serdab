"""
mode = "clip": يقص جزء قصير من فيديو، يعدّله، ويرفعه.
  {url, start, end, upload_url?, keep_audio?, frame?, enter?, grade?, zoom?, source?, titles?}

frame   شكل العرض، من LOOKS في looks.py. "card" إطار بيفرّق المقطع عن مشاهد الـAI
enter   دخلة المقطع، من ENTERS في looks.py
grade   true يقرّب ألوان المقطع من جو الحلقة
zoom    true زووم هادي طول المقطع
source  اسم القناة صاحبة المقطع، بيتكتب صغير تحت
titles  كتابة متحركة، نفس عناصر titles.py، والوقت محسوب من أول المقطع
"""
import glob
from yt_dlp import YoutubeDL
from yt_dlp.utils import download_range_func
import looks

WORK = "/tmp/job"
MAX_SECONDS = 60


def download(inp):
    """ينزّل الجزء المطلوب بس، ويرجّع الملف وطوله وبيانات الفيديو."""
    start, end = float(inp["start"]), float(inp["end"])
    if start < 0 or end <= start:
        raise ValueError("clip needs 0 <= start < end")
    seconds = end - start
    if seconds > MAX_SECONDS:
        raise ValueError(f"clip is longer than {MAX_SECONDS} seconds")

    opts = {
        "format": "bv*[height<=1080]+ba/b[height<=1080]/b",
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
    src, seconds, info = download(inp)
    out = looks.render(src, f"{WORK}/clip.mp4", inp, seconds)
    out, n = looks.finish(out, inp, seconds)
    return out, {**info, "titles": n}
