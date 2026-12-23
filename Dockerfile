# سرداب — عامل المونتاج (RunPod Serverless CPU)
# الكود نفسه في مجلد assembler/
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg curl ca-certificates chromium fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir runpod requests pillow opencv-python-headless numpy \
      "yt-dlp[default]" deno playwright

WORKDIR /app
RUN curl -sL -o /app/Cairo.ttf \
    "https://raw.githubusercontent.com/google/fonts/main/ofl/cairo/Cairo%5Bslnt,wght%5D.ttf" \
 && python -c "from PIL import ImageFont; ImageFont.truetype('/app/Cairo.ttf', 40)"

COPY assembler/*.py assembler/titles.html assembler/next_card.mp4 /app/
# لو في ملف ناقص البناء يقع هنا، مش العامل وهو شغال
RUN python -c "import arabic, commons, clip, looks, titles, timeline, episode" && chromium --version
CMD ["python", "-u", "handler.py"]
