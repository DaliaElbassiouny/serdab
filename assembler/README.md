# سرداب — عامل المونتاج

RunPod Serverless (CPU) worker لقناة سِرداب.

## الأوضاع

### `assemble` — تركيب الحلقة
```json
{"input": {
  "mode": "assemble",
  "video_url": "https://.../silent.webm",
  "voice_urls": ["https://.../n1.mp3", "..."],
  "music_url": "https://.../score.mp3",
  "upload_url": "https://... (رابط رفع جاهز من n8n)",
  "lead": 2.0,
  "music_gain": 1.0
}}
```
بيوزّع مقاطع التعليق على طول الفيديو، وبيحط الموسيقى **في فترات السكوت بس**.

### `poster` — بوستر الحلقة
```json
{"input": {
  "mode": "poster",
  "face_url": "https://.../face.png",
  "title": "الممرضة نادية",
  "subtitle": "القصة الحقيقية الكاملة",
  "year": "١٩٩٧",
  "upload_url": "https://..."
}}
```

### `clip` — قص مقطع وتعديله
```json
{"input": {
  "mode": "clip",
  "url": "https://www.youtube.com/watch?v=...",
  "start": 12, "end": 18,
  "keep_audio": true,
  "frame": "card",
  "grade": true,
  "zoom": true,
  "source": "اسم القناة",
  "titles": [],
  "upload_url": "https://..."
}}
```
أقصى طول ١٥ ثانية. `frame` يا `card` (إطار على خلفية مطموسة) يا `full`.

### `text` — كتابة متحركة على فيديو جاهز
```json
{"input": {
  "mode": "text",
  "video_url": "https://.../episode.mp4",
  "items": [
    {"type": "title", "t": 0, "dur": 4, "main": "عنوان الفصل", "sub": "الفصل الأول"},
    {"type": "stat",  "t": 9, "dur": 4, "number": "1,500", "main": "وصف الرقم"},
    {"type": "place", "t": 20, "dur": 4, "main": "لشبونة", "sub": "١٩٩٧"},
    {"type": "quote", "t": 30, "dur": 5, "main": "نص الاقتباس", "sub": "صاحبه"}
  ],
  "upload_url": "https://..."
}}
```

## ملاحظات
- لو مفيش `upload_url` بيرجّع الملف base64 (لحد ٩ ميجا بس).
- الفيديو مش بيتعاد ترميزه (`-c:v copy`) فالتركيب سريع وخفيف.

### `style` — شكل عرض وإفكت لأي فيديو (لحد 60 ثانية)
```json
{"input": {"mode": "style", "video_url": "https://...", "look": "polaroid", "enter": "slide",
           "zoom": true, "keep_audio": true, "source": "", "titles": [], "upload_url": "https://..."}}
```
`video_b64` بدل `video_url` للملفات الصغيرة. الأشكال: full, card, cinema, tv, film, polaroid, duotone.
الدخلات: none, fade, flash, slide. نفس القيم شغالة في `clip` (`frame` و `enter`).

### `words` — كلام الفيديو كله بتوقيته، من غير تحميله

```json
{"input": {"mode": "words", "url": "https://www.youtube.com/watch?v=..."}}
```

### `peek` — صورة فيها ٤ لقطات من المقطع لمراجعته قبل القص

```json
{"input": {"mode": "peek", "url": "https://www.youtube.com/watch?v=...", "start": 12, "end": 20}}
```

### `audio` — صوت المقطع mp3 للتفريغ والترجمة
نفس مدخلات `clip` (`url`, `start`, `end`) أو `style` (`video_url` / `video_b64`). سطور الترجمة بترجع
في `titles` بنوع `sub`: `{"type": "sub", "t": 0.4, "dur": 2.1, "main": "..."}`.

### `timeline` — المونتاج النهائي على توقيت التعليق
```json
{"input": {"mode": "timeline", "narration_url": "https://...",
  "scenes": [{"start": 0, "urls": ["https://.../a.webm", "https://.../b.webm"]}, {"start": 6.1, "image_url": "https://..."}],
  "inserts": [{"t": 42.5, "url": "https://.../clip.mp4"}],
  "titles": [{"type": "place", "t": 3, "dur": 4, "main": "ماديرا", "sub": "١٩٨٥"}],
  "music_url": "https://...", "music_gain": 0.35, "upload_url": "https://..."}}
```
كل الأوقات على توقيت التعليق نفسه. التعليق بيقف وقت كل مقطع في `inserts`، والكتابة بتتزق لوحدها.
بيرجّع `qa` (المدة، مستوى الصوت، أماكن السواد والتجمد والسكوت) و `sheet` لوحة ٢٤ صورة base64.

### `thumb` — صورة مصغرة بكتابة عربي
```json
{"input": {"mode": "thumb", "image_url": "https://...", "main": "العنوان", "sub": "سطر صغير"}}
{"input": {"mode": "thumb", "cutout_url": "https://...", "inset_url": "https://...", "main": "مين", "accent": "فتحله؟", "label": "سطر ملوّن", "caption": "تعليق الصورة", "colour": "red"}}
```

- البناء على RunPod: RunPod بيبني من `Dockerfile` اللي في أصل الـ repo. أي مكتبة جديدة تتضاف هناك.
