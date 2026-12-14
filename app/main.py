import asyncio
import re
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import auth, config, jobs, tools


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.JOBS_DIR.mkdir(parents=True, exist_ok=True)
    task = asyncio.create_task(jobs.cleanup_loop())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


# ---------- страницы и вход ----------

@app.get("/")
async def index(request: Request):
    if not auth.is_authed(request):
        return RedirectResponse("/login", status_code=303)
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/login")
async def login_page(request: Request):
    if auth.is_authed(request):
        return RedirectResponse("/", status_code=303)
    return FileResponse(config.STATIC_DIR / "login.html")


@app.post("/api/login")
async def login(request: Request, password: str = Form(...)):
    if not auth.password_ok(password):
        await asyncio.sleep(1)  # притормаживаем перебор
        raise HTTPException(status_code=401, detail="Неверный пароль")
    resp = JSONResponse({"ok": True})
    secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    resp.set_cookie(
        auth.COOKIE_NAME,
        auth.make_token(),
        max_age=config.SESSION_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=secure,
    )
    return resp


@app.post("/api/logout")
async def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth.COOKIE_NAME)
    return resp


@app.get("/healthz")
async def healthz():
    return {"ok": True}


# ---------- инструменты ----------

def _valid_url(url: str) -> bool:
    p = urlparse(url.strip())
    return p.scheme in ("http", "https") and bool(p.netloc)


@app.post("/api/run/{tool}", dependencies=[Depends(auth.require_auth)])
async def run_tool(
    tool: str,
    url: str | None = Form(None),
    mode: str = Form("both"),  # по умолчанию: видео и звук сразу
    file: UploadFile | None = File(None),
):
    spec = tools.TOOLS.get(tool)
    if not spec:
        raise HTTPException(404, "Неизвестный инструмент")

    if spec["kind"] == "url":
        if not url or not _valid_url(url):
            raise HTTPException(400, "Нужна ссылка вида https://…")
        if mode not in tools.MODES:
            raise HTTPException(400, "Неизвестный режим скачивания")
        job = jobs.create_job(tool)
        asyncio.create_task(jobs.run_download(job, url.strip(), mode))
        return job.public()

    if file is None or not file.filename:
        raise HTTPException(400, "Нужен файл")
    if jobs.pending_convert_count() >= jobs.MAX_PENDING_CONVERT:
        raise HTTPException(429, f"В очереди уже {jobs.MAX_PENDING_CONVERT} файлов. Дождись, пока они закончатся.")
    job = jobs.create_job(tool)
    safe = re.sub(r"[^\w.\- ()\[\]]", "_", Path(file.filename).name, flags=re.UNICODE) or "input"
    src = job.dir / safe
    limit = config.MAX_UPLOAD_MB * 1024 * 1024
    size = 0
    with src.open("wb") as fh:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                fh.close()
                src.unlink(missing_ok=True)
                jobs.JOBS.pop(job.id, None)
                raise HTTPException(413, f"Файл больше {config.MAX_UPLOAD_MB} МБ")
            fh.write(chunk)
    runner = jobs.run_heic if tool == "heic" else jobs.run_convert
    asyncio.create_task(runner(job, src))
    return job.public()


def _job_or_404(job_id: str) -> jobs.Job:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Задача не найдена (возможно, истёк срок хранения)")
    return job


@app.get("/api/jobs/{job_id}", dependencies=[Depends(auth.require_auth)])
async def job_status(job_id: str):
    return _job_or_404(job_id).public()


@app.get("/api/jobs/{job_id}/download", dependencies=[Depends(auth.require_auth)])
async def job_download(job_id: str, kind: str | None = None):
    job = _job_or_404(job_id)
    path = job.outputs.get(kind) if kind else job.path
    if job.status != "done" or not path or not path.exists():
        raise HTTPException(409, "Файл ещё не готов")
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")
