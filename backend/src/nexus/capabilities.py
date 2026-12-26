import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException

CAPABILITIES: dict[str, set[str]] = {
    "windows": {"system_info", "list_files", "read_file", "open_url"},
    "android": {"battery_status", "vibrate"},
}
ACTION_DESCRIPTIONS = {
    "system_info": "Получить базовую информацию об устройстве",
    "list_files": "Показать файлы внутри рабочей папки агента",
    "read_file": "Прочитать текстовый файл внутри рабочей папки агента",
    "open_url": "Открыть веб-ссылку на устройстве",
    "battery_status": "Проверить уровень заряда телефона",
    "vibrate": "Коротко вибрировать телефоном",
}


def validate_action(platform: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
    if action not in CAPABILITIES.get(platform, set()):
        raise HTTPException(status_code=400, detail="Action is not enabled for this device")
    if action == "open_url":
        url = payload.get("url")
        parsed = urlparse(url if isinstance(url, str) else "")
        if parsed.scheme not in {"https", "http"} or not parsed.hostname:
            raise HTTPException(status_code=400, detail="Only valid HTTP(S) URLs can be opened")
        if len(url) > 2048:
            raise HTTPException(status_code=400, detail="URL is too long")
        return {"url": url}
    if action == "list_files":
        path = payload.get("path", ".")
        if not isinstance(path, str) or len(path) > 300 or Path(path).is_absolute() or ".." in Path(path).parts:
            raise HTTPException(status_code=400, detail="Path must stay inside the agent workspace")
        return {"path": path or "."}
    if action == "read_file":
        path = payload.get("path")
        if not isinstance(path, str) or not path or len(path) > 300 or Path(path).is_absolute() or ".." in Path(path).parts:
            raise HTTPException(status_code=400, detail="Path must stay inside the agent workspace")
        return {"path": path}
    if action == "vibrate":
        return {"duration_ms": 250}
    return {}


def parse_command(command: str, platform: str) -> list[dict[str, Any]]:
    """Explicit local intent fallback used when no local model is configured."""
    normalized = command.lower().strip()
    if platform == "windows":
        if any(word in normalized for word in ("систем", "компьютер", "устройств", "system", "computer")):
            return [{"action": "system_info", "payload": {}}]
        if any(word in normalized for word in ("список файлов", "покажи файлы", "list files")):
            return [{"action": "list_files", "payload": {"path": "."}}]
        url = re.search(r"https?://[^\s]+", command)
        if url:
            return [{"action": "open_url", "payload": {"url": url.group(0).rstrip(".,!?)")}}]
    if platform == "android":
        if any(word in normalized for word in ("заряд", "батар", "battery")):
            return [{"action": "battery_status", "payload": {}}]
        if any(word in normalized for word in ("вибр", "vibrate")):
            return [{"action": "vibrate", "payload": {}}]
    raise HTTPException(
        status_code=422,
        detail="Команда не распознана локальным набором действий. Настройте Ollama или выберите действие в панели.",
    )
