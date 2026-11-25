const TOOLS = {
  youtube: {
    title: "Скачать с YouTube",
    hint: "Видео в MP4 (H.264 + AAC). Плейлисты не скачиваются, только одно видео.",
    kind: "url",
    label: "Скачать видео",
  },
  instagram: {
    title: "Скачать из Instagram",
    hint: "Рилсы и посты по ссылке, с твоими cookies.",
    kind: "url",
    label: "Скачать видео",
  },
  convert: {
    title: "Конвертировать в MP3",
    hint: "Загрузи видео или аудио, получишь MP3 (VBR, качество 2).",
    kind: "file",
    label: "Конвертировать",
  },
};

const $ = (id) => document.getElementById(id);
let current = "youtube";
let busy = false;

function selectTool(name) {
  current = name;
  const t = TOOLS[name];
  document.querySelectorAll(".tool").forEach((b) =>
    b.classList.toggle("active", b.dataset.tool === name)
  );
  $("title").textContent = t.title;
  $("hint").textContent = t.hint;
  $("run-label").textContent = t.label;
  $("url-box").classList.toggle("hidden", t.kind !== "url");
  $("file-box").classList.toggle("hidden", t.kind !== "file");
  reset();
}

function reset() {
  busy = false;
  $("run").disabled = false;
  $("run").classList.remove("hidden");
  $("progress").classList.add("hidden");
  $("result").classList.add("hidden");
  $("status").className = "status";
  $("bar").style.width = "0";
}

function setProgress(pct, text, isErr = false) {
  $("progress").classList.remove("hidden");
  $("bar").style.width = Math.max(0, Math.min(100, pct)) + "%";
  $("status").textContent = text || "";
  $("status").className = "status" + (isErr ? " err" : "");
}

function fail(text) {
  busy = false;
  $("run").disabled = false;
  setProgress(0, text, true);
}

async function poll(id) {
  for (;;) {
    await new Promise((r) => setTimeout(r, 1000));
    let r;
    try {
      r = await fetch("/api/jobs/" + id);
    } catch {
      continue; // временная потеря сети, пробуем снова
    }
    if (r.status === 401) { location.href = "/login"; return; }
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      return fail(d.detail || "Ошибка");
    }
    const j = await r.json();
    if (j.status === "error") return fail(j.message);
    if (j.status === "done") return done(j);
    setProgress(j.progress, j.message + (j.progress ? ` ${Math.round(j.progress)}%` : ""));
  }
}

function done(j) {
  busy = false;
  $("run").classList.add("hidden");
  $("progress").classList.add("hidden");
  $("fname").textContent = j.filename;
  $("download").href = `/api/jobs/${j.id}/download`;
  $("download").setAttribute("download", j.filename);
  $("result").classList.remove("hidden");
}

function submit() {
  if (busy) return;
  const t = TOOLS[current];
  const body = new FormData();
  if (t.kind === "url") {
    const url = $("url").value.trim();
    if (!url) return fail("Вставь ссылку");
    body.append("url", url);
  } else {
    const f = $("file").files[0];
    if (!f) return fail("Выбери файл");
    body.append("file", f);
  }

  busy = true;
  $("run").disabled = true;
  setProgress(0, t.kind === "file" ? "Загружаю файл…" : "Запускаю…");

  // XHR вместо fetch, чтобы видеть прогресс загрузки файла
  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/run/" + current);
  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable && t.kind === "file") {
      setProgress((e.loaded / e.total) * 100, `Загружаю файл… ${Math.round((e.loaded / e.total) * 100)}%`);
    }
  };
  xhr.onerror = () => fail("Нет связи с сервером");
  xhr.onload = () => {
    let d = {};
    try { d = JSON.parse(xhr.responseText); } catch {}
    if (xhr.status === 401) { location.href = "/login"; return; }
    if (xhr.status !== 200) return fail(d.detail || "Ошибка " + xhr.status);
    setProgress(0, "В очереди…");
    poll(d.id);
  };
  xhr.send(body);
}

document.querySelectorAll(".tool").forEach((b) =>
  b.addEventListener("click", () => !busy && selectTool(b.dataset.tool))
);
$("run").addEventListener("click", submit);
$("url").addEventListener("keydown", (e) => e.key === "Enter" && submit());
$("again").addEventListener("click", () => {
  $("url").value = "";
  $("file").value = "";
  $("file-name").textContent = "Выбрать файл";
  reset();
});
$("file").addEventListener("change", () => {
  const f = $("file").files[0];
  $("file-name").textContent = f ? f.name : "Выбрать файл";
});
$("logout").addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" });
  location.href = "/login";
});

const drop = $("file-box");
["dragenter", "dragover"].forEach((ev) =>
  drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); })
);
["dragleave", "drop"].forEach((ev) =>
  drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); })
);
drop.addEventListener("drop", (e) => {
  if (e.dataTransfer.files.length) {
    $("file").files = e.dataTransfer.files;
    $("file-name").textContent = e.dataTransfer.files[0].name;
  }
});

selectTool("youtube");
