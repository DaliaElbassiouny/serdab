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

## ملاحظات
- لو مفيش `upload_url` بيرجّع الملف base64 (لحد ٩ ميجا بس).
- الفيديو مش بيتعاد ترميزه (`-c:v copy`) فالتركيب سريع وخفيف.

- البناء على RunPod: Build Context = `assembler` و Dockerfile Path = `assembler/Dockerfile`.
