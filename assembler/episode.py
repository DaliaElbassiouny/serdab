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
    return float(_sh(f'ffprobe -v error -show_entries format=duration -of csv=p=0 "{p}"'))


def build(inp, fetch):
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
