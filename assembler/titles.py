"""
كتابة متحركة احترافية فوق الفيديو.

كل عنصر: {type, t, dur, main, sub?, number?}
  title  عنوان فصل كبير في النص
  stat   رقم بيعدّ، ومعاه وصف (number + main)
  place  مكان وتاريخ أو اسم شخص، تحت
  quote  اقتباس بيظهر كلمة كلمة، و sub اسم صاحبه
  source مصدر المقطع، صغير تحت
  sub    سطر ترجمة، تحت في النص
  subscribe شارة اشتراك صغيرة في الجنب (main اسم القناة، sub كلمة الزرار)
  question  سؤال المشاهدين في آخر الحلقة (main السؤال، sub الدعوة للكومنت)
  next      كارت الحلقة الجاية: فيديو ثابت جاهز (next_card.mp4) بيغطي الشاشة لحد آخر الحلقة، وفيه مكان لعناصر End screen. main مابيتكتبش
  emoji  إيموجي متحرك (main)، و x و y مكانه من 0 لـ 1

الكتابة بتترسم في Chromium عشان العربي يطلع مظبوط، وكل فريم بيتحسب
من وقته، فالحركة ثابتة ومابتتأثرش بسرعة الجهاز.
"""
import os, shutil, subprocess
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright

WORK = "/tmp/job"
HERE = os.path.dirname(os.path.abspath(__file__))
CHROMIUM = os.environ.get("CHROMIUM", "/usr/bin/chromium")
TYPES = {"title", "stat", "place", "quote", "source", "sub", "emoji", "subscribe", "question", "next"}
FPS = 25
IN_SECONDS, OUT_SECONDS = 2.4, 0.5     # الحركة هنا بس، واللي بينهم صورة ثابتة
SUB_IN, SUB_OUT = 0.16, 0.12           # الترجمة لازم تظهر وتختفي بسرعة


def clean(items, total):
    """يرتّب العناصر ويشيل اللي ناقص أو برّه الفيديو أو راكب على غيره."""
    out, last = [], {}
    for x in sorted(items or [], key=lambda i: float(i.get("t", 0))):
        kind, main = x.get("type"), str(x.get("main") or "").strip()
        if kind not in TYPES or not main:
            continue
        if kind == "stat" and not str(x.get("number") or "").strip():
            continue
        t = max(0.0, float(x.get("t", 0)))
        dur = min(float(x.get("dur", 3.5)), total - t)
        layer = kind if kind in ("source", "sub", "emoji", "subscribe") else "main"
        if dur < {"sub": 0.4, "emoji": 0.8}.get(kind, 1.2) or t < last.get(layer, 0):
            continue
        last[layer] = t + dur
        out.append({"type": kind, "t": t, "dur": round(dur, 3), "main": main,
                    "sub": str(x.get("sub") or "").strip(),
                    "x": float(x.get("x", 0.85)), "y": float(x.get("y", 0.25)),
                    "number": str(x.get("number") or "").strip()})
    return out


def draw(items, height=720):
    """يرسم كل عنصر سلسلة PNG شفافة، ويرجّع ملف concat لكل واحد."""
    lists = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROMIUM,
                              args=["--no-sandbox", "--allow-file-access-from-files"])
        # الصفحة مرسومة على 1280x720، والتكبير بيخلّي الحروف حادة على مقاس الفيديو نفسه
        page = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=height / 720)
        page.goto(f"file://{HERE}/titles.html")
        for k, it in enumerate(items):
            if it["type"] == "next":
                lists.append(None)
                continue
            d = f"{WORK}/title{k:02d}"
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d)
            page.evaluate("i => setup(i)", it)
            n = max(1, round(it["dur"] * FPS))
            t_in, t_out = {"sub": (SUB_IN, SUB_OUT), "emoji": (it["dur"], 0), "subscribe": (it["dur"], 0)}.get(it["type"], (IN_SECONDS, OUT_SECONDS))
            lst, f = [], 0
            while f < n:
                t = f / FPS
                page.evaluate("t => frame(t)", t)
                png = f"{d}/{f:04d}.png"
                page.screenshot(path=png, omit_background=True)
                hold_end = n - round(t_out * FPS)
                step = hold_end - f if t >= t_in and f < hold_end else 1
                lst.append(f"file '{png}'\nduration {step / FPS:.4f}\n")
                f += step
            path = f"{WORK}/title{k:02d}.txt"
            with open(path, "w") as fh:
                fh.write("ffconcat version 1.0\n" + "".join(lst) + f"file '{png}'\n")
            lists.append(path)
        b.close()
    return lists


def burn(video, items, out, total):
    """يحط الكتابة فوق الفيديو، والصوت بيتنقل زي ما هو."""
    items = clean(items, total)
    if not items:
        return video, 0
    size = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", video],
                          capture_output=True, text=True).stdout.strip().split("\n")[0].split("x")
    W, H = int(size[0]), int(size[1])
    # RunPod بيشغّل الـ handler جوه asyncio، و Playwright المتزامن بيرفض يشتغل هناك
    with ThreadPoolExecutor(1) as pool:
        lists = pool.submit(draw, items, H).result()
    # كل كتابة في جزء لوحدها: ffmpeg بيقرا صور كل الكتابات من الأول، ومع حلقة طويلة الرام بتخلص
    groups = []
    for it, lst in sorted(zip(items, lists), key=lambda x: x[0]["t"]):
        if groups and (total <= 120 or it["t"] < groups[-1]["end"] + 0.2):
            groups[-1]["items"].append((it, lst))
        else:
            groups.append({"start": it["t"], "end": 0, "items": [(it, lst)]})
        groups[-1]["end"] = max(groups[-1]["end"], it["t"] + it["dur"])
    cuts = [0] + [round((a["end"] + b["start"]) / 2 * FPS) for a, b in zip(groups, groups[1:])] + [None]
    parts = []
    for g, first, last in zip(groups, cuts, cuts[1:]):
        ins, fc, prev = [], ["[0:v]setpts=PTS-STARTPTS" + ("" if len(groups) == 1 else f",fps={FPS}") + "[base]"], "[base]"
        for k, (it, lst) in enumerate(g["items"]):
            t = it["t"] - first / FPS
            ins += ["-f", "concat", "-safe", "0", "-i", lst] if lst else ["-i", f"{HERE}/next_card.mp4"]
            hold = "" if lst else f",scale={W}:{H}:flags=lanczos,tpad=stop_mode=clone:stop_duration={it['dur']:.3f}"
            fc.append(f"[{k+1}:v]fps={FPS}{hold},format=rgba,setpts=PTS-STARTPTS+{t:.3f}/TB[t{k}]")
            fc.append(f"{prev}[t{k}]overlay=0:0:eof_action=pass:enable='between(t,{t:.3f},{t + it['dur']:.3f})'[o{k}]")
            prev = f"[o{k}]"
        parts.append(f"{out}.{len(parts):03d}.mp4")
        run("-filter_complex_threads", "2", "-ss", f"{max(0, first - 0.5) / FPS:.3f}", "-i", video, *ins,
            "-filter_complex", ";".join(fc), "-map", prev, *([] if last is None else ["-frames:v", str(last - first)]),
            "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", parts[-1])
    with open(f"{out}.txt", "w") as f:
        f.write("".join(f"file '{p}'\n" for p in parts))
    run("-f", "concat", "-safe", "0", "-i", f"{out}.txt", "-i", video, "-map", "0:v", "-map", "1:a?", "-c", "copy",
        "-movflags", "+faststart", out)
    for p in parts:
        os.remove(p)
    return out, len(items)


def run(*args):
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:].strip() or f"ffmpeg وقف فجأة (كود {r.returncode})، غالبًا الرام خلصت")


def text(inp, fetch, dur):
    """mode = "text": {video_url, items, upload_url?}"""
    src = fetch(inp["video_url"], f"{WORK}/src_video")
    total = dur(src)
    out, n = burn(src, inp.get("items"), f"{WORK}/titled.mp4", total)
    if not n:
        raise ValueError("مفيش كتابة صالحة تتحط على الفيديو")
    return out, {"duration": round(total, 2), "titles": n}


THUMB = """<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><style>
@font-face{font-family:Cairo;src:url("Cairo.ttf");font-weight:200 1000}
*{margin:0;box-sizing:border-box}body{width:1280px;height:720px;overflow:hidden;font-family:Cairo;background:#000}
img{position:absolute;width:100%;height:100%;object-fit:cover}
i{position:absolute;inset:0;background:linear-gradient(270deg,rgba(6,9,18,.88) 0,rgba(6,9,18,.5) 40%,transparent 68%)}
div{position:absolute;right:56px;top:0;bottom:0;width:640px;display:flex;flex-direction:column;justify-content:center;text-shadow:0 4px 24px rgba(0,0,0,.6)}
b{font-weight:1000;line-height:1.3;color:#fff;text-wrap:balance}em{font-style:normal;font-weight:800;font-size:52px;line-height:1.5;color:#e9b44c}
</style><img><i></i><div><em></em><b></b></div>"""


# الشكل اللي داليا اختارته: وش كبير مقصوص بحد أبيض وتوهج، صورة مايلة بتعليق، وكلمتين كبار أبيض وأصفر
POP = """<!doctype html><html lang="ar"><meta charset="utf-8"><style>
@font-face{font-family:Cairo;src:url("Cairo.ttf");font-weight:200 1000}
*{margin:0;box-sizing:border-box}body{position:relative;width:1280px;height:720px;overflow:hidden;font-family:Cairo;background:radial-gradient(circle at 25% 40%,var(--a),var(--b) 50%,#060407 88%)}
body>*{position:absolute}.card p,.big,.pill{direction:rtl}
.rays{inset:-300px;background:repeating-conic-gradient(from 0deg at 50% 45%,#ffffff0d 0 5deg,transparent 5deg 12deg)}
.who{filter:contrast(1.08) brightness(1.04) drop-shadow(3px 0 0 #fff) drop-shadow(-3px 0 0 #fff) drop-shadow(0 -3px 0 #fff) drop-shadow(0 0 26px var(--g))}
.shade{inset:0;background:linear-gradient(transparent 58%,#000b 92%)}
.card{right:34px;top:20px;width:560px;height:372px;background:#fbf7ec;transform:rotate(2.5deg);box-shadow:0 16px 40px #000b;padding:12px}
.card.bare{height:326px}.card>div:first-child{height:290px;background-size:cover;background-position:50% 30%;filter:contrast(1.08) brightness(1.1)}
.card p{text-align:center;color:#151515;font-size:38px;line-height:54px;font-weight:900;white-space:nowrap}
.big{right:34px;bottom:104px;color:#fff;font-weight:1000;line-height:1.1;white-space:nowrap;paint-order:stroke;-webkit-text-stroke:16px #000;filter:drop-shadow(0 8px 10px #000c)}
.big span{color:#ffd21f}
.pill{right:34px;bottom:24px;font-size:42px;font-weight:900;line-height:1.2;padding:4px 26px 12px;white-space:nowrap;border-radius:10px;background:#e3141e;color:#fff;box-shadow:0 8px 20px #000a}
.pill.y{background:#ffd21f;color:#111}
</style><div class="rays"></div><img class="who"><div class="shade"></div><div class="card"><div></div><p></p></div><div class="big"></div><div class="pill"></div></html>"""
COLOURS = {"red": ("#8e1018", "#33060b", "#ff3a2a"), "blue": ("#1c5fa8", "#0b2549", "#7ec3ff"),
           "green": ("#12703f", "#062c1a", "#7dffb0"), "purple": ("#5a2391", "#210c3a", "#c79bff"),
           "gold": ("#a8720f", "#3b2503", "#ffd27a")}


def cutout(src, out):
    """يشيل الخلفية الخضرا السادة ويرجّع مقاس الشخص. False لو الخلفية مش خضرا فعلًا."""
    import numpy as np
    from PIL import Image
    im = np.asarray(Image.open(src).convert("RGB")).astype(np.int16)
    h, w = im.shape[:2]
    rest = np.maximum(im[..., 0], im[..., 2])
    green = im[..., 1] - rest
    c = max(8, w // 40)
    level = np.median(np.concatenate([green[:c, :c].ravel(), green[:c, -c:].ravel()]))
    if level < 60:
        return False
    alpha = 1 - np.clip((green - 0.18 * level) / (0.42 * level), 0, 1)
    ys, xs = np.where(alpha > 0.5)
    if not 0.08 < len(ys) / (h * w) < 0.85:
        return False
    rgb = im.copy()
    edge = alpha < 1
    # الأخضر اللي بيعكس على حدود الشخص بيتشال، وهدومه من جوه زي ما هي
    for _ in range(3):
        edge[1:] |= edge[:-1].copy(); edge[:-1] |= edge[1:].copy()
        edge[:, 1:] |= edge[:, :-1].copy(); edge[:, :-1] |= edge[:, 1:].copy()
    rgb[..., 1] = np.where(edge, np.minimum(im[..., 1], rest), im[..., 1])
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    Image.fromarray(np.dstack([rgb, alpha * 255]).astype(np.uint8), "RGBA").crop(box).save(out)
    return True


def _pop(cut, inset, t, out):
    page_file = f"{HERE}/thumb_page.html"
    with open(page_file, "w") as f:
        f.write(POP)
    a, b, g = COLOURS.get(t["colour"], COLOURS["red"])
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=CHROMIUM, args=["--no-sandbox", "--allow-file-access-from-files"])
        page = br.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2)
        page.goto(f"file://{page_file}")
        page.evaluate("""async ([cut, inset, t, a, b, g]) => {
          await document.fonts.load('900 80px Cairo', 'س');
          const q = s => document.querySelector(s), st = document.body.style;
          st.setProperty('--a', a); st.setProperty('--b', b); st.setProperty('--g', g);
          // الشخص بيملا الناحية الشمال، والأكتاف ممكن تخرج بره الكادر
          const w = q('.who'); w.src = cut; await w.decode();
          const k = Math.max(690 / w.naturalHeight, Math.min(560 / w.naturalWidth, 900 / w.naturalHeight)), W = w.naturalWidth * k;
          w.style.width = W + 'px'; w.style.left = (W > 640 ? 300 - W / 2 : 10) + 'px'; w.style.top = Math.max(18, 720 - w.naturalHeight * k) + 'px';
          const c = q('.card');
          if (inset) { const i = new Image(); i.src = inset; await i.decode(); c.firstElementChild.style.backgroundImage = `url("${inset}")`; } else c.remove();
          if (inset && t.caption) c.lastElementChild.textContent = t.caption; else if (inset) { c.lastElementChild.remove(); c.classList.add('bare'); }
          const big = q('.big'), y = document.createElement('span'); y.textContent = t.accent; big.append(t.main + (t.accent ? ' ' : ''), y);
          let z = 124; const fit = (e, max, z, low) => { do { e.style.fontSize = z + 'px'; z -= 2 } while (z > low && e.scrollWidth > max); };
          // من غير صورة مايلة الكلمتين بياخدوا سطرين كبار مكانها
          if (!inset) { y.style.display = 'block'; y.style.whiteSpace = 'nowrap'; big.style.whiteSpace = 'nowrap'; z = 170; }
          fit(big, inset ? 690 : 620, z, 60);
          const pill = q('.pill'); if (t.label) { pill.textContent = t.label; if (t.colour !== 'red') pill.classList.add('y'); fit(pill, 680, 42, 24); } else { pill.remove(); big.style.bottom = '40px'; }
          if (inset && t.caption) fit(c.lastElementChild, 536, 38, 22);
        }""", ["file://" + cut, "file://" + inset if inset else "", t, a, b, g])
        page.screenshot(path=out, type="jpeg", quality=95)
        br.close()


def _thumb(image, main, sub, out):
    page_file = f"{HERE}/thumb_page.html"
    with open(page_file, "w") as f:
        f.write(THUMB)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROMIUM, args=["--no-sandbox", "--allow-file-access-from-files"])
        page = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2)
        page.goto(f"file://{page_file}")
        # الخط بيصغر لحد ما الكلام يدخل في ٣ سطور
        page.evaluate("""async ([src, main, sub]) => {
          await document.fonts.load('900 80px Cairo', 'س');
          const img = document.querySelector('img'), t = document.querySelector('b'), e = document.querySelector('em');
          img.src = src; await img.decode(); t.textContent = main; sub ? e.textContent = sub : e.remove();
          let z = 132; do { t.style.fontSize = z + 'px'; z -= 4 } while (z > 56 && (t.offsetHeight > z * 1.3 * 3.4 || t.scrollWidth > 640));
        }""", ["file://" + image, main, sub])
        page.screenshot(path=out, type="jpeg", quality=95)
        b.close()


def thumb(inp, fetch):
    """mode = "thumb": صورة مصغرة 2560x1440 بكتابة عربي، وأقل من ٢ ميجا عشان يوتيوب.
    {cutout_url, main, accent?, label?, caption?, inset_url?, colour?}  الشخص مرسوم على خلفية خضرا سادة
    {image_url, main, sub?}  الشكل القديم: صورة كاملة وعليها كلام"""
    txt = {k: " ".join(str(inp.get(k) or "").split()) for k in ("main", "accent", "label", "caption", "colour", "sub")}
    if not txt["main"]:
        raise ValueError("thumb needs main")
    out, cut = f"{WORK}/thumb.jpg", f"{WORK}/thumb_cut.png"
    src = fetch(inp.get("cutout_url") or inp["image_url"], f"{WORK}/thumb_src")
    pop = bool(inp.get("cutout_url")) and cutout(src, cut)
    inset = fetch(inp["inset_url"], f"{WORK}/thumb_inset") if pop and inp.get("inset_url") else None
    with ThreadPoolExecutor(1) as pool:
        if pop:
            pool.submit(_pop, cut, inset, txt, out).result()
        else:
            pool.submit(_thumb, src, f'{txt["main"]} {txt["accent"]}'.strip(), txt["sub"] or txt["label"], out).result()
    from PIL import Image
    q = 90
    while os.path.getsize(out) > 1_900_000 and q > 60:
        Image.open(out).convert("RGB").save(f"{out}.jpg", quality=q)
        os.replace(f"{out}.jpg", out)
        q -= 6
    return out, {"main": txt["main"], "layout": "cutout" if pop else "full"}
