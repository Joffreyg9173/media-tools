import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
SECRET_KEY = os.environ.get("SECRET_KEY") or APP_PASSWORD
SESSION_DAYS = 30

JOBS_DIR = Path(os.environ.get("JOBS_DIR", "/tmp/media-tools-jobs"))
JOB_TTL_SECONDS = int(os.environ.get("JOB_TTL_SECONDS", "3600"))
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "500"))
MAX_PARALLEL_JOBS = int(os.environ.get("MAX_PARALLEL_JOBS", "2"))

# Render кладёт secret files в /etc/secrets/, локально можно положить рядом с проектом
COOKIES_CANDIDATES = [
    Path(os.environ["COOKIES_PATH"]) if os.environ.get("COOKIES_PATH") else None,
    Path("/etc/secrets/cookies.txt"),
    BASE_DIR / "cookies.txt",
]


def find_cookies() -> Path | None:
    # cookies целиком в переменной окружения (удобно, когда нет Secret Files)
    text = os.environ.get("COOKIES_TXT")
    if text:
        p = JOBS_DIR / "cookies_from_env.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text.replace("\\t", "\t").replace("\\n", "\n") if "\n" not in text else text)
        p.chmod(0o600)
        return p
    for p in COOKIES_CANDIDATES:
        if p and p.is_file():
            return p
    return None
