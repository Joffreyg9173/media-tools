import asyncio
import logging
import os
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import config, tools

log = logging.getLogger("uvicorn.error")

_PROGRESS_RE = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")
_FFMPEG_DURATION_RE = re.compile(r"Duration:\s+(\d+):(\d+):(\d+(?:\.\d+)?)")
_FFMPEG_TIME_RE = re.compile(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)")

_semaphore: asyncio.Semaphore | None = None
_convert_semaphore: asyncio.Semaphore | None = None
MAX_PENDING_CONVERT = 10


@dataclass
class Job:
    id: str
    tool: str
    status: str = "queued"  # queued | running | done | error
    progress: float = 0.0
    message: str = ""
    filename: str | None = None
    path: Path | None = None
    # готовые файлы: "video" / "audio" для ссылок, "file" для конвертеров
    outputs: dict[str, Path] = field(default_factory=dict)
    no_cookies: bool = False  # на сервере не нашлось cookies.txt
    created: float = field(default_factory=time.time)

    @property
    def dir(self) -> Path:
        return config.JOBS_DIR / self.id

    def public(self) -> dict:
        return {
            "id": self.id,
            "tool": self.tool,
            "status": self.status,
            "progress": round(self.progress, 1),
            "message": self.message,
            "filename": self.filename,
            "files": [{"kind": k, "name": p.name} for k, p in self.outputs.items()],
        }


JOBS: dict[str, Job] = {}


def _sem() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(config.MAX_PARALLEL_JOBS)
    return _semaphore


def _convert_sem() -> asyncio.Semaphore:
    global _convert_semaphore
    if _convert_semaphore is None:
        _convert_semaphore = asyncio.Semaphore(1)
    return _convert_semaphore


def pending_convert_count() -> int:
    return sum(1 for j in JOBS.values() if j.tool in ("convert", "heic") and j.status in ("queued", "running"))


def create_job(tool: str) -> Job:
    job = Job(id=uuid.uuid4().hex, tool=tool)
    (job.dir / "out").mkdir(parents=True, exist_ok=True)
    JOBS[job.id] = job
    return job


def _pick_result(job: Job) -> Path | None:
    files = [p for p in (job.dir / "out").iterdir() if p.is_file()]
    # недокачанные куски yt-dlp не отдаём
    files = [p for p in files if p.suffix not in (".part", ".ytdl", ".temp")]
    return max(files, key=lambda p: p.stat().st_size) if files else None


async def _run(job: Job, cmd: list[str], on_line) -> tuple[int, list[str]]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        cwd=job.dir,
    )
    tail: list[str] = []
    buf = b""
    assert proc.stdout
    while True:
        chunk = await proc.stdout.read(4096)
        if not chunk:
            break
        buf += chunk
        parts = re.split(rb"[\r\n]", buf)
        buf = parts.pop()
        for raw in parts:
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            tail.append(line)
            tail[:] = tail[-15:]
            on_line(line)
    return await proc.wait(), tail


_ERRORS_RU = [
    (("HTTP Error 403", "Failed to extract any player response"), "YouTube отказал серверу в доступе (403). Обычно помогают свежие cookies; если нет, YouTube блокирует IP сервера."),
    (("not a bot",), "YouTube просит подтвердить, что это не бот. Обычно помогает повторить через минуту или обновить cookies."),
    (("HTTP Error 404",), "Страница не найдена (404). Проверь ссылку."),
    (("HTTP Error 403",), "Доступ запрещён (403)."),
    (("cookies are no longer valid", "cookies provided", "Cookies file", "cookies.txt"), "Cookies не подошли или устарели. Экспортируй их заново и обнови cookies.txt на Render."),
    (("Private video", "login required", "rate-limit reached", "empty media response", "Requested content is not available"), "Нужен вход: cookies устарели или контент закрыт."),
    (("cannot identify image file", "not a valid HEIF", "Invalid input"), "Не удалось прочитать файл: это не HEIC-изображение."),
    (("No video could be found", "no video"), "Видео не найдено: либо его нет в посте, либо нужен вход (добавь cookies)."),
    (("Video unavailable", "is not available"), "Видео недоступно."),
    (("Unsupported URL",), "Эта ссылка не поддерживается."),
    (("Unable to download webpage", "Name or service not known", "Temporary failure"), "Не удалось открыть страницу. Проверь ссылку и подключение."),
    (("Invalid data found", "does not contain any stream", "Output file does not contain"), "Не удалось прочитать файл: это не видео и не аудио."),
    (("Requested format is not available",), "Нужный формат видео недоступен."),
]


def _friendly_error(tail: list[str]) -> str:
    errors = [l for l in tail if l.startswith("ERROR") or "Error" in l or "Invalid data" in l]
    text = errors[-1] if errors else (tail[-1] if tail else "")
    for keys, ru in _ERRORS_RU:
        if any(k.lower() in text.lower() for k in keys):
            return ru
    return ("Ошибка: " + text[:300]) if text else "Неизвестная ошибка"





def _live_cookies_path() -> Path:
    return config.JOBS_DIR / "cookies_live.txt"


def _prepare_cookies(job: Job) -> str | None:
    """Копия cookies для задачи. Берём последнюю обновлённую версию, иначе исходный файл."""
    live = _live_cookies_path()
    src = live if live.is_file() and live.stat().st_size > 0 else config.find_cookies()
    if not src:
        return None
    dst = job.dir / "cookies.txt"
    shutil.copyfile(src, dst)  # secret file только для чтения, а yt-dlp дописывает свежие значения
    return str(dst)


def _save_live_cookies(cookies: str | None) -> None:
    """YouTube и Instagram ротируют cookies при использовании: сохраняем обновлённые для следующих задач."""
    if not cookies:
        return
    p = Path(cookies)
    try:
        if p.is_file() and p.stat().st_size > 0 and p.read_text(errors="ignore").lstrip().startswith("# "):
            tmp = _live_cookies_path().with_suffix(".tmp")
            shutil.copyfile(p, tmp)
            os.replace(tmp, _live_cookies_path())
    except OSError:
        pass


_COMMANDS = {
    "youtube": tools.youtube_cmd,
    "instagram": tools.instagram_cmd,
    "twitter": tools.twitter_cmd,
}


async def run_download(job: Job, url: str, mode: str = "video") -> None:
    """mode: video | audio | both. В режиме both видео скачивается один раз, MP3 достаётся из него."""
    async with _sem():
        job.status = "running"
        job.message = "Скачиваю…"

        cookies = _prepare_cookies(job)
        job.no_cookies = cookies is None
        log.info("job %s (%s, %s): cookies %s", job.id[:8], job.tool, mode, "used" if cookies else "NOT FOUND")
        cmd = _COMMANDS[job.tool](url, str(job.dir / "out"), cookies, audio=(mode == "audio"))
        scale = 0.9 if mode == "both" else 1.0  # остаток шкалы оставляем на извлечение звука

        def on_line(line: str) -> None:
            m = _PROGRESS_RE.search(line)
            if m:
                job.progress = float(m.group(1)) * scale
            elif "[Merger]" in line:
                job.message = "Склеиваю дорожки…"
                job.progress = 100.0 * scale
            elif "[ExtractAudio]" in line:
                job.message = "Конвертирую в MP3…"
                job.progress = 100.0

        try:
            code, tail = await _run(job, cmd, on_line)
        finally:
            if cookies:
                _save_live_cookies(cookies)
                Path(cookies).unlink(missing_ok=True)

        result = _pick_result(job) if code == 0 else None
        if not result:
            return _fail(job, code, tail)

        if mode == "audio":
            return _succeed(job, {"audio": result})
        if mode == "video":
            return _succeed(job, {"video": result})

        # both: звук из уже скачанного видео, второй раз из сети не качаем
        job.message = "Извлекаю звук…"
        job.progress = 95.0
        audio_dir = job.dir / "audio"
        audio_dir.mkdir(exist_ok=True)
        mp3 = audio_dir / (result.stem + ".mp3")
        code2, tail2 = await _run(job, tools.convert_cmd(str(result), str(mp3)), lambda _l: None)
        if code2 == 0 and mp3.is_file() and mp3.stat().st_size > 0:
            _succeed(job, {"video": result, "audio": mp3})
        else:
            log.warning("job %s: audio extraction failed: %s", job.id[:8], " | ".join(tail2[-4:]))
            _succeed(job, {"video": result})
            job.message = "Видео готово, а звук достать не удалось"


async def run_convert(job: Job, src: Path) -> None:
    job.message = "В очереди"
    async with _convert_sem():
        job.status = "running"
        job.message = "Конвертирую"
        dst = job.dir / "out" / (src.stem + ".mp3")

        total = 0.0

        def on_line(line: str) -> None:
            nonlocal total
            m = _FFMPEG_DURATION_RE.search(line)
            if m:
                h, mi, s = m.groups()
                total = int(h) * 3600 + int(mi) * 60 + float(s)
            m = _FFMPEG_TIME_RE.search(line)
            if m and total:
                h, mi, s = m.groups()
                job.progress = min(99.0, (int(h) * 3600 + int(mi) * 60 + float(s)) / total * 100)

        code, tail = await _run(job, tools.convert_cmd(str(src), str(dst)), on_line)
        src.unlink(missing_ok=True)
        _finish(job, code, tail)


def _heic_to_jpg(src: Path, dst: Path) -> None:
    """Та же логика, что в heic_to_jpg.py: RGB, качество 95, EXIF сохраняется."""
    from PIL import Image
    from pillow_heif import register_heif_opener

    register_heif_opener()
    try:
        with Image.open(src) as img:
            exif = img.info.get("exif")
            rgb = img.convert("RGB")
            args = {"quality": 95}
            if exif:
                args["exif"] = exif
            rgb.save(dst, "JPEG", **args)
    except Exception:
        dst.unlink(missing_ok=True)
        raise


async def run_heic(job: Job, src: Path) -> None:
    job.message = "В очереди"
    async with _convert_sem():
        job.status = "running"
        job.message = "Конвертирую"
        job.progress = 30.0
        dst = job.dir / "out" / (src.stem + ".jpg")
        try:
            await asyncio.to_thread(_heic_to_jpg, src, dst)
            code, tail = 0, []
        except Exception as exc:
            code, tail = 1, [f"ERROR {exc}"]
        finally:
            src.unlink(missing_ok=True)
        _finish(job, code, tail)


def _succeed(job: Job, outputs: dict[str, Path]) -> None:
    job.outputs = outputs
    first = next(iter(outputs.values()))
    job.path = first
    job.filename = first.name
    job.progress = 100.0
    job.message = "Готово"
    job.status = "done"


_NEEDS_LOGIN_HINTS = ("HTTP Error 403", "Failed to extract any player response", "not a bot", "No video could be found", "login required")


def _fail(job: Job, code: int, tail: list[str]) -> None:
    job.status = "error"
    job.message = _friendly_error(tail)
    text = " ".join(tail)
    if job.no_cookies and any(h.lower() in text.lower() for h in _NEEDS_LOGIN_HINTS):
        job.message = "На сервере нет cookies, поэтому сайт не пускает. Добавь файл cookies.txt: Render → media-tools → Environment → Secret Files."
    # в логи Render: чтобы видеть настоящую причину, а не только русский текст
    log.warning("job %s (%s) failed, code=%s: %s", job.id[:8], job.tool, code, " | ".join(tail[-6:]))


def _finish(job: Job, code: int, tail: list[str]) -> None:
    result = _pick_result(job) if code == 0 else None
    if result:
        _succeed(job, {"file": result})
    else:
        _fail(job, code, tail)


def get(job_id: str) -> Job | None:
    return JOBS.get(job_id)


async def cleanup_loop() -> None:
    while True:
        await asyncio.sleep(300)
        cutoff = time.time() - config.JOB_TTL_SECONDS
        for job_id, job in list(JOBS.items()):
            if job.created < cutoff and job.status in ("done", "error"):
                shutil.rmtree(job.dir, ignore_errors=True)
                JOBS.pop(job_id, None)
