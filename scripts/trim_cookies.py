"""Оставляет в cookies.txt только домены YouTube/Google/Instagram/X.
Использование: python scripts/trim_cookies.py cookies.txt cookies.trimmed.txt
"""
import sys

# поддомены разрешён только у youtube/instagram; у google берём только базовые домены входа
KEEP_SUB = ("youtube.com", "instagram.com", "x.com", "twitter.com")
KEEP_EXACT = ("google.com", "accounts.google.com")

src, dst = sys.argv[1], sys.argv[2]
out = []
for line in open(src, encoding="utf-8", errors="replace"):
    raw = line.rstrip("\n")
    if raw.startswith("# Netscape") or raw.startswith("# HTTP Cookie"):
        out.append(raw)
        continue
    domain = raw.lstrip("#").split("\t")[0].removeprefix("HttpOnly_").lstrip(".")
    if domain in KEEP_EXACT or any(domain == d or domain.endswith("." + d) for d in KEEP_SUB):
        out.append(raw)
open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
print(f"{len(out)} строк -> {dst}")
