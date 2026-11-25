"""Команды инструментов. Параметры yt-dlp и ffmpeg взяты из исходных скриптов
(downyut.py, downinsta.py, conv_vid.py)."""

TOOLS = {
    "youtube": {"kind": "url"},
    "instagram": {"kind": "url"},
    "convert": {"kind": "file"},
}

OUTPUT_TEMPLATE = "%(title).150B [%(id)s].%(ext)s"

_YTDLP_COMMON = [
    "yt-dlp",
    "--newline",
    "--js-runtimes", "node",
    "--remote-components", "ejs:github",
    "--socket-timeout", "30",
    "--retries", "50",
    "--fragment-retries", "50",
]


def youtube_cmd(url: str, out_dir: str, cookies: str | None) -> list[str]:
    cmd = _YTDLP_COMMON + [
        "--no-playlist",
        "-f", "bv*[vcodec^=avc1]+ba[ext=m4a]/b[ext=mp4]",
        "--merge-output-format", "mp4",
    ]
    if cookies:
        cmd += ["--cookies", cookies]
    return cmd + ["-o", f"{out_dir}/{OUTPUT_TEMPLATE}", url]


def instagram_cmd(url: str, out_dir: str, cookies: str | None) -> list[str]:
    cmd = list(_YTDLP_COMMON)
    if cookies:
        cmd += ["--cookies", cookies]
    return cmd + ["-o", f"{out_dir}/{OUTPUT_TEMPLATE}", url]


def convert_cmd(src: str, dst: str) -> list[str]:
    return [
        "ffmpeg", "-y", "-i", src,
        "-vn", "-acodec", "libmp3lame", "-q:a", "2",
        dst,
    ]
