"""
المونتاج النهائي للحلقة على توقيت الصوت.

mode = "timeline":
  narration_url  التعليق الصوتي كامل
  scenes   [{start, shot_seconds, urls: [لقطة, ...]}]  أو  [{start, image_url, crop?: {x, y, w}}]، ومعاها trim لو عايزين أول المقطع بس من غير تسريع
  inserts  [{t, url}]  مقاطع حقيقية بصوتها. t على توقيت التعليق، والتعليق بيقف لحد ما المقطع يخلص
  titles   كتابة متحركة (titles.py)، و t برضه على توقيت التعليق
  tail     ثواني بعد آخر كلمة (0.6 لو مش مكتوبة)، عشان كارت الحلقة الجاية يفضل ظاهر
  look     فلتر ألوان واحد على كل اللقطات (LOOKS)، عشان الصور الجاهزة والرسم يبانوا من نفس الفيلم. من غيره الألوان زي ما هي
  music_url, music_gain   موسيقى بتوطى لوحدها تحت الكلام
  upload_url

البداية بتتحسب بالفريم من أول الحلقة، فالصورة مابتسبقش الصوت ولا بتتأخر عنه مهما الحلقة طولت.
"""
import base64, os, re, subprocess
from concurrent.futures import ThreadPoolExecutor
import titles

WORK = "/tmp/job"
W, H, FPS, RATE = 1920, 1080, 25, 48000     # يوتيوب بيكتب HD من 1080 بس
# os.cpu_count() جوه الكونتينر بيرجّع أنوية السيرفر كله، و ffmpeg بيفتح threads على قدها والرام بتخلص
CPUS = 2
X264 = ["-c:v", "libx264", "-threads", str(CPUS), "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
AFMT = f"aresample={RATE},aformat=sample_fmts=fltp:channel_layouts=stereo"
LOOKS = {
    "cinema": "curves=m='0/0.02 0.25/0.235 0.5/0.505 0.75/0.785 1/0.98',colorbalance=rs=-0.03:bs=0.04:rm=0.02:bm=-0.02:rh=0.04:bh=-0.05,"
              "eq=saturation=0.93,vignette=PI/8,noise=alls=3:allf=t",
}
TAGS = "format=yuv420p,setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"


def ff(*args):
    cmd = ["ffmpeg", "-y", "-v", "error", "-filter_threads", str(CPUS), "-filter_complex_threads", str(CPUS)]
    for a in map(str, args):
        cmd += ["-threads", str(CPUS), a] if a == "-i" else [a]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:].strip() or f"ffmpeg وقف فجأة (كود {r.returncode})، غالبًا الرام خلصت")


def drop(*paths):
    for p in paths:
        if os.path.exists(p):
            os.remove(p)


def fit(path, zoom=1, sharpen=False):
    """مقاس واحد وتعريف ألوان واحد لكل المصادر. لو الألوان اتغيّرت في نص ملف واحد، ffmpeg بيعيد الفلتر من الأول والمشاهد بتضيع."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_space,height",
                        "-of", "default=nw=1", path], capture_output=True, text=True).stdout
    got = dict(x.split("=", 1) for x in r.split() if "=" in x)
    space = got.get("color_space", "unknown")
    known = {"bt709": "bt709", "bt470bg": "bt601", "smpte170m": "bt601"}
    src = known.get(space) or ("auto" if space == "gbr" else "bt709" if int(got.get("height") or 0) >= 720 else "bt601")
    # اللقطات المرسومة بتتحرك على 480، والتكبير بـ lanczos مع حدة خفيفة بيرجّع خطوط الرسمة
    fine = ",unsharp=5:5:0.6:5:5:0" if sharpen and int(got.get("height") or H) < H else ""
    return (f"scale={W*zoom}:{H*zoom}:flags=lanczos:force_original_aspect_ratio=increase:in_color_matrix={src}:out_color_matrix=bt709:out_range=tv,"
            f"crop={W*zoom}:{H*zoom}{fine},setsar=1,{TAGS}")


def whole(path, n):
    """يقف هنا لو في فريمات ناقصة، بدل ما تطلع حلقة مشاهدها غلط."""
    got = frames(path)
    if got != n:
        raise RuntimeError(f"{os.path.basename(path)} فيه {got} فريم والمفروض {n}")


def frames(path):
    """عدد الفريمات. ملفات webm من ComfyUI مافيهاش مدة في الهيدر، فبنعد."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", path], capture_output=True, text=True)
    n = re.sub(r"\D", "", r.stdout)
    if not n or int(n) < 1:
        raise RuntimeError(f"اللقطة فاضية أو بايظة: {os.path.basename(path)}")
    return int(n)


def cut_points(scenes, total):
    """كل لقطة بأول فريم وآخر فريم ليها على توقيت الحلقة، من غير فراغات."""
    scenes = sorted(scenes, key=lambda s: float(s["start"]))
    end_all, out = round(total * FPS), []
    for i, s in enumerate(scenes):
        a = 0 if i == 0 else round(float(s["start"]) * FPS)
        b = round(float(scenes[i + 1]["start"]) * FPS) if i + 1 < len(scenes) else end_all
        files = s.get("urls") or [s["image_url"]]
        for k, u in enumerate(files):
            f0, f1 = a + round((b - a) * k / len(files)), a + round((b - a) * (k + 1) / len(files))
            if f1 > f0:
                out.append({"url": u, "still": not s.get("urls"), "trim": bool(s.get("trim")), "n": f1 - f0, "i": i, "crop": None if s.get("urls") else s.get("crop")})
    return out


def shot(job, fetch, look=None):
    grade = f",{LOOKS[look]},{TAGS}" if look else ""
    src = fetch(job["url"], f"{WORK}/in{job['k']:04d}")
    out, n = f"{WORK}/s{job['k']:04d}.mp4", job["n"]
    if job["still"]:
        z = f"1+0.08*on/{n}" if job["i"] % 2 == 0 else f"1.08-0.08*on/{n}"
        c = job.get("crop")
        # جزء من الرسمة بنسبة 16:9. x و y و w من 0 لـ 1
        cut = f"crop=iw*{float(c['w']):.4f}:ih*{float(c['w']):.4f}:iw*{float(c['x']):.4f}:ih*{float(c['y']):.4f}," if c else ""
        ff("-i", src, "-vf", f"{cut}{fit(src, 2)},"
           f"zoompan=z='{z}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':d={n}:s={W}x{H}:fps={FPS},setsar=1,{TAGS}{grade}",
           "-frames:v", n, "-an", *X264, out)
    else:
        # السرعة بتتظبط على مدة اللقطة عشان آخر صورة تفضل هي بداية اللي بعدها
        # أما trim فبياخد أول المقطع بسرعته الطبيعية ويسيب الباقي
        rate = "PTS-STARTPTS" if job.get("trim") else f"N*{n / frames(src):.6f}/{FPS}/TB"
        ff("-i", src, "-vf", f"{fit(src, sharpen=not job.get('trim'))},setpts={rate},fps={FPS},tpad=stop_mode=clone:stop_duration=2{grade}",
           "-frames:v", n, "-an", *X264, out)
    whole(out, n)
    os.remove(src)
    return out


def shifted(items, inserts):
    """الكتابة بتتزق بعد كل مقطع اتحط قبلها، وبتتشال لو هتركب على مقطع."""
    out = []
    for x in items or []:
        t = float(x.get("t", 0))
        d = float(x.get("dur", 3.5))
        nxt = [c["t"] - t for c in inserts if c["t"] > t]
        if nxt and min(nxt) < d:
            d = min(nxt) - 0.1
        out.append({**x, "t": t + sum(c["dur"] for c in inserts if c["t"] <= t), "dur": d})
    return out


def splice(base, narration, inserts, total, out):
    """كل جزء بيتعمل لوحده وبعدين بيتلزقوا. فلتر واحد للحلقة كلها كان بيخلّص الرام في الحلقات الطويلة."""
    voice, ends, parts = f"{WORK}/voice.wav", [c["t"] for c in inserts] + [total], []
    ff("-i", narration, "-af", f"{AFMT},apad,atrim=0:{total:.3f}", "-c:a", "pcm_s16le", voice)
    sound, prev = ["-c:a", "pcm_s16le", "-ar", RATE, "-ac", 2], 0
    for i, end in enumerate(ends):
        last = round(end * FPS)
        # نص فريم لورا عشان التقريب مايفوّتش أول صورة
        parts.append(f"{WORK}/part{len(parts):03d}.mov")
        ff("-ss", f"{max(0, prev - 0.5) / FPS:.3f}", "-i", base, "-ss", f"{prev / FPS:.3f}", "-i", voice, "-map", "0:v", "-map", "1:a",
           "-vf", f"setpts=PTS-STARTPTS,fps={FPS}", "-af", f"apad,atrim=0:{(last - prev) / FPS:.3f}",
           "-frames:v", last - prev, *X264, *sound, parts[-1])
        whole(parts[-1], last - prev)
        prev = last
        if i < len(inserts):
            c = inserts[i]
            parts.append(f"{WORK}/part{len(parts):03d}.mov")
            ff("-i", c["path"], "-vf", f"{fit(c['path'])},setpts=PTS-STARTPTS,fps={FPS},tpad=stop_mode=clone:stop_duration=1",
               "-af", f"loudnorm=I=-17:TP=-2,{AFMT},apad,atrim=0:{c['dur']:.3f},"
                      f"afade=t=in:d=0.15,afade=t=out:st={max(0, c['dur'] - 0.25):.3f}:d=0.25",
               "-map", "0:v:0", "-map", "0:a:0", "-frames:v", round(c["dur"] * FPS), *X264, *sound, parts[-1])
            whole(parts[-1], round(c["dur"] * FPS))
    join(parts, out)
    drop(voice, *parts)


def join(parts, out):
    lst = f"{WORK}/join.txt"
    with open(lst, "w") as f:
        f.write("".join(f"file '{p}'\n" for p in parts))
    ff("-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out)


def mix(video, music, gain, total, out):
    """موسيقى تحت الكلام، والصوت كله على مستوى يوتيوب."""
    end = f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample={RATE}[out]"
    if music:
        ins = ["-i", video, "-stream_loop", "-1", "-i", music]
        fc = (f"[0:a]{AFMT},asplit[voice][key];"
              f"[1:a]{AFMT},volume={gain},atrim=0:{total:.3f},afade=t=in:d=1,afade=t=out:st={max(0, total - 3):.3f}:d=3[m];"
              f"[m][key]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=700[low];"
              f"[voice][low]amix=inputs=2:duration=first:normalize=0,{end}")
    else:
        ins, fc = ["-i", video], f"[0:a]{AFMT},{end}"
    ff(*ins, "-filter_complex", fc, "-map", "0:v", "-map", "[out]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
       "-movflags", "+faststart", out)


def check(path, total, dur):
    """فحص آلي: المدة، سواد، تجمّد، سكوت، مستوى الصوت، ولوحة صور للمراجعة."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-filter_threads", str(CPUS), "-threads", str(CPUS), "-i", path, "-vf", "scale=320:-2,blackdetect=d=0.6,freezedetect=n=0.001:d=4",
                        "-af", "silencedetect=n=-45dB:d=2.5,ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    near = lambda key: [round(float(x), 1) for x in re.findall(key + r"\s*:?\s*([\d.]+)", r)]
    loud = re.findall(r"I:\s+(-?[\d.]+) LUFS", r)
    grid = f"{WORK}/grid.jpg"
    ff("-i", path, "-vf", f"fps={24 / total:.6f},scale=320:180,tile=6x4", "-frames:v", 1, "-q:v", 5, grid)
    with open(grid, "rb") as f:
        sheet = base64.b64encode(f.read()).decode()
    return {"expected": round(total, 2), "actual": round(dur(path), 2), "lufs": float(loud[-1]) if loud else None,
            "black_at": near("black_start"), "frozen_at": near("freeze_start"), "silent_at": near("silence_start")}, sheet


def build(inp, fetch, dur):
    if not inp.get("scenes"):
        raise ValueError("timeline needs scenes")
    look = inp.get("look")
    if look and look not in LOOKS:
        raise ValueError(f"look مش معروف: {look}. المتاح: {', '.join(LOOKS)}")
    voice = fetch(inp["narration_url"], f"{WORK}/narration")
    total = round((dur(voice) + float(inp.get("tail", 0.6))) * FPS) / FPS
    shots = cut_points(inp["scenes"], total)
    for k, s in enumerate(shots):
        s["k"] = k
    with ThreadPoolExecutor(CPUS) as pool:
        parts = list(pool.map(lambda s: shot(s, fetch, look), shots))
    with open(f"{WORK}/shots.txt", "w") as f:
        f.write("".join(f"file '{p}'\n" for p in parts))
    base = f"{WORK}/base.mp4"
    ff("-f", "concat", "-safe", "0", "-i", f"{WORK}/shots.txt", "-c", "copy", base)
    drop(*parts)   # الديسك هناك ٥ جيجا بس

    inserts = []
    for i, c in enumerate(sorted(inp.get("inserts") or [], key=lambda x: float(x["t"]))):
        p = fetch(c["url"], f"{WORK}/clip{i:02d}")
        t = min(max(round(float(c["t"]) * FPS) / FPS, 0.4), total - 0.4)
        inserts.append({"t": t, "path": p, "dur": int(dur(p) * FPS) / FPS})
    if any(b["t"] - a["t"] < 0.4 for a, b in zip(inserts, inserts[1:])):
        raise ValueError("مقطعين في نفس المكان من التعليق")
    cut = f"{WORK}/cut.mov"
    splice(base, voice, inserts, total, cut)
    drop(base, *(c["path"] for c in inserts))
    full = total + sum(c["dur"] for c in inserts)

    mixed = f"{WORK}/mixed.mp4"
    music = fetch(inp["music_url"], f"{WORK}/music") if inp.get("music_url") else None
    mix(cut, music, float(inp.get("music_gain", 0.35)), full, mixed)
    drop(cut)
    out, n = titles.burn(mixed, shifted(inp.get("titles"), inserts), f"{WORK}/episode.mp4", full)
    qa, sheet = check(out, full, dur)
    # كارت الحلقة الجاية ثابت عن قصد، مش صورة واقفة بالغلط
    card = [x["t"] for x in shifted(inp.get("titles"), inserts) if x.get("type") == "next"]
    if card:
        qa["frozen_at"] = [t for t in qa["frozen_at"] if t < min(card) - 0.5]
    return out, {"duration": round(full, 2), "shots": len(shots), "clips": len(inserts), "titles": n, "qa": qa, "sheet": sheet,
                 "clip_times": [round(c["t"] + sum(x["dur"] for x in inserts[:i]), 2) for i, c in enumerate(inserts)]}
