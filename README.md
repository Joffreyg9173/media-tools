# media-tools

Личный сайт: скачать видео с YouTube / Instagram (yt-dlp) и конвертировать видео или аудио в MP3 (ffmpeg). Вход по паролю.

## Деплой на Render (бесплатно)

1. Render → New → Blueprint → выбрать этот репозиторий. Задать `APP_PASSWORD`.
2. Сервис → Environment → Secret Files → добавить файл `cookies.txt` (содержимое: `cookies.trimmed.txt`).
3. Открыть выданный адрес `https://….onrender.com`.

Бесплатный сервис засыпает через 15 минут без запросов, первый заход после сна занимает около минуты.

## Cookies

`cookies.txt` в репозиторий не попадает (`.gitignore`). Урезать до YouTube и Instagram:

    python scripts/trim_cookies.py cookies.txt cookies.trimmed.txt

## Локальный запуск

    pip install -r requirements.txt
    APP_PASSWORD=секрет uvicorn app.main:app --port 8000

Нужны `ffmpeg` и `node` в PATH. Cookies берутся из `COOKIES_PATH`, `/etc/secrets/cookies.txt` или `./cookies.txt`.
