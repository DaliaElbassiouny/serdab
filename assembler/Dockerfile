FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg curl ca-certificates chromium \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir runpod requests pillow opencv-python-headless numpy \
      "yt-dlp[default]" deno playwright

WORKDIR /app
RUN curl -sL -o /app/Cairo.ttf \
    "https://raw.githubusercontent.com/google/fonts/main/ofl/cairo/Cairo%5Bslnt,wght%5D.ttf" \
 && python -c "from PIL import ImageFont; ImageFont.truetype('/app/Cairo.ttf', 40)"

COPY handler.py poster.py arabic.py commons.py clip.py titles.py titles.html /app/
CMD ["python", "-u", "handler.py"]
