"""
أشكال عرض الفيديو وإفكتاته. بيستخدمها clip (مقاطع يوتيوب) و style (أي فيديو).

mode = "style": {video_url | video_b64, look, enter?, grade?, zoom?, keep_audio?, source?, titles?, upload_url?}

look    full     مالي الشاشة من غير إطار
        card     إطار على خلفية مطموسة
        cinema   شريطين سود وألوان سينما
        tv       تلفزيون قديم: خطوط وتشويش وألوان مزحزحة
        film     فيلم قديم: بني، حبيبات، ورعشة ضوء
        polaroid صورة متعلقة على مكتب، مايلة وبتتحرك بهدوء
        duotone  لونين بس: كحلي ودهبي
enter   none | fade | flash | slide  دخلة المقطع
hits    حركات على لحظات معينة: [{t, dur?, kind, x?, y?, amount?}] والوقت من أول المقطع
        in     تقريب سريع على نقطة (x, y من 0 لـ 1) ويثبت لحد ما dur تخلص
        out    يبدأ قريب ويبعد بهدوء
        shake  هزة قصيرة
        flash  ومضة بيضا
"""
import base64, os, subprocess

WORK = "/tmp/job"
W, H, FPS = 1920, 1080, 25
K = H / 720     # المقاسات تحت محسوبة على 720 وبتتضرب في K
px = lambda v: round(v * K)
MAX_SECONDS = 60
LOOKS = ("full", "card", "cinema", "tv", "film", "polaroid", "duotone")
ENTERS = ("none", "fade", "flash", "slide")
HITS = {"in": (1.6, 0.35), "out": (1.6, 0.35), "shake": (0.5, 0.06), "flash": (0.3, 0)}     # المدة والقوة
GRADE = "eq=contrast=1.07:saturation=0.88:brightness=-0.015,colorbalance=rs=0.03:bs=-0.03:bh=-0.04,"
FILL = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])


def pick(inp):
    look, enter = inp.get("look") or inp.get("frame") or "full", inp.get("enter") or "none"
    if look not in LOOKS:
        raise ValueError(f"unknown look: {look}")
    if enter not in ENTERS:
        raise ValueError(f"unknown enter: {enter}")
    return look, enter


def zoom(seconds, amount=0.05):
    n = max(1, round(seconds * FPS))
    # التكبير الأول بيمنع الرعشة في الزووم البطيء
    return (f",scale={W * 2}:{H * 2},zoompan=z='1+{amount}*on/{n}':x='(iw-iw/zoom)/2':"
            f"y='(ih-ih/zoom)/2':d=1:s={W}x{H}:fps={FPS}")


def clean_hits(items, seconds):
    """يرتّب الحركات ويشيل اللي برّه المقطع أو راكبة على اللي قبلها."""
    out, last = [], -1.0
    for h in sorted(items or [], key=lambda i: float(i.get("t", 0))):
        kind = h.get("kind")
        if kind not in HITS:
            raise ValueError(f"unknown hit: {kind}")
        dur, amount = HITS[kind]
        t = max(0.0, float(h.get("t", 0)))
        dur = min(float(h.get("dur") or dur), seconds - t)
        if dur < 0.25 or t < last:
            continue
        last = t + dur
        out.append({"kind": kind, "t": t, "end": t + dur, "dur": dur,
                    "amount": min(0.8, max(0.0, float(h.get("amount") or amount))),
                    "x": min(1.0, max(0.0, float(h.get("x", 0.5)))),
                    "y": min(1.0, max(0.0, float(h.get("y", 0.4))))})
    return out


def moves(hits):
    """فلتر الحركات، بيتحط على الفيديو نفسه قبل الإطار والترجمة."""
    if not hits:
        return ""
    T = f"(on/{FPS})"
    ease = lambda p: f"(1-pow(1-clip({p},0,1),3))"
    z, x, y, light = "1", "0.5", "0.5", []
    for h in hits:
        a, b, k, d = h["t"], h["end"], h["amount"], h["dur"]
        on = f"between({T},{a:.3f},{b:.3f})"
        fx, fy = f'{h["x"]:.3f}', f'{h["y"]:.3f}'
        if h["kind"] == "in":
            z += f"+{on}*{k}*" + ease(f"({T}-{a:.3f})/0.28") + "*" + ease(f"({b:.3f}-{T})/0.22")
        elif h["kind"] == "out":
            z += f"+{on}*{k}*(1-" + ease(f"({T}-{a:.3f})/{d:.3f}") + ")"
        elif h["kind"] == "shake":
            fade = f"({b:.3f}-{T})/{d:.3f}"
            z += f"+{on}*{k}*clip({fade}*3,0,1)"
            fx, fy = f"(0.5+0.5*sin({T}*71)*{fade})", f"(0.5+0.5*sin({T}*57)*{fade})"
        else:
            light.append(f"0.6*between(t,{a:.3f},{b:.3f})*({b:.3f}-t)/{d:.3f}")
            continue
        x, y = f"if({on},{fx},{x})", f"if({on},{fy},{y})"
    fc = ""
    if z != "1":
        # x و y نقطة في الصورة، والقص بيتوسّط عليها من غير ما يخرج برّه
        fc += (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},setsar=1,"
               f"zoompan=z='{z}':x='clip(iw*({x})-iw/zoom/2,0,iw-iw/zoom)':"
               f"y='clip(ih*({y})-ih/zoom/2,0,ih-ih/zoom)':d=1:s={W}x{H}:fps={FPS},")
    if light:
        fc += "eq=brightness='" + "+".join(light) + "':eval=frame,"
    return fc


def graph(inp, seconds):
    """filter_complex كامل من [0:v] لـ [v]."""
    look, enter = pick(inp)
    grade = GRADE if inp.get("grade") else ""
    zoomed = zoom(seconds) if inp.get("zoom") else ""
    head = f"[0:v]fps={FPS}," + moves(clean_hits(inp.get("hits"), seconds))

    if look in ("card", "polaroid"):
        w, h = (px(1000), px(562)) if look == "card" else (px(820), px(462))
        bg = ("eq=brightness=-0.22:saturation=0.6" if look == "card"
              else "eq=brightness=-0.3:saturation=0.35,colorbalance=rs=0.12:bs=-0.1")
        fc = (head + "split[a][b];"
              "[a]scale=320:180:force_original_aspect_ratio=increase,crop=320:180,gblur=sigma=9,"
              f"{bg},scale={W}:{H}[bg];"
              f"[b]{grade}scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1,")
        if look == "card":
            fc += f"pad=iw+{px(8)}:ih+{px(8)}:{px(4)}:{px(4)}:color=0xf4efe4[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1"
        else:
            tilt = "(-3+1.2*sin(t*0.7))*PI/180"
            fc += (f"pad=iw+{px(36)}:ih+{px(96)}:{px(18)}:{px(18)}:color=0xf4efe4,format=rgba,split[p][s];"
                   f"[s]colorchannelmixer=rr=0:gg=0:bb=0:aa=0.55,pad=iw+{px(60)}:ih+{px(60)}:{px(30)}:{px(30)}:color=black@0,"
                   f"gblur=sigma={px(12)},rotate='{tilt}':c=none:ow=rotw(0.08):oh=roth(0.08)[sh];"
                   f"[p]pad=iw+{px(60)}:ih+{px(60)}:{px(30)}:{px(30)}:color=black@0,rotate='{tilt}':c=none:ow=rotw(0.08):oh=roth(0.08)[ph];"
                   f"[bg][sh]overlay=(W-w)/2+{px(10)}:(H-h)/2+{px(16)}[x];[x][ph]overlay=(W-w)/2:(H-h)/2,setsar=1")
        fc += zoomed
    else:
        fc = head + grade + FILL + zoomed
        if look == "cinema":
            fc += (",curves=r='0/0 0.25/0.2 0.75/0.82 1/1':b='0/0.06 0.25/0.29 0.75/0.68 1/0.92',"
                   f"eq=contrast=1.06,drawbox=0:0:{W}:{px(60)}:black:fill,drawbox=0:{H - px(60)}:{W}:{px(60)}:black:fill")
        elif look == "tv":
            fc += (f",eq=saturation=1.25:contrast=1.1,gblur=sigma={1.1 * K:.2f}:steps=1,rgbashift=rh=-{px(4)}:bh={px(4)},"
                   f"noise=alls=16:allf=t,drawgrid=w=iw:h={px(4)}:t={max(1, round(K))}:color=black@0.35,"
                   "lenscorrection=k1=0.05:k2=0.03:i=bilinear,vignette=PI/4.2")
        elif look == "film":
            fc += (",colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131,"
                   "eq=contrast=1.12:saturation=0.75:brightness='0.02*sin(t*23)+0.015*sin(t*41)':eval=frame,"
                   f"noise=alls=22:allf=t,scale={W + px(16)}:{H + px(10)},"
                   f"crop={W}:{H}:'{px(8)}+{px(3)}*sin(t*9)':'{px(5)}+{px(3)}*sin(t*13)',vignette=PI/3.8")
        elif look == "duotone":
            fc += (",hue=s=0,eq=contrast=1.2,format=gbrp,"
                   "curves=r='0/0.05 0.5/0.55 1/1':g='0/0.08 0.5/0.42 1/0.86':b='0/0.22 0.5/0.3 1/0.55'")
    if inp.get("grade") and look in ("full", "card"):
        fc += ",vignette=PI/5.5"
    fc += ",format=yuv420p"

    if enter == "fade":
        fc += ",fade=t=in:d=0.4"
    elif enter == "flash":
        fc += ",fade=t=in:d=0.35:color=white"
    elif enter == "slide":
        fc += (f"[m];color=black:s={W}x{H}:r={FPS}:d={seconds:.3f}[k];"
               "[k][m]overlay=x='if(lt(t,0.45),W*pow(1-t/0.45,3),0)':y=0:shortest=1,format=yuv420p")
    return fc + "[v]"


def render(src, out, inp, seconds):
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", src,
           "-filter_complex", graph(inp, seconds), "-map", "[v]"]
    if inp.get("keep_audio"):
        cmd += ["-map", "0:a?", "-c:a", "aac", "-b:a", "160k",
                "-af", f"afade=t=in:d=0.15,afade=t=out:st={max(0, seconds - 0.25):.3f}:d=0.25"]
    run(cmd + ["-t", f"{seconds:.3f}", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "18", "-movflags", "+faststart", out])
    return out


def finish(video, inp, seconds):
    """الكتابة واسم المصدر فوق المقطع بعد الإفكت."""
    import titles
    items = list(inp.get("titles") or [])
    if inp.get("source"):
        items.append({"type": "source", "t": 0, "dur": seconds,
                      "main": f"المصدر: {inp['source']}"})
    return titles.burn(video, items, f"{WORK}/finished.mp4", seconds)


def load(inp, fetch, probe):
    """الفيديو من رابط أو من base64، ومعاه طوله."""
    src = f"{WORK}/style_src"
    if inp.get("video_b64"):
        with open(src, "wb") as f:
            f.write(base64.b64decode(inp["video_b64"]))
    else:
        fetch(inp["video_url"], src)
    seconds = probe(src)
    if seconds > MAX_SECONDS:
        raise ValueError(f"الفيديو أطول من {MAX_SECONDS} ثانية")
    return src, seconds


def audio(inp, fetch, probe):
    """mode = "audio": صوت المقطع لوحده mp3، عشان يتفرّغ ويتترجم.
    نفس مدخلات clip (url, start, end) أو style (video_url | video_b64)."""
    info = {}
    if inp.get("url"):
        import clip
        src, seconds, info = clip.download(inp, audio_only=True)
    else:
        src, seconds = load(inp, fetch, probe)
    out = f"{WORK}/speech.mp3"
    run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vn", "-t", f"{seconds:.3f}",
         "-ac", "1", "-ar", "44100", "-b:a", "48k" if seconds > 120 else "96k", out])
    return out, {**info, "duration": round(seconds, 2)}


def style(inp, fetch, probe):
    look, enter = pick(inp)
    src, seconds = load(inp, fetch, probe)
    out = render(src, f"{WORK}/styled.mp4", inp, seconds)
    out, n = finish(out, inp, seconds)
    return out, {"look": look, "enter": enter, "duration": round(seconds, 2), "titles": n}
