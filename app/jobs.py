import asyncio
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import config, tools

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
    return sum(1 for j in JOBS.values() if j.tool == "convert" and j.status in ("queued", "running"))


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
    (("confirm you", "not a bot"), "YouTube просит подтвердить, что это не бот: cookies устарели или IP сервера заблокирован."),
    (("HTTP Error 404",), "Страница не найдена (404). Проверь ссылку."),
    (("HTTP Error 403",), "Доступ запрещён (403)."),
    (("Private video", "login required", "rate-limit reached", "empty media response", "Requested content is not available"), "Нужен вход: cookies устарели или контент закрыт."),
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


async def run_download(job: Job, url: str) -> None:
    async with _sem():
        job.status = "running"
        job.message = "Скачиваю…"

        cookies_src = config.find_cookies()
        cookies = None
        if cookies_src:
            # yt-dlp дописывает файл cookies, а secret file только для чтения
            cookies = str(job.dir / "cookies.txt")
            shutil.copyfile(cookies_src, cookies)

        out_dir = str(job.dir / "out")
        if job.tool == "youtube":
            cmd = tools.youtube_cmd(url, out_dir, cookies)
        else:
            cmd = tools.instagram_cmd(url, out_dir, cookies)

        def on_line(line: str) -> None:
            m = _PROGRESS_RE.search(line)
            if m:
                job.progress = float(m.group(1))
            elif "[Merger]" in line or "[ExtractAudio]" in line:
                job.message = "Склеиваю дорожки…"
                job.progress = 100.0

        try:
            code, tail = await _run(job, cmd, on_line)
        finally:
            if cookies:
                Path(cookies).unlink(missing_ok=True)

        _finish(job, code, tail)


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


def _finish(job: Job, code: int, tail: list[str]) -> None:
    result = _pick_result(job) if code == 0 else None
    if result:
        job.path = result
        job.filename = result.name
        job.progress = 100.0
        job.message = "Готово"
        job.status = "done"
    else:
        job.status = "error"
        job.message = _friendly_error(tail)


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
