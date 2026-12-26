const $ = (selector) => document.querySelector(selector);
const api = async (path, options = {}) => {
  const token = localStorage.getItem("nexus_token") || "";
  const response = await fetch(path, { headers: { "Content-Type": "application/json", "X-Nexus-Token": token, ...(options.headers || {}) }, ...options });
  const body = await response.json().catch(() => ({}));
  if (response.status === 401) {
    $("#auth-dialog").showModal();
    throw new Error("Проверьте токен панели.");
  }
  if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);
  return body;
};

const actionNames = {
  system_info: "Информация о системе",
  list_files: "Список файлов",
  read_file: "Чтение файла",
  open_url: "Открыть ссылку",
  battery_status: "Уровень заряда",
  vibrate: "Короткая вибрация",
};
let devices = [];
let pairExpiry;
let uploads = [];

function showFeedback(message, isError = false) {
  const target = $("#command-feedback");
  target.textContent = message;
  target.classList.toggle("error", isError);
}

function formatTime(value) {
  return new Date(value).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" });
}

function createElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

async function loadOverview() {
  try {
    const [status, agentList, taskList, uploadList] = await Promise.all([
      api("/api/status"), api("/api/agents"), api("/api/tasks"), api("/api/uploads"),
    ]);
    devices = agentList;
    $("#metric-devices").replaceChildren(document.createTextNode(String(status.online_devices)), Object.assign(document.createElement("span"), { textContent: " / ∞" }));
    $("#metric-approvals").textContent = String(status.pending_approvals);
    $("#metric-model").textContent = status.model || "Не подключена";
    $("#nav-device-count").textContent = String(agentList.length);
    $("#approval-counter").textContent = String(status.pending_approvals);
    renderDevices(agentList);
    renderTasks(taskList);
    renderUploads(uploadList);
  } catch (error) {
    showFeedback(`Не удалось обновить данные: ${error.message}`, true);
  }
}

function renderDevices(items) {
  const grid = $("#device-grid");
  grid.replaceChildren();
  $("#empty-devices").hidden = items.length > 0;
  $("#device-grid").hidden = items.length === 0;
  const select = $("#target-device");
  select.replaceChildren();
  if (!items.length) {
    select.add(new Option("Сначала подключите устройство", ""));
    select.disabled = true;
    return;
  }
  select.disabled = false;
  select.add(new Option("Выберите устройство…", ""));
  for (const device of items) {
    select.add(new Option(`${device.name} · ${device.platform}`, device.id));
    const card = createElement("article", "device-card");
    const top = createElement("div", "device-top");
    top.append(createElement("div", "device-icon", device.platform === "android" ? "▯" : "▣"));
    const presence = createElement("div", device.online ? "device-online" : "device-online device-offline");
    if (device.online) presence.append(createElement("span", "live-dot"));
    presence.append(document.createTextNode(device.online ? "ONLINE" : "OFFLINE"));
    top.append(presence);
    card.append(top, createElement("div", "device-name", device.name));
    card.append(createElement("div", "device-meta", `${device.platform.toUpperCase()} · ${device.online ? "СЕЙЧАС В СЕТИ" : `БЫЛ В СЕТИ ${formatTime(device.last_seen)}`}`));
    const capabilities = createElement("div", "capability-row");
    for (const capability of device.capabilities) capabilities.append(createElement("span", "capability", actionNames[capability] || capability));
    card.append(capabilities);
    grid.append(card);
  }
}

function renderTasks(tasks) {
  const approvalList = $("#approval-list");
  const activityList = $("#activity-list");
  approvalList.replaceChildren();
  activityList.replaceChildren();
  const pending = tasks.filter((task) => task.status === "pending_approval");
  if (!pending.length) {
    const empty = createElement("div", "approval-empty");
    const inner = document.createElement("div");
    inner.append(createElement("span", "", "◇"), document.createTextNode("Нет действий, ожидающих вашего решения."));
    empty.append(inner);
    approvalList.append(empty);
  } else {
    for (const task of pending) {
      const card = createElement("article", "approval-card");
      card.append(createElement("div", "approval-title", actionNames[task.action] || task.action));
      card.append(createElement("div", "approval-meta", `${task.agent_name} · ${formatTime(task.created_at)} · требование подтверждения`));
      card.append(createElement("pre", "approval-payload", JSON.stringify(task.payload, null, 2)));
      const actions = createElement("div", "approval-actions");
      const reject = createElement("button", "reject-button", "Отклонить");
      reject.type = "button";
      reject.addEventListener("click", () => updateTask(task.id, "reject"));
      const approve = createElement("button", "approve-button", "Разрешить");
      approve.type = "button";
      approve.addEventListener("click", () => updateTask(task.id, "approve"));
      actions.append(reject, approve);
      card.append(actions);
      approvalList.append(card);
    }
  }
  if (!tasks.length) {
    activityList.append(createElement("div", "approval-empty", "Пока нет выполненных задач."));
    return;
  }
  for (const task of tasks.slice(0, 12)) {
    const row = createElement("div", "activity-row");
    row.append(createElement("div", "activity-symbol", task.platform === "android" ? "▯" : "▣"));
    const details = createElement("div");
    details.append(createElement("div", "activity-description", `${task.agent_name} · ${actionNames[task.action] || task.action}`));
    const result = task.error ? task.error : task.result ? JSON.stringify(task.result) : "Ожидает подтверждения";
    details.append(createElement("div", "activity-sub", `${formatTime(task.created_at)} · ${result}`));
    row.append(details, createElement("div", `activity-status ${task.status}`, task.status.replaceAll("_", " ").toUpperCase()));
    activityList.append(row);
  }
}

async function updateTask(id, operation) {
  try {
    await api(`/api/tasks/${id}/${operation}`, { method: "POST" });
    await loadOverview();
  } catch (error) {
    showFeedback(error.message, true);
  }
}

function renderUploads(items) {
  uploads = items;
  const list = $("#upload-list");
  list.replaceChildren();
  for (const item of items.slice(0, 4)) list.append(createElement("span", "upload-chip", `${item.filename} · ${Math.ceil(item.size / 1024)} KB`));
}

async function submitCommand() {
  const agentId = $("#target-device").value;
  const command = $("#command-input").value.trim();
  if (!agentId) return showFeedback("Сначала выберите подключённое устройство.", true);
  if (!command) return showFeedback("Введите текст команды.", true);
  $("#send-button").disabled = true;
  showFeedback("Подготавливаю действия…");
  try {
    const response = await api("/api/command", { method: "POST", body: JSON.stringify({ agent_id: agentId, command }) });
    $("#command-input").value = "";
    showFeedback(`${response.tasks.length} действие(й) подготовлено · ${response.mode === "ollama" ? "Ollama" : "локальный разбор"}. Подтвердите каждое действие ниже.`);
    await loadOverview();
  } catch (error) {
    showFeedback(error.message, true);
  } finally {
    $("#send-button").disabled = false;
  }
}

async function startPairing() {
  try {
    const data = await api("/api/pair-codes", { method: "POST" });
    $("#pair-code").textContent = data.code;
    $("#pair-timer").textContent = "Код действителен 05:00";
    clearInterval(pairExpiry);
    let remaining = data.expires_in_seconds;
    pairExpiry = setInterval(() => {
      remaining -= 1;
      if (remaining <= 0) {
        clearInterval(pairExpiry);
        $("#pair-code").textContent = "ИСТЁК";
        $("#pair-timer").textContent = "Создайте новый код для подключения.";
      } else {
        $("#pair-timer").textContent = `Код действителен ${String(Math.floor(remaining / 60)).padStart(2, "0")}:${String(remaining % 60).padStart(2, "0")}`;
      }
    }, 1000);
    $("#pair-dialog").showModal();
  } catch (error) {
    showFeedback(`Не удалось создать код: ${error.message}`, true);
  }
}

async function uploadFile(file) {
  try {
    const response = await fetch(`/api/uploads?filename=${encodeURIComponent(file.name)}`, {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream", "X-Nexus-Token": localStorage.getItem("nexus_token") || "" },
      body: file,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Ошибка загрузки");
    await loadOverview();
    showFeedback(`Файл ${data.filename} сохранён локально. Текстовые вложения передаются выбранной модели как контекст.`);
  } catch (error) {
    showFeedback(error.message, true);
  }
}

function setupVoice() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const button = $("#voice-button");
  if (!SpeechRecognition) {
    button.disabled = true;
    button.title = "Голосовой ввод не поддерживается этим браузером";
    return;
  }
  const recognition = new SpeechRecognition();
  recognition.lang = "ru-RU";
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;
  button.addEventListener("click", () => {
    $("#voice-state").textContent = "Слушаю…";
    recognition.start();
  });
  recognition.onresult = (event) => {
    const text = event.results[0][0].transcript;
    $("#command-input").value = `${$("#command-input").value} ${text}`.trim();
    $("#voice-state").textContent = "";
  };
  recognition.onerror = (event) => { $("#voice-state").textContent = event.error === "not-allowed" ? "Нет разрешения на микрофон" : "Голосовой ввод недоступен"; };
  recognition.onend = () => { if ($("#voice-state").textContent === "Слушаю…") $("#voice-state").textContent = ""; };
}

function updateClock() {
  $("#clock").textContent = new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date());
}

$("#pair-button").addEventListener("click", startPairing);
$("#empty-pair-button").addEventListener("click", startPairing);
$("#copy-code").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("#pair-code").textContent);
    $("#copy-code").textContent = "Код скопирован";
  } catch {
    $("#copy-code").textContent = "Выделите код вручную";
  }
});
$("#auth-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const token = $("#auth-token").value.trim();
  try {
    const response = await fetch("/api/status", { headers: { "X-Nexus-Token": token } });
    if (!response.ok) throw new Error("Токен не принят. Проверьте настроенный файл admin.token.");
    localStorage.setItem("nexus_token", token);
    $("#auth-dialog").close();
    $("#auth-error").textContent = "";
    $("#auth-token").value = "";
    await loadOverview();
  } catch (error) {
    $("#auth-error").textContent = error.message;
    $("#auth-error").classList.add("error");
  }
});
$("#send-button").addEventListener("click", submitCommand);
$("#command-input").addEventListener("keydown", (event) => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) submitCommand(); });
$("#refresh-button").addEventListener("click", loadOverview);
$("#upload-button").addEventListener("click", () => $("#file-input").click());
$("#file-input").addEventListener("change", (event) => { if (event.target.files[0]) uploadFile(event.target.files[0]); event.target.value = ""; });
setupVoice();
updateClock();
setInterval(updateClock, 30_000);
if (!localStorage.getItem("nexus_token")) $("#auth-dialog").showModal();
loadOverview();
setInterval(loadOverview, 5_000);
