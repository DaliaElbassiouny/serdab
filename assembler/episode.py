# -*- coding: utf-8 -*-
"""سرداب — بناء الحلقة كاملة على RunPod:
صور ثابتة بحركة كين بيرنز + تعليق صوتي + كتابة عربي محروقة.

مدخلات mode="episode":
  images:   [url, ...]              ترتيبها هو ترتيب الحلقة
  voices:   [url, ...]              التعليق الصوتي بالترتيب
  captions: [{beat, frac, dur, main, accent}]   أو [{t, dur, main, accent}]
  lead, gap, tail, fps              اختيارية
  upload_url                        رابط PUT نرفع عليه الناتج
"""
import os, subprocess
import arabic

WORK = "/tmp/job"
W, H = 1280, 720


def _sh(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(cmd[:300] + "\n" + r.stderr[-2500:])
    return r.stdout.strip()


def _dur(p):
    """مدة الملف. ملفات webm من ComfyUI مابيبقاش فيها مدة في الهيدر
    وffprobe بيرجّع N/A، فبنرجع نعد الباكتات ونقسم على الفريم ريت."""
    for args in ('-show_entries format=duration',
                 '-select_streams v:0 -show_entries stream=duration',
                 '-select_streams a:0 -show_entries stream=duration'):
        try:
            v = _sh(f'ffprobe -v error {args} -of csv=p=0 "{p}"')
            v = v.strip().strip(',').splitlines()[0].strip()
            f = float(v)
            if f > 0:
                return f
        except Exception:
            pass
    # عدّ الباكتات (من غير فك ترميز — سريع)
    out = _sh(f'ffprobe -v error -select_streams v:0 -count_packets '
              f'-show_entries stream=nb_read_packets,avg_frame_rate '
              f'-of default=nw=1:nk=1 "{p}"')
    vals = [x.strip() for x in out.splitlines() if x.strip()]
    rate, nb = None, None
    for v in vals:
        if '/' in v:
            a, b = v.split('/')
            if float(b):
                rate = float(a) / float(b)
        elif v.isdigit():
            nb = int(v)
    if nb and rate and rate > 0:
        return nb / rate
    raise RuntimeError(f"مش عارف أقيس مدة {os.path.basename(p)} — ffprobe رجّع: {out!r}")


def build(inp, fetch):
    # لو جايين لقطات متحركة نروح للمسار بتاعها
    if inp.get("clips"):
        return build_clips(inp, fetch)

    fps = int(inp.get("fps", 25))
    lead = float(inp.get("lead", 1.2))
    gap = float(inp.get("gap", 0.55))
    tail = float(inp.get("tail", 1.8))

    imgs = inp.get("images") or []
    vcs = inp.get("voices") or []
    if not imgs:
        raise ValueError("episode needs images")
    if not vcs:
        raise ValueError("episode needs voices")

    # ---- تنزيل ----
    ip = [fetch(u, f"{WORK}/img{i:03d}.png") for i, u in enumerate(imgs)]
    vp = [fetch(u, f"{WORK}/voc{i:02d}.mp3") for i, u in enumerate(vcs)]

    # ---- التوقيت ----
    vd = [_dur(p) for p in vp]
    offs, t = [], lead
    for d in vd:
        offs.append(t)
        t += d + gap
    total = t - gap + tail
    n_img = len(ip)
    per = total / n_img

    # ---- الكتابة ----
    caps = []
    for c in (inp.get("captions") or []):
        if "t" in c:
            t0 = float(c["t"])
        else:
            b = int(c.get("beat", 1)) - 1
            if b < 0 or b >= len(vd):
                continue
            t0 = offs[b] + float(c.get("frac", 0.0)) * vd[b]
        caps.append((t0, float(c.get("dur", 4.2)),
                     c.get("main", ""), c.get("accent")))
    caps.sort()
    for k, (_, _, main, accent) in enumerate(caps):
        arabic.caption_png(f"{WORK}/cap{k:02d}.png", main, accent,
                           size=int(inp.get("cap_size", 76)))

    # ---- ١. شريط الصورة ----
    ins, parts, cc = [], [], ""
    for i, p in enumerate(ip):
        nf = max(2, int(round(per * fps)))
        z0, z1 = (1.0, 1.10) if i % 2 == 0 else (1.10, 1.0)
        pdir = 1 if (i // 2) % 2 == 0 else -1
        ins.append(f'-loop 1 -framerate {fps} -t {per + 0.5:.4f} -i "{p}"')
        parts.append(
            f"[{i}:v]scale={W*2}:{H*2}:flags=lanczos,"
            f"zoompan=z='{z0}+({z1}-{z0})*on/{nf}':"
            f"x='(iw-iw/zoom)/2+{pdir}*(iw-iw/zoom)*0.12*(on/{nf}-0.5)':"
            f"y='(ih-ih/zoom)/2':d=1:s={W}x{H}:fps={fps},"
            f"setsar=1,trim=end_frame={nf},setpts=PTS-STARTPTS[s{i}]")
        cc += f"[s{i}]"
    fc = ";".join(parts) + ";" + cc + f"concat=n={n_img}:v=1:a=0[vid]"
    raw = f"{WORK}/raw.mp4"
    _sh(f'ffmpeg -y -v error {" ".join(ins)} -filter_complex "{fc}" -map "[vid]" '
        f'-c:v libx264 -preset veryfast -crf 21 -pix_fmt yuv420p -r {fps} '
        f'-t {total:.3f} "{raw}"')

    # ---- ٢. حرق الكتابة ----
    vid = raw
    if caps:
        capin = " ".join(f'-i "{WORK}/cap{k:02d}.png"' for k in range(len(caps)))
        prev, vf = "[0:v]", []
        for k, (t0, cd, _, _) in enumerate(caps):
            lbl = f"[c{k}]"
            vf.append(f"{prev}[{k+1}:v]overlay=0:0:"
                      f"enable='between(t,{t0:.2f},{t0+cd:.2f})'{lbl}")
            prev = lbl
        vid = f"{WORK}/caps.mp4"
        _sh(f'ffmpeg -y -v error -i "{raw}" {capin} -filter_complex "{";".join(vf)}" '
            f'-map "{prev}" -c:v libx264 -preset veryfast -crf 21 '
            f'-pix_fmt yuv420p "{vid}"')

    # ---- ٣. الصوت ----
    ain = " ".join(f'-i "{p}"' for p in vp)
    ap, lab = [], []
    for i, o in enumerate(offs):
        ms = int(o * 1000)
        ap.append(f"[{i+1}:a]adelay={ms}|{ms},aresample=48000[a{i}]")
        lab.append(f"[a{i}]")
    nv = len(vp)
    afc = (";".join(ap) + ";" + "".join(lab) +
           f"amix=inputs={nv}:duration=longest,volume={nv},alimiter=limit=0.95[aout]")
    out = f"{WORK}/episode.mp4"
    _sh(f'ffmpeg -y -v error -i "{vid}" {ain} -filter_complex "{afc}" '
        f'-map 0:v -map "[aout]" -c:v copy -c:a aac -b:a 160k '
        f'-t {total:.3f} -movflags +faststart "{out}"')

    return out, {"duration": round(total, 2), "shots": n_img,
                 "beats": nv, "captions": len(caps),
                 "per_shot": round(per, 2)}


# ============================================================
# مسار اللقطات المتحركة (webm من Wan) بدل الصور الثابتة
# ============================================================
#   clips:      [url, ...]   ٥٤ لقطة بالترتيب
#   voices:     [url, ...]   ١٣ تعليق صوتي
#   beat_shots: [3,3,...]    كام لقطة في كل مقطع — مجموعها = عدد اللقطات
#
# المبدأ: كل مقطع صوتي مربوط بلقطاته. لو الصوت أطول من لقطاته
# نبطّأ اللقطات دي لوحدها (بحد أقصى ١.٦×) وإلا نثبّت آخر فريم.
# كده الصوت والصورة مايفرقوش أبدًا، والفرق مابيتراكمش من مقطع للي بعده.

MAX_SLOW = 1.6   # أقصى تبطيء مسموح بيه قبل ما يبان سلو موشن
MIN_HOLD = 0.05


def build_clips(inp, fetch):
    fps  = int(inp.get("fps", 25))
    lead = float(inp.get("lead", 1.2))
    gap  = float(inp.get("gap", 0.55))
    tail = float(inp.get("tail", 1.8))

    clips = inp.get("clips") or []
    vcs   = inp.get("voices") or []
    if not clips:
        raise ValueError("episode needs clips")
    if not vcs:
        raise ValueError("episode needs voices")

    bs = inp.get("beat_shots") or []
    if sum(bs) != len(clips):
        # مفيش مابينج سليم — نوزّع بالتساوي
        n = len(vcs)
        base, rem = divmod(len(clips), n)
        bs = [base + (1 if i < rem else 0) for i in range(n)]

    # ---- تنزيل ----
    cp = [fetch(u, f"{WORK}/clip{i:03d}.webm") for i, u in enumerate(clips)]
    vp = [fetch(u, f"{WORK}/voc{i:02d}.mp3") for i, u in enumerate(vcs)]
    vd = [_dur(p) for p in vp]

    # ---- بناء كل مقطع على حدة ----
    beat_files, beat_start, offs = [], [], []
    t = 0.0
    k = 0
    for i, n_sh in enumerate(bs):
        mine = cp[k:k + n_sh]
        k += n_sh
        if not mine:
            continue
        nat = sum(_dur(p) for p in mine)             # الطول الطبيعي للقطات
        head = lead if i == 0 else 0.0
        need = head + vd[i] + gap                    # الوقت اللي الصوت محتاجه

        factor, hold = 1.0, 0.0
        if need > nat:
            factor = min(need / nat, MAX_SLOW)
            if nat * factor < need - MIN_HOLD:
                hold = need - nat * factor           # نثبّت آخر فريم للباقي
        dur = max(nat * factor + hold, nat * factor)

        ins, parts, cc = [], [], ""
        for j, p in enumerate(mine):
            ins.append(f'-i "{p}"')
            parts.append(
                f"[{j}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,"
                f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},"
                f"setpts={factor:.5f}*PTS[v{j}]")
            cc += f"[v{j}]"
        fc = ";".join(parts) + ";" + cc + f"concat=n={len(mine)}:v=1:a=0[bv]"
        if hold > 0.01:
            fc += f";[bv]tpad=stop_mode=clone:stop_duration={hold:.3f}[bo]"
            lblv = "[bo]"
        else:
            lblv = "[bv]"

        bf = f"{WORK}/beat{i:02d}.mp4"
        _sh(f'ffmpeg -y -v error {" ".join(ins)} -filter_complex "{fc}" '
            f'-map "{lblv}" -c:v libx264 -preset veryfast -crf 21 '
            f'-pix_fmt yuv420p -r {fps} -an "{bf}"')

        real = _dur(bf)
        beat_start.append(t)
        offs.append(t + head)
        beat_files.append(bf)
        t += real

    total = t + tail

    # ---- الكتابة العربية ----
    caps = []
    for c in (inp.get("captions") or []):
        if "t" in c:
            t0 = float(c["t"])
        else:
            b = int(c.get("beat", 1)) - 1
            if b < 0 or b >= len(offs):
                continue
            t0 = offs[b] + float(c.get("frac", 0.0)) * vd[b]
        caps.append((t0, float(c.get("dur", 4.2)),
                     c.get("main", ""), c.get("accent")))
    caps.sort()
    for idx, (_, _, main, accent) in enumerate(caps):
        arabic.caption_png(f"{WORK}/cap{idx:02d}.png", main, accent,
                           size=int(inp.get("cap_size", 76)))

    # ---- لصق المقاطع (نسخ بدون إعادة ترميز) ----
    lst = f"{WORK}/beats.txt"
    with open(lst, "w") as f:
        for bf in beat_files:
            f.write(f"file '{bf}'\n")
    raw = f"{WORK}/raw.mp4"
    _sh(f'ffmpeg -y -v error -f concat -safe 0 -i "{lst}" -c copy "{raw}"')

    # ---- حرق الكتابة ----
    vid = raw
    if caps:
        capin = " ".join(f'-i "{WORK}/cap{idx:02d}.png"' for idx in range(len(caps)))
        prev, vf = "[0:v]", []
        for idx, (t0, cd, _, _) in enumerate(caps):
            lbl = f"[c{idx}]"
            vf.append(f"{prev}[{idx+1}:v]overlay=0:0:"
                      f"enable='between(t,{t0:.2f},{t0+cd:.2f})'{lbl}")
            prev = lbl
        vid = f"{WORK}/caps.mp4"
        _sh(f'ffmpeg -y -v error -i "{raw}" {capin} -filter_complex "{";".join(vf)}" '
            f'-map "{prev}" -c:v libx264 -preset veryfast -crf 21 '
            f'-pix_fmt yuv420p "{vid}"')

    # ---- الصوت ----
    ain = " ".join(f'-i "{p}"' for p in vp)
    ap, lab = [], []
    for i, o in enumerate(offs):
        ms = int(o * 1000)
        ap.append(f"[{i+1}:a]adelay={ms}|{ms},aresample=48000[a{i}]")
        lab.append(f"[a{i}]")
    nv = len(vp)
    afc = (";".join(ap) + ";" + "".join(lab) +
           f"amix=inputs={nv}:duration=longest,volume={nv},alimiter=limit=0.95[aout]")
    out = f"{WORK}/episode.mp4"
    _sh(f'ffmpeg -y -v error -i "{vid}" {ain} -filter_complex "{afc}" '
        f'-map 0:v -map "[aout]" -c:v copy -c:a aac -b:a 160k '
        f'-t {total:.3f} -movflags +faststart "{out}"')

    return out, {"duration": round(total, 2), "shots": len(clips),
                 "beats": nv, "captions": len(caps),
                 "beat_starts": [round(x, 2) for x in beat_start],
                 "voice_at": [round(x, 2) for x in offs],
                 "source": "clips"}


# ============================================================
# فحص الجودة — لوحة فريمات + قياس الصوت، عشان نراجع الحلقة
# قبل النشر من غير ما ننزّلها كاملة
# ============================================================
def probe(inp, fetch):
    url = inp.get("url")
    if not url:
        raise ValueError("probe needs url")
    src = fetch(url, f"{WORK}/probe_in.mp4")
    dur = _dur(src)

    n    = int(inp.get("frames", 24))
    cols = int(inp.get("cols", 6))
    cw   = int(inp.get("cell_w", 320))
    rows = (n + cols - 1) // cols
    ch   = int(round(cw * 9 / 16 / 2) * 2)

    # من وقت لوقت عشان ما ناخدش كله من أول الحلقة
    t0 = float(inp.get("from", 0.0))
    t1 = float(inp.get("to", dur))
    span = max(t1 - t0, 0.1)
    rate = n / span

    grid = f"{WORK}/grid.jpg"
    _sh(f'ffmpeg -y -v error -ss {t0:.2f} -t {span:.2f} -i "{src}" '
        f'-vf "fps={rate:.6f},scale={cw}:{ch},tile={cols}x{rows}" '
        f'-frames:v 1 -q:v {int(inp.get("q", 4))} "{grid}"')

    # قياس الصوت كل فترة — عشان نشوف السكوت والكلام فين
    levels = []
    try:
        wav = f"{WORK}/probe.wav"
        _sh(f'ffmpeg -y -v error -i "{src}" -vn -ac 1 -ar 8000 '
            f'-c:a pcm_s16le "{wav}"')
        import wave as _w, array as _a, math as _m
        with _w.open(wav) as w:
            sr, nf = w.getframerate(), w.getnframes()
            buf = _a.array("h")
            buf.frombytes(w.readframes(nf))
        step = int(inp.get("audio_step", 5))
        for s in range(0, int(len(buf) / sr) + 1, step):
            seg = buf[s * sr:(s + step) * sr]
            if not len(seg):
                break
            rms = _m.sqrt(sum(x * x for x in seg) / len(seg))
            levels.append({"t": s, "rms": int(rms)})
    except Exception as e:
        levels = [{"error": str(e)[:200]}]

    return grid, {"duration": round(dur, 2), "frames": n,
                  "grid": f"{cols}x{rows}", "from": t0, "to": round(t1, 2),
                  "audio": levels}
