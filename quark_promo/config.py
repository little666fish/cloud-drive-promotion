"""配置与路径。

config.json 是唯一可编辑配置，首次启动自动生成默认值。
密钥在读出给前端时掩码，回写时保留原值。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CARD_DIR = DATA_DIR / "cards"
PUBLIC_DIR = ROOT / "public"
OUTPUT_DIR = ROOT / "output"
WEB_DIR = Path(__file__).resolve().parent / "web"
CONFIG_PATH = ROOT / "config.json"
DB_PATH = DATA_DIR / "promo.db"

MASK = "****"

DEFAULT_CONFIG: dict[str, Any] = {
    "server": {"host": "127.0.0.1", "port": 8899},
    "schedule": {
        "enabled": True,
        "times": ["08:30", "13:30", "19:30"],
        "timezone": "Asia/Shanghai",
    },
    "limits": {"max_candidates": 6, "max_drafts": 9, "min_score": 0.30},
    "sources": {
        "github": {
            "enabled": True,
            "queries": ["ai agent tool", "open source alternative", "productivity cli"],
            "per_query": 4,
        },
        "hackernews": {
            "enabled": True,
            "queries": ["open source AI", "self hosted tool"],
            "per_query": 4,
        },
        "rss": {
            "enabled": True,
            "feeds": [
                "https://sspai.com/feed",
                "https://www.ruanyifeng.com/blog/atom.xml",
            ],
            "per_feed": 3,
        },
    },
    "llm": {
        "base_url": "https://api.deepseek.com",
        "api_key": "",
        "model": "deepseek-flash",
        "temperature": 0.8,
        "max_tokens": 2600,
        "timeout": 90,
        "extra_body": {"thinking": {"type": "disabled"}},
    },
    "content_platforms": ["wechat_mp", "zhihu", "tieba", "xiaohongshu"],
    "channels": {
        "local_site": {
            "enabled": True,
            "title": "夸克资源速递",
            "subtitle": "每日更新，点开即存",
        },
        "export": {"enabled": True, "dir": "output"},
        "webhook": {"enabled": False, "urls": [], "timeout": 15},
        "wechat_mp": {"enabled": False, "appid": "", "secret": "", "author": ""},
    },
    "compliance": {
        "blocked_domains": [
            "dytt8.net",
            "ygdy8.net",
            "douban.com",
            "zhihu.com/question",
            "51job.com",
            "taobao.com",
            "tmall.com",
            "jd.com",
            "pan.baidu.com",
            "aliyundrive.com",
            "aliyundrive.net",
        ],
        "summary_chars": 200,
    },
    "default_resource_id": None,
    "quark": {
        "cli_path": "vendor/quarkdrive/scripts/quark-drive.cjs",
        "default_url_type": 2,
        "default_expired_type": 1,
        "category": "夸克网盘",
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _looks_masked(value: Any) -> bool:
    return isinstance(value, str) and MASK in value


class Settings:
    """整份配置的内存视图，写盘后由调用方负责重建调度。"""

    def __init__(self, data: dict[str, Any], path: Path = CONFIG_PATH) -> None:
        self.path = path
        self.data = data

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> "Settings":
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                raw = {}
        else:
            raw = {}
        settings = cls(_deep_merge(DEFAULT_CONFIG, raw if isinstance(raw, dict) else {}), path)
        if not path.exists():
            settings.save()
        return settings

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # -------------------------------------------------------- 读取

    def get(self, *keys: str, default: Any = None) -> Any:
        node: Any = self.data
        for key in keys:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node

    @property
    def schedule_times(self) -> list[str]:
        times = self.get("schedule", "times", default=[]) or []
        return [t for t in times if _valid_time(t)]

    @property
    def content_platforms(self) -> list[str]:
        platforms = self.get("content_platforms", default=[]) or []
        return [p for p in platforms if isinstance(p, str) and p]

    def channel(self, name: str) -> dict[str, Any]:
        value = self.get("channels", name, default={})
        return value if isinstance(value, dict) else {}

    def channel_enabled(self, name: str) -> bool:
        return bool(self.channel(name).get("enabled"))

    # -------------------------------------------------------- 写入

    def replace(self, payload: dict[str, Any]) -> None:
        """覆盖写入，但保留被掩码的密钥原值，避免前端把 **** 存进配置。"""
        merged = _deep_merge(self.data, payload)
        for section in ("llm", "channels"):
            current = self.data.get(section, {})
            incoming = payload.get(section, {})
            if not isinstance(current, dict) or not isinstance(incoming, dict):
                continue
            for key, value in incoming.items():
                if isinstance(value, dict):
                    for sub_key, sub_value in value.items():
                        if _looks_masked(sub_value) and isinstance(current.get(key), dict):
                            merged[section][key][sub_key] = current[key].get(sub_key, "")
                elif _looks_masked(value):
                    merged[section][key] = current.get(key, "")
        self.data = _deep_merge(DEFAULT_CONFIG, merged)
        self.save()

    def masked(self) -> dict[str, Any]:
        data = copy.deepcopy(self.data)
        llm = data.get("llm", {})
        if llm.get("api_key"):
            llm["api_key"] = _mask_secret(llm["api_key"])
        wechat = data.get("channels", {}).get("wechat_mp", {})
        if wechat.get("secret"):
            wechat["secret"] = _mask_secret(wechat["secret"])
        return data


def _mask_secret(value: str) -> str:
    tail = value[-4:] if len(value) > 8 else ""
    return f"{MASK}{tail}"


def _valid_time(text: str) -> bool:
    try:
        hour, minute = text.split(":")
        return 0 <= int(hour) <= 23 and 0 <= int(minute) <= 59
    except (ValueError, AttributeError):
        return False


def ensure_dirs() -> None:
    for path in (DATA_DIR, CARD_DIR, PUBLIC_DIR, OUTPUT_DIR):
        path.mkdir(parents=True, exist_ok=True)
