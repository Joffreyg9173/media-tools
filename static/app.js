const TOOLS = {
  youtube: {
    title: "Скачать с YouTube",
    hint: "Видео в MP4 (H.264 + AAC). Плейлисты не скачиваются, только одно видео.",
    kind: "url",
    label: "Скачать",
  },
  instagram: {
    title: "Скачать из Instagram",
    hint: "Рилсы и посты по ссылке, с твоими cookies.",
    kind: "url",
    label: "Скачать",
  },
  twitter: {
    title: "Скачать из X (Twitter)",
    hint: "Видео из твита по ссылке, в лучшем качестве (MP4).",
    kind: "url",
    label: "Скачать",
  },
  heic: {
    title: "HEIC → JPG",
    hint: "Загрузи до 10 фото в формате HEIC. Получишь JPG (качество 95, данные EXIF сохраняются).",
    kind: "file",
    label: "Конвертировать",
    accept: ".heic,.heif,image/heic,image/heif",
  },
  convert: {
    title: "Конвертировать в MP3",
    hint: "Загрузи до 10 видео или аудио. Конвертируются по очереди, у каждого файла своя кнопка «Скачать».",
    kind: "file",
    label: "Конвертировать",
    accept: "video/*,audio/*,.mp4,.mkv,.mov,.webm,.m4a,.wav,.flac,.ogg,.aac",
  },
};

const $ = (id) => document.getElementById(id);
let current = "youtube";
let busy = false;
let mode = "video"; // video | audio | both: что скачать по ссылке

function selectMode(name) {
  mode = name;
  document.querySelectorAll(".mode").forEach((b) => {
    const on = b.dataset.mode === name;
    b.classList.toggle("active", on);
    b.setAttribute("aria-checked", on);
  });
}

function selectTool(name) {
  current = name;
  const t = TOOLS[name];
  document.querySelectorAll(".tool").forEach((b) =>
    b.classList.toggle("active", b.dataset.tool === name)
  );
  $("title").textContent = t.title;
  $("hint").textContent = t.hint;
  $("run-label").textContent = t.label;
  if (t.accept) $("file").setAttribute("accept", t.accept);
  $("url-box").classList.toggle("hidden", t.kind !== "url");
  $("file-box").classList.toggle("hidden", t.kind !== "file");
  reset();
}

function reset() {
  busy = false;
  $("queue").innerHTML = "";
  $("queue").classList.add("hidden");
  $("batch-again").classList.add("hidden");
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

const DOWNLOAD_LABELS = { video: "Скачать видео", audio: "Скачать аудио (MP3)", file: "Скачать" };

function done(j) {
  busy = false;
  $("run").classList.add("hidden");
  $("progress").classList.add("hidden");
  // если что-то получилось не полностью, сервер напишет об этом в message
  $("fname").textContent = j.message && j.message !== "Готово" ? j.message : j.filename;
  const box = $("downloads");
  box.innerHTML = "";
  (j.files.length ? j.files : [{ kind: "file", name: j.filename }]).forEach((f) => {
    const a = document.createElement("a");
    a.className = "btn ok";
    a.href = `/api/jobs/${j.id}/download?kind=${f.kind}`;
    a.setAttribute("download", f.name);
    a.innerHTML = DOWNLOAD_ICON;
    a.append(DOWNLOAD_LABELS[f.kind] || "Скачать");
    box.appendChild(a);
  });
  $("result").classList.remove("hidden");
}


const MAX_FILES = 10;
const DOWNLOAD_ICON = '<svg class="icon" style="width:16px;height:16px" viewBox="0 0 24 24"><path d="M12 4v12M7 11l5 5 5-5M5 20h14"/></svg>';

function addQueueItem(file) {
  const li = document.createElement("li");
  li.innerHTML =
    '<div class="q-name"></div>' +
    '<div class="q-row"><span class="q-status">В очереди</span><span class="q-action"></span></div>' +
    '<div class="bar"><i></i></div>';
  li.querySelector(".q-name").textContent = file.name;
  $("queue").appendChild(li);
  return {
    status(text, cls = "") {
      const el = li.querySelector(".q-status");
      el.textContent = text;
      el.className = "q-status " + cls;
    },
    bar(pct) { li.querySelector(".bar > i").style.width = Math.max(0, Math.min(100, pct)) + "%"; },
    done(job) {
      this.status("Готово", "ok");
      this.bar(100);
      const a = document.createElement("a");
      a.className = "q-dl";
      a.href = `/api/jobs/${job.id}/download`;
      a.setAttribute("download", job.filename);
      a.innerHTML = DOWNLOAD_ICON + "Скачать";
      li.querySelector(".q-action").appendChild(a);
    },
  };
}

function uploadOne(tool, file, item) {
  return new Promise((resolve) => {
    const body = new FormData();
    body.append("file", file);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/run/" + tool);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) {
        const pct = (e.loaded / e.total) * 100;
        item.status(`Загрузка ${Math.round(pct)}%`);
        item.bar(pct);
      }
    };
    xhr.onerror = () => { item.status("Нет связи с сервером", "err"); resolve(null); };
    xhr.onload = () => {
      let d = {};
      try { d = JSON.parse(xhr.responseText); } catch {}
      if (xhr.status === 401) { location.href = "/login"; return resolve(null); }
      if (xhr.status !== 200) { item.status(d.detail || "Ошибка " + xhr.status, "err"); return resolve(null); }
      resolve(d);
    };
    xhr.send(body);
  });
}

async function trackJob(id, item) {
  for (;;) {
    await new Promise((r) => setTimeout(r, 1000));
    let r;
    try { r = await fetch("/api/jobs/" + id); } catch { continue; }
    if (r.status === 401) { location.href = "/login"; return; }
    if (!r.ok) { item.status("Ошибка", "err"); return; }
    const j = await r.json();
    if (j.status === "error") { item.status(j.message, "err"); item.bar(0); return; }
    if (j.status === "done") { item.done(j); return; }
    if (j.status === "running") {
      item.status(`Конвертирую ${Math.round(j.progress)}%`);
      item.bar(j.progress);
    } else {
      item.status("В очереди");
      item.bar(0);
    }
  }
}

async function runBatch() {
  let files = Array.from($("file").files);
  if (!files.length) return fail("Выбери файлы");
  if (files.length > MAX_FILES) {
    files = files.slice(0, MAX_FILES);
    alert(`Максимум ${MAX_FILES} файлов, взяты первые ${MAX_FILES}.`);
  }
  busy = true;
  $("run").classList.add("hidden");
  $("progress").classList.add("hidden");
  $("queue").classList.remove("hidden");

  const items = files.map(addQueueItem);
  const tracking = [];
  // файлы грузим по очереди; пока грузится следующий, предыдущий уже конвертируется
  for (let i = 0; i < files.length; i++) {
    const job = await uploadOne(current, files[i], items[i]);
    if (job) {
      items[i].status("В очереди");
      items[i].bar(0);
      tracking.push(trackJob(job.id, items[i]));
    }
  }
  await Promise.all(tracking);
  busy = false;
  $("batch-again").classList.remove("hidden");
}

function submit() {
  if (TOOLS[current].kind === "file") return runBatch();
  if (busy) return;
  const t = TOOLS[current];
  const body = new FormData();
  if (t.kind === "url") {
    const url = $("url").value.trim();
    if (!url) return fail("Вставь ссылку");
    body.append("url", url);
    body.append("mode", mode);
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
document.querySelectorAll(".mode").forEach((b) =>
  b.addEventListener("click", () => !busy && selectMode(b.dataset.mode))
);
$("run").addEventListener("click", submit);
$("url").addEventListener("keydown", (e) => e.key === "Enter" && submit());
const FILE_PLACEHOLDER = "Выбрать файлы (до 10)";
function clearInputs() {
  $("url").value = "";
  $("file").value = "";
  $("file-name").textContent = FILE_PLACEHOLDER;
  reset();
}
$("again").addEventListener("click", clearInputs);
$("batch-again").addEventListener("click", clearInputs);
function showPicked(list) {
  const n = list.length;
  $("file-name").textContent = n === 0 ? FILE_PLACEHOLDER : n === 1 ? list[0].name : `Выбрано файлов: ${n}`;
}
$("file").addEventListener("change", () => showPicked($("file").files));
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
    showPicked(e.dataTransfer.files);
  }
});

selectTool("youtube");
