"""Команды инструментов. Параметры yt-dlp и ffmpeg взяты из исходных скриптов
(downyut.py, downinsta.py, conv_vid.py)."""

import os

TOOLS = {
    "youtube": {"kind": "url"},
    "instagram": {"kind": "url"},
    "twitter": {"kind": "url"},
    "convert": {"kind": "file"},
    "heic": {"kind": "file"},
}

# что скачивать по ссылке: только видео, только звук (MP3) или оба файла сразу
MODES = ("video", "audio", "both")

OUTPUT_TEMPLATE = "%(title).150B [%(id)s].%(ext)s"

_YTDLP_COMMON = [
    "yt-dlp",
    "--newline",
    "--js-runtimes", "deno",
    "--js-runtimes", "node",
    "--remote-components", "ejs:github",
    "--socket-timeout", "30",
    "--retries", "50",
    "--fragment-retries", "50",
]

_AUDIO_ARGS = ["-x", "--audio-format", "mp3", "--audio-quality", "0"]


def youtube_cmd(url: str, out_dir: str, cookies: str | None, audio: bool = False) -> list[str]:
    cmd = _YTDLP_COMMON + ["--no-playlist"]
    # YouTube блокирует IP дата-центров (Render): при наличии прокси ходим через него
    proxy = os.environ.get("YOUTUBE_PROXY")
    if proxy:
        cmd += ["--proxy", proxy]
    if audio:
        cmd += ["-f", "bestaudio/best"] + _AUDIO_ARGS
    else:
        cmd += ["-f", "bv*[vcodec^=avc1]+ba[ext=m4a]/b[ext=mp4]", "--merge-output-format", "mp4"]
    if cookies:
        cmd += ["--cookies", cookies]
    return cmd + ["-o", f"{out_dir}/{OUTPUT_TEMPLATE}", url]


def instagram_cmd(url: str, out_dir: str, cookies: str | None, audio: bool = False) -> list[str]:
    cmd = list(_YTDLP_COMMON)
    if audio:
        cmd += _AUDIO_ARGS
    if cookies:
        cmd += ["--cookies", cookies]
    return cmd + ["-o", f"{out_dir}/{OUTPUT_TEMPLATE}", url]


def convert_cmd(src: str, dst: str) -> list[str]:
    return [
        "ffmpeg", "-y", "-i", src,
        "-vn", "-acodec", "libmp3lame", "-q:a", "2",
        dst,
    ]


def twitter_cmd(url: str, out_dir: str, cookies: str | None, audio: bool = False) -> list[str]:
    """Как в twit.py: bestvideo+bestaudio/best, mp4, 8 фрагментов параллельно."""
    cmd = list(_YTDLP_COMMON)
    if audio:
        cmd += ["-f", "bestaudio/best"] + _AUDIO_ARGS
    else:
        cmd += ["-f", "bestvideo+bestaudio/best", "--merge-output-format", "mp4", "-N", "8"]
    if cookies:
        cmd += ["--cookies", cookies]
    return cmd + ["-o", f"{out_dir}/%(uploader)s_%(id)s.%(ext)s", url]
