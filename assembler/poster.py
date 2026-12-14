#!/usr/bin/env python3
"""
poster.py — بوستر سرداب
الاستخدام:
    python3 poster.py <face.png> "<العنوان>" "<السطر التحت>" "<السنة>" <out.jpg>
مثال:
    python3 poster.py face.png "الممرضة نادية" "القصة الحقيقية الكاملة" "١٩٩٧" thumb.jpg

face.png : أي صورة. لو فيها شفافية (PNG مقصوص) بتتستخدم زي ما هي،
           لو مش مقصوصة السكريبت بيقص الخلفية لوحده.
"""
import sys, random, numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter

FACE  = sys.argv[1] if len(sys.argv)>1 else 'nadia.png'
TITLE = sys.argv[2] if len(sys.argv)>2 else 'الممرضة نادية'
SUB   = sys.argv[3] if len(sys.argv)>3 else 'القصة الحقيقية الكاملة'
YEAR  = sys.argv[4] if len(sys.argv)>4 else '١٩٩٧'
OUT   = sys.argv[5] if len(sys.argv)>5 else 'thumb.jpg'

W,H = 1280,720
random.seed(7); np.random.seed(7)
yy,xx = np.mgrid[0:H,0:W].astype(np.float32)

# ---------- 1. الوش: استخدم الشفافية لو موجودة، وإلا اقص الخلفية ----------
im = Image.open(FACE)
if im.mode == 'RGBA' and np.array(im)[...,3].min() < 250:
    cut = im
else:
    src = cv2.cvtColor(np.array(im.convert('RGB')), cv2.COLOR_RGB2BGR)
    h0,w0 = src.shape[:2]
    sw,sh_ = 360, int(360*h0/w0)
    small = cv2.resize(src,(sw,sh_))
    mask = np.zeros(small.shape[:2],np.uint8)
    rect = (int(sw*.08), int(sh_*.03), int(sw*.84), int(sh_*.95))
    cv2.grabCut(small,mask,rect,np.zeros((1,65),np.float64),np.zeros((1,65),np.float64),
                5,cv2.GC_INIT_WITH_RECT)
    m = np.where((mask==2)|(mask==0),0,255).astype('uint8')
    m = cv2.GaussianBlur(cv2.resize(m,(w0,h0),interpolation=cv2.INTER_LINEAR),(9,9),0)
    cut = im.convert('RGBA'); cut.putalpha(Image.fromarray(m))

# ---------- 2. الخلفية ----------
cx,cy = W*0.42, H*0.70
d = np.sqrt((xx-cx)**2 + ((yy-cy)*1.25)**2)
glow = np.clip(1 - d/(W*0.62), 0, 1)**2.1
bg = np.stack([14+200*glow, 13+58*glow, 18+26*glow], -1).astype(np.float32)
for i in range(7):
    x0 = int(W*(0.05+0.14*i)); w = random.randint(26,60)
    bg[:, x0:x0+w] += np.linspace(34,0,H)[:,None,None]*0.55
for _ in range(190):
    x,y = random.randint(0,W-1), random.randint(int(H*0.25),H-1)
    r = random.choice([1,1,1,2,2,3]); b = random.uniform(.45,1.0)
    cv2.circle(bg,(x,y),r,(255*b,150*b,60*b),-1)
bg = cv2.GaussianBlur(bg,(0,0),0.7)
for _ in range(60):
    cv2.circle(bg,(random.randint(0,W-1),random.randint(int(H*0.3),H-1)),1,(255,210,150),-1)
img = Image.fromarray(np.clip(bg,0,255).astype(np.uint8)).convert('RGBA')

# ---------- 3. تركيب الوش ----------
th = H; tw = int(cut.width*th/cut.height)
sub_i = cut.resize((tw,th), Image.LANCZOS)
px, py = int(W*0.60), 10
sh = Image.new('RGBA',(W,H),(0,0,0,0))
sh.paste(Image.new('RGBA',sub_i.size,(0,0,0,185)), (px+10,py+12), sub_i)
img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(18)))
a = np.array(sub_i).astype(np.float32); a[...,0]*=1.10; a[...,1]*=0.95; a[...,2]*=0.88
sub_i = Image.fromarray(np.clip(a,0,255).astype(np.uint8))
img.paste(sub_i,(px,py),sub_i)

ov = np.zeros((H,W,4),np.uint8)
ov[...,3] = (np.clip((yy-H*0.42)/(H*0.58),0,1)**1.4*225).astype(np.uint8)
img = Image.alpha_composite(img, Image.fromarray(ov))
vg = np.zeros((H,W,4),np.uint8)
dd = np.sqrt(((xx-W/2)/(W/2))**2+((yy-H/2)/(H/2))**2)
vg[...,3] = (np.clip((dd-0.62)/0.75,0,1)*205).astype(np.uint8)
img = Image.alpha_composite(img, Image.fromarray(vg))

# ---------- 4. الكتابة ----------
def font(sz,w='Black'):
    ft = ImageFont.truetype('Cairo.ttf',sz)
    try: ft.set_variation_by_name(w)
    except Exception: pass
    return ft

def fit(txt, start, maxw, weight='Black'):
    s = start
    while s > 40:
        f = font(s,weight)
        if ImageDraw.Draw(img).textlength(txt,font=f,direction='rtl',language='ar') <= maxw: return f
        s -= 4
    return font(40,weight)

ft = fit(TITLE, 132, W-110)
lay = Image.new('RGBA',(W,H),(0,0,0,0))
ImageDraw.Draw(lay).text((W//2,H-150),TITLE,font=ft,fill=(0,0,0,255),anchor='mm',
        stroke_width=15,stroke_fill=(0,0,0,255),direction='rtl',language='ar')
img.alpha_composite(lay)
mk = Image.new('L',(W,H),0)
ImageDraw.Draw(mk).text((W//2,H-150),TITLE,font=ft,fill=255,anchor='mm',
        direction='rtl',language='ar')
t = yy/H
grad = np.stack([np.full_like(t,255), 200-70*t, 70-45*t], -1)
img.paste(Image.fromarray(np.clip(grad,0,255).astype(np.uint8)).convert('RGBA'),(0,0),mk)

rb = Image.new('RGBA',(W,H),(0,0,0,0))
fs = fit(SUB, 44, 600, 'Bold')
sw_ = ImageDraw.Draw(img).textlength(SUB,font=fs,direction='rtl',language='ar')
ImageDraw.Draw(rb).rounded_rectangle(
    [W//2-sw_/2-40,H-84,W//2+sw_/2+40,H-18],14,fill=(176,18,18,246))
img.alpha_composite(rb)
dr = ImageDraw.Draw(img)
dr.text((W//2,H-52),SUB,font=fs,fill=(255,255,255,255),anchor='mm',direction='rtl',language='ar')
if YEAR:
    dr.text((96,62),YEAR,font=font(66),fill=(255,214,120,255),anchor='lm',
            stroke_width=7,stroke_fill=(0,0,0,255),direction='rtl',language='ar')
dr.text((W-60,62),'سِرداب',font=font(50,'Bold'),fill=(236,226,210,235),anchor='rm',
        stroke_width=6,stroke_fill=(0,0,0,220),direction='rtl',language='ar')

img.convert('RGB').save(OUT,quality=92)
print('saved', OUT, Image.open(OUT).size)
