"""
كتابة متحركة احترافية فوق الفيديو.

كل عنصر: {type, t, dur, main, sub?, number?}
  title  عنوان فصل كبير في النص
  stat   رقم بيعدّ، ومعاه وصف (number + main)
  place  مكان وتاريخ أو اسم شخص، تحت
  quote  اقتباس بيظهر كلمة كلمة، و sub اسم صاحبه
  source مصدر المقطع، صغير تحت
  sub    سطر ترجمة، تحت في النص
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
TYPES = {"title", "stat", "place", "quote", "source", "sub", "emoji"}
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
        layer = kind if kind in ("source", "sub", "emoji") else "main"
        if dur < {"sub": 0.4, "emoji": 0.8}.get(kind, 1.2) or t < last.get(layer, 0):
            continue
        last[layer] = t + dur
        out.append({"type": kind, "t": t, "dur": round(dur, 3), "main": main,
                    "sub": str(x.get("sub") or "").strip(),
                    "x": float(x.get("x", 0.85)), "y": float(x.get("y", 0.25)),
                    "number": str(x.get("number") or "").strip()})
    return out


def draw(items):
    """يرسم كل عنصر سلسلة PNG شفافة، ويرجّع ملف concat لكل واحد."""
    lists = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROMIUM,
                              args=["--no-sandbox", "--allow-file-access-from-files"])
        page = b.new_page(viewport={"width": 1280, "height": 720})
        page.goto(f"file://{HERE}/titles.html")
        for k, it in enumerate(items):
            d = f"{WORK}/title{k:02d}"
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d)
            page.evaluate("i => setup(i)", it)
            n = max(1, round(it["dur"] * FPS))
            t_in, t_out = {"sub": (SUB_IN, SUB_OUT), "emoji": (it["dur"], 0)}.get(it["type"], (IN_SECONDS, OUT_SECONDS))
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
    # RunPod بيشغّل الـ handler جوه asyncio، و Playwright المتزامن بيرفض يشتغل هناك
    with ThreadPoolExecutor(1) as pool:
        lists = pool.submit(draw, items).result()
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
            ins += ["-f", "concat", "-safe", "0", "-i", lst]
            fc.append(f"[{k+1}:v]fps={FPS},format=rgba,setpts=PTS-STARTPTS+{t:.3f}/TB[t{k}]")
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


def _thumb(image, main, sub, out):
    page_file = f"{HERE}/thumb_page.html"
    with open(page_file, "w") as f:
        f.write(THUMB)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROMIUM, args=["--no-sandbox", "--allow-file-access-from-files"])
        page = b.new_page(viewport={"width": 1280, "height": 720})
        page.goto(f"file://{page_file}")
        # الخط بيصغر لحد ما الكلام يدخل في ٣ سطور
        page.evaluate("""async ([src, main, sub]) => {
          await document.fonts.load('900 80px Cairo', 'س');
          const img = document.querySelector('img'), t = document.querySelector('b'), e = document.querySelector('em');
          img.src = src; await img.decode(); t.textContent = main; sub ? e.textContent = sub : e.remove();
          let z = 132; do { t.style.fontSize = z + 'px'; z -= 4 } while (z > 56 && (t.offsetHeight > z * 1.3 * 3.4 || t.scrollWidth > 640));
        }""", ["file://" + image, main, sub])
        page.screenshot(path=out, type="jpeg", quality=92)
        b.close()


def thumb(inp, fetch):
    """mode = "thumb": {image_url, main, sub?} صورة مصغرة 1280x720 بكتابة عربي."""
    main = str(inp.get("main") or "").strip()
    if not main:
        raise ValueError("thumb needs main")
    src, out = fetch(inp["image_url"], f"{WORK}/thumb_src"), f"{WORK}/thumb.jpg"
    with ThreadPoolExecutor(1) as pool:
        pool.submit(_thumb, src, main, str(inp.get("sub") or "").strip(), out).result()
    return out, {"main": main}
