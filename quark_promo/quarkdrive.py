"""夸克网盘官方 CLI 封装（OAuth 授权，不做接口逆向）。

CLI 由 `scripts/install_quark_cli.py` 从官方分发接口安装到 vendor/quarkdrive。
这里只调用官方文档里的命令：login / get-user-info / browse / share。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .config import ROOT, Settings

DEFAULT_CLI = "vendor/quarkdrive/scripts/quark-drive.cjs"
BROWSE_ROOT = ROOT / "data" / "quark-browse"
LOGIN_TIMEOUT = 300

_STATUS_CACHE: dict[str, Any] = {"at": 0.0, "data": None}
_LOGIN_LOCK = threading.Lock()
_LOGIN: dict[str, Any] = {"state": "idle", "message": "", "started_at": "", "finished_at": ""}


class QuarkError(RuntimeError):
    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- 基础


def cli_path(settings: Settings) -> Path:
    raw = str(settings.get("quark", "cli_path", default=DEFAULT_CLI) or DEFAULT_CLI)
    path = Path(raw)
    return path if path.is_absolute() else ROOT / path


def installed(settings: Settings) -> bool:
    return cli_path(settings).exists()


def cli_version(settings: Settings) -> str:
    if not installed(settings):
        return ""
    try:
        result = subprocess.run(
            ["node", str(cli_path(settings)), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            cwd=str(ROOT),
        )
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _last_json(text: str) -> dict[str, Any] | None:
    for line in reversed((text or "").splitlines()):
        line = line.strip().lstrip("\ufeff")
        if not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload
    return None


def _invoke(settings: Settings, args: list[str], timeout: int = 120) -> dict[str, Any]:
    cli = cli_path(settings)
    if not cli.exists():
        raise QuarkError("未安装夸克网盘 CLI，请先运行 python scripts/install_quark_cli.py")
    env = os.environ.copy()
    env.setdefault("NO_COLOR", "1")
    try:
        result = subprocess.run(
            ["node", str(cli), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=str(ROOT),
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise QuarkError(f"夸克命令超时（{timeout} 秒）") from exc
    except OSError as exc:
        raise QuarkError(f"无法执行 node：{exc}") from exc

    payload = _last_json(result.stdout) or _last_json(result.stderr)
    if payload is None:
        detail = (result.stderr or result.stdout or "").strip()[:300]
        raise QuarkError(f"夸克 CLI 没有返回可解析结果（退出码 {result.returncode}）：{detail}")
    return payload


def _ensure_ok(payload: dict[str, Any]) -> dict[str, Any]:
    code = payload.get("code")
    if code not in (0, None):
        raise QuarkError(str(payload.get("msg") or "夸克接口返回错误"), code=int(code) if isinstance(code, int) else None)
    return payload


# ---------------------------------------------------------------- 状态


def status(settings: Settings, use_cache: bool = True) -> dict[str, Any]:
    now = time.time()
    if use_cache and _STATUS_CACHE["data"] and now - _STATUS_CACHE["at"] < 15:
        return {**_STATUS_CACHE["data"], "login": _login_state()}  # type: ignore[dict-item]

    if not installed(settings):
        data = {
            "installed": False,
            "logged_in": False,
            "message": "尚未安装夸克网盘 CLI",
            "user": {},
            "cli_version": "",
        }
        _STATUS_CACHE.update(at=now, data=data)
        return {**data, "login": _login_state()}

    data: dict[str, Any] = {
        "installed": True,
        "logged_in": False,
        "message": "",
        "user": {},
        "cli_version": "",
    }
    try:
        data["cli_version"] = cli_version(settings)
        payload = _invoke(settings, ["get-user-info"], timeout=40)
        code = payload.get("code")
        if code == 0:
            raw = payload.get("data") or {}
            data["logged_in"] = True
            data["user"] = _normalize_user(raw)
            data["message"] = "已连接"
        else:
            data["message"] = str(payload.get("msg") or "未登录")
            if code == -103:
                data["logged_in"] = False
    except QuarkError as exc:
        data["message"] = str(exc)

    _STATUS_CACHE.update(at=now, data=data)
    return {**data, "login": _login_state()}


def _normalize_user(raw: dict[str, Any]) -> dict[str, Any]:
    """官方返回分两层：userInfo 里是昵称，vipInfo 里是会员与容量。"""
    user = raw.get("userInfo") or raw.get("user_info") or {}
    vip = raw.get("vipInfo") or raw.get("vip_info") or {}
    merged: dict[str, Any] = {}
    for part in (raw, user if isinstance(user, dict) else {}, vip if isinstance(vip, dict) else {}):
        merged.update(part)

    def pick(*keys: str) -> Any:
        for key in keys:
            if merged.get(key) not in (None, ""):
                return merged[key]
        return None

    member = pick("vipType", "member_type", "memberType", "vip_type", "vipType")
    return {
        "nickname": pick("nick_name", "nickname", "user_name", "username", "name") or "夸克账号",
        "member": _member_label(member),
        "total": _size(pick("capacity", "total_capacity", "totalCapacity")),
        "used": _size(pick("used", "used_capacity", "usedCapacity")),
    }


def _member_label(value: Any) -> str:
    text = str(value or "").strip()
    mapping = {
        "NORMAL": "普通用户",
        "VIP": "会员",
        "SVIP": "超级会员",
        "SVIP_PLUS": "SVIP+",
        "SUPER": "超级会员",
    }
    return mapping.get(text.upper(), text)


def _size(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if number < 1024 or unit == "TB":
            return f"{number:.1f} {unit}" if unit != "B" else f"{int(number)} B"
        number /= 1024
    return ""


# ---------------------------------------------------------------- 登录


def _login_state() -> dict[str, Any]:
    with _LOGIN_LOCK:
        return dict(_LOGIN)


def login_start(settings: Settings) -> dict[str, Any]:
    current = status(settings, use_cache=False)
    if current.get("logged_in"):
        return {"ok": True, "state": "done", "message": "已登录，无需重复授权"}

    with _LOGIN_LOCK:
        if _LOGIN["state"] == "running":
            return {"ok": True, "state": "running", "message": "授权窗口已打开，请在浏览器中完成授权"}
        _LOGIN.update(
            state="running",
            message="已打开浏览器，请在页面里完成夸克账号授权",
            started_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            finished_at="",
        )

    def worker() -> None:
        try:
            payload = _invoke(settings, ["login"], timeout=LOGIN_TIMEOUT)
            if payload.get("code") == 0:
                message = str((payload.get("data") or {}).get("msg") or "授权完成")
                state = "done"
            elif payload.get("code") == -118:
                message = str(payload.get("msg") or "账号已授权")
                state = "done"
            else:
                message = str(payload.get("msg") or "授权未完成")
                state = "failed"
        except QuarkError as exc:
            message = str(exc)
            state = "failed"
        except Exception as exc:  # noqa: BLE001
            message = f"{type(exc).__name__}: {exc}"
            state = "failed"
        with _LOGIN_LOCK:
            _LOGIN.update(
                state=state,
                message=message,
                finished_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            )
        _STATUS_CACHE["at"] = 0.0
        _STATUS_CACHE["data"] = None

    threading.Thread(target=worker, name="quark-login", daemon=True).start()
    return {"ok": True, "state": "running", "message": "已打开浏览器，请在页面里完成夸克账号授权"}


def login_with_token(settings: Settings, token: str) -> dict[str, Any]:
    """浏览器授权失败时的兜底：用授权页回调里的 code 完成登录。"""
    payload = _invoke(settings, ["login", "--token", token.strip()], timeout=120)
    code = payload.get("code")
    if code not in (0, -118):
        raise QuarkError(str(payload.get("msg") or "授权码无效或已过期"), code=code if isinstance(code, int) else None)
    message = str((payload.get("data") or {}).get("msg") or payload.get("msg") or "授权完成")
    with _LOGIN_LOCK:
        _LOGIN.update(
            state="done",
            message=message,
            finished_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        )
    _STATUS_CACHE["at"] = 0.0
    _STATUS_CACHE["data"] = None
    return {"ok": True, "state": "done", "message": message}


# ---------------------------------------------------------------- 文件浏览


def browse(settings: Settings, fid: str = "0", page_size: int = 100) -> dict[str, Any]:
    task_dir = BROWSE_ROOT / time.strftime("%Y%m%d-%H%M%S")
    task_dir.mkdir(parents=True, exist_ok=True)
    payload = _ensure_ok(
        _invoke(
            settings,
            ["browse", "--parent-fid", str(fid), "--page-size", str(page_size), "--all", "--task-dir", str(task_dir)],
            timeout=120,
        )
    )
    data = payload.get("data") or {}
    files: list[dict[str, Any]] = []
    path = data.get("file_path")
    if path:
        files = _read_jsonl(Path(path))
    if not files:
        files = list(_collect_files(payload))
    items = [_normalize_file(item) for item in files]
    items = [item for item in items if item["fid"]]
    items.sort(key=lambda item: (not item["is_dir"], item["name"].lower()))
    parent = str(data.get("parent_fid") or fid)
    return {
        "parent_fid": parent,
        "count": len(items),
        "has_more": bool(data.get("hasMore")),
        "items": items,
    }


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    found: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip().lstrip("\ufeff")
        if not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        found.extend(_collect_files(payload))
    return found


def _collect_files(node: Any, depth: int = 0) -> list[dict[str, Any]]:
    if depth > 6:
        return []
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if node.get("fid") and any(key in node for key in ("filename", "file_name", "name")):
            found.append(node)
        for key in ("file_list", "files", "items", "list", "data"):
            if key in node:
                found.extend(_collect_files(node[key], depth + 1))
    elif isinstance(node, list):
        for entry in node:
            found.extend(_collect_files(entry, depth + 1))
    return found


def _normalize_file(item: dict[str, Any]) -> dict[str, Any]:
    directory = item.get("dir")
    if directory is None:
        directory = item.get("is_dir")
    if directory is None and item.get("file_type") is not None:
        # 夸克把文件夹标成 "0"，文件标成 "1"
        directory = str(item.get("file_type")) == "0"
    name = item.get("filename") or item.get("file_name") or item.get("name") or ""
    return {
        "fid": str(item.get("fid") or ""),
        "name": str(name),
        "is_dir": bool(directory),
        "size": _int(item.get("size")),
        "updated_at": _timestamp(item.get("updated_at") or item.get("created_at")),
        "child_count": _int(item.get("includeItems") or item.get("include_items") or item.get("child_count")),
    }


def _int(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _timestamp(value: Any) -> str:
    """夸克返回毫秒时间戳，面板要可读字符串。"""
    if value in (None, ""):
        return ""
    text = str(value)
    if text.isdigit():
        seconds = int(text)
        if seconds > 10_000_000_000:
            seconds //= 1000
        try:
            return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(seconds))
        except (OverflowError, OSError):
            return ""
    return text[:19].replace("T", " ")


# ---------------------------------------------------------------- 分享


def share(
    settings: Settings,
    fid: str,
    title: str = "",
    url_type: int | None = None,
    expired_type: int | None = None,
) -> dict[str, Any]:
    url_type = url_type or int(settings.get("quark", "default_url_type", default=2) or 2)
    expired_type = expired_type or int(settings.get("quark", "default_expired_type", default=1) or 1)
    args = ["share", str(fid), "--url-type", str(url_type), "--expired-type", str(expired_type)]
    if title:
        args += ["--title", title[:100]]
    payload = _ensure_ok(_invoke(settings, args, timeout=90))
    data = payload.get("data") or {}
    url = str(data.get("share_url") or "")
    if not url:
        raise QuarkError("夸克没有返回分享链接")
    return {"share_url": url, "share_code": str(data.get("passcode") or ""), "fid": str(fid), "title": title}


def keywords_from_name(name: str) -> str:
    """从文件夹名粗提关键词；用户之后可以在资源库编辑。"""
    text = (name or "").strip()
    tokens: list[str] = [text]
    for part in re.split(r"[^\w\u4e00-\u9fff]+", text):
        part = part.strip()
        if not part:
            continue
        tokens.append(part)
        tokens.extend(re.findall(r"[A-Za-z][A-Za-z0-9.+#]{1,}", part))
    seen: set[str] = set()
    result: list[str] = []
    for token in tokens:
        key = token.lower()
        if len(token) < 2 or key in seen:
            continue
        seen.add(key)
        result.append(token)
    return ",".join(result[:8])
