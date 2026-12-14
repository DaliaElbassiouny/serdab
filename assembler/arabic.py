"""
سرداب — رسم الكتابة العربية والإطارات الأرشيفية
العربي بيترسم صورة بـPIL (مع raqm) عشان يطلع متوصّل ومن اليمين للشمال.
"""
import os, numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

FONT = os.environ.get("SERDAB_FONT", "/app/Cairo.ttf")
W, H = 1280, 720
WHITE = (255, 255, 255, 255)
ACCENT = (245, 166, 35, 255)     # برتقالي الكلمة المفتاح
STROKE = (0, 0, 0, 255)


def _font(size, weight="Black"):
    f = ImageFont.truetype(FONT, size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f


def _fit(draw, txt, start, maxw, weight="Black"):
    s = start
    while s > 26:
        f = _font(s, weight)
        if draw.textlength(txt, font=f, direction="rtl", language="ar") <= maxw:
            return f
        s -= 3
    return _font(26, weight)


def caption_png(path, main, accent=None, size=74, y=None, w=W, h=H):
    """سطر رئيسي (أبيض) وسطر مفتاح اختياري فوقه (برتقالي)."""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cy = y if y is not None else int(h * 0.80)

    if accent:
        fa = _fit(d, accent, int(size * 0.75), int(w * 0.86), "Bold")
        d.text((w // 2, cy - int(size * 0.95)), accent, font=fa, fill=ACCENT,
               anchor="mm", stroke_width=max(4, size // 14), stroke_fill=STROKE,
               direction="rtl", language="ar")

    fm = _fit(d, main, size, int(w * 0.90))
    d.text((w // 2, cy), main, font=fm, fill=WHITE, anchor="mm",
           stroke_width=max(5, size // 11), stroke_fill=STROKE,
           direction="rtl", language="ar")

    img.save(path)
    return path


def archive_card(src_path, out_path, main=None, accent=None,
                 credit=None, w=W, h=H):
    """صورة حقيقية في إطار على خلفية سودا — عشان تتفرق عن مشاهد الـAI."""
    photo = Image.open(src_path).convert("RGB")

    # خلفية: نسخة مكبّرة ومطموسة ومعتّمة من الصورة نفسها
    bg = photo.resize((w, h), Image.LANCZOS)
    bg = Image.fromarray(cv2.GaussianBlur(np.array(bg), (0, 0), 24))
    bg = Image.fromarray((np.array(bg).astype(np.float32) * 0.22).astype(np.uint8))
    canvas = bg.convert("RGBA")

    # الصورة في النص بإطار فاتح
    box_h = int(h * 0.56)
    box_w = int(photo.width * box_h / photo.height)
    if box_w > int(w * 0.72):
        box_w = int(w * 0.72)
        box_h = int(photo.height * box_w / photo.width)
    inner = photo.resize((box_w, box_h), Image.LANCZOS)

    pad = 10
    frame = Image.new("RGB", (box_w + pad * 2, box_h + pad * 2), (238, 232, 220))
    frame.paste(inner, (pad, pad))

    fx = (w - frame.width) // 2
    fy = int(h * 0.09)
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow.paste(Image.new("RGBA", frame.size, (0, 0, 0, 190)), (fx + 8, fy + 12))
    canvas = Image.alpha_composite(
        canvas, Image.fromarray(cv2.GaussianBlur(np.array(shadow), (0, 0), 14)))
    canvas.paste(frame.convert("RGBA"), (fx, fy))

    d = ImageDraw.Draw(canvas)
    if main:
        cy = fy + frame.height + int(h * 0.11)
        if accent:
            fa = _fit(d, accent, 50, int(w * 0.8), "Bold")
            d.text((w // 2, cy - 58), accent, font=fa, fill=ACCENT, anchor="mm",
                   stroke_width=5, stroke_fill=STROKE, direction="rtl", language="ar")
        fm = _fit(d, main, 66, int(w * 0.86))
        d.text((w // 2, cy), main, font=fm, fill=WHITE, anchor="mm",
               stroke_width=6, stroke_fill=STROKE, direction="rtl", language="ar")

    if credit:
        fc = _font(20, "Regular")
        d.text((w - 24, h - 20), credit, font=fc, fill=(205, 200, 192, 225),
               anchor="rs", direction="rtl", language="ar")

    canvas.convert("RGB").save(out_path, quality=92)
    return out_path
