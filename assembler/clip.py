"""
mode = "clip": يقص جزء قصير من فيديو، يعدّله، ويرفعه.
  {url, start, end, upload_url?, keep_audio?, frame?, grade?, zoom?, source?, titles?}

frame   "card" المقطع في إطار على خلفية مطموسة، عشان يتفرق عن مشاهد الـAI
        "full" المقطع مالي الشاشة
grade   true يقرّب ألوان المقطع من جو الحلقة
zoom    true زووم هادي طول المقطع
source  اسم القناة صاحبة المقطع، بيتكتب صغير تحت
titles  كتابة متحركة، نفس عناصر titles.py، والوقت محسوب من أول المقطع
"""
import glob, subprocess
from yt_dlp import YoutubeDL
from yt_dlp.utils import download_range_func
import titles

WORK = "/tmp/job"
W, H, FPS = 1280, 720, 25
MAX_SECONDS = 15


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])


def filters(inp, seconds):
    n = max(1, round(seconds * FPS))
    grade = "eq=contrast=1.07:saturation=0.88:brightness=-0.015,colorbalance=rs=0.03:bs=-0.03:bh=-0.04," if inp.get("grade") else ""
    if inp.get("frame") == "card":
        w, h = 1000, 562
        fc = (f"[0:v]fps={FPS},split[a][b];"
              f"[a]scale=320:180:force_original_aspect_ratio=increase,crop=320:180,gblur=sigma=9,"
              f"eq=brightness=-0.22:saturation=0.6,scale={W}:{H}[bg];"
              f"[b]{grade}scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1,"
              f"pad=iw+8:ih+8:4:4:color=0xf4efe4[fg];"
              f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1")
    else:
        fc = (f"[0:v]fps={FPS},{grade}scale={W}:{H}:force_original_aspect_ratio=increase,"
              f"crop={W}:{H},setsar=1")
    if inp.get("zoom"):
        # التكبير الأول بيمنع الرعشة في الزووم البطيء
        fc += (f",scale={W * 2}:{H * 2},zoompan=z='1+0.05*on/{n}':x='(iw-iw/zoom)/2':"
               f"y='(ih-ih/zoom)/2':d=1:s={W}x{H}:fps={FPS}")
    if inp.get("grade"):
        fc += ",vignette=PI/5.5"
    return fc + ",format=yuv420p[v]"


def cut(inp):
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

    out = f"{WORK}/clip.mp4"
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", files[0],
           "-filter_complex", filters(inp, seconds), "-map", "[v]"]
    if inp.get("keep_audio"):
        cmd += ["-map", "0:a?", "-c:a", "aac", "-b:a", "160k",
                "-af", f"afade=t=in:d=0.15,afade=t=out:st={max(0, seconds - 0.25):.3f}:d=0.25"]
    _run(cmd + ["-t", f"{seconds:.3f}", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "18", "-movflags", "+faststart", out])

    items = list(inp.get("titles") or [])
    if inp.get("source"):
        items.append({"type": "source", "t": 0, "dur": seconds,
                      "main": f"المصدر: {inp['source']}"})
    out, n = titles.burn(out, items, f"{WORK}/clip_titled.mp4", seconds)
    return out, {"title": info.get("title"), "channel": info.get("channel"),
                 "source": info.get("webpage_url"), "start": start, "end": end, "titles": n}
