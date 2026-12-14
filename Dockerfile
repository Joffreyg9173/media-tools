FROM python:3.12-slim

# ffmpeg для конвертации и склейки, nodejs как JS-рантайм для yt-dlp (YouTube)
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg nodejs ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# deno: JS-рантайм, который yt-dlp включает по умолчанию (nodejs из apt бывает слишком старым)
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY static ./static

ENV PORT=10000
EXPOSE 10000
# YouTube/Instagram часто меняются: при каждом старте подтягиваем свежий yt-dlp (если сеть не ответила, берём установленный)
CMD ["sh", "-c", "timeout 90 pip install --no-cache-dir -U -q 'yt-dlp[default]' || true; uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
