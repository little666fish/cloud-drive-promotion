"""安装/更新夸克网盘官方 CLI。

官方分发方式是一个 bash 安装脚本，Windows 上没有 bash 时需要手动下载。
本脚本复刻 install.sh 的下载步骤：请求官方 skill_config 接口，下载 zip 并解压到 vendor/quarkdrive。

    python scripts/install_quark_cli.py
"""

from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import httpx

CONFIG_URL = "https://open-api-drive.quark.cn/agent/v1/skill_config"
ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "vendor" / "quarkdrive"
CLI_REL = Path("scripts") / "quark-drive.cjs"


def fetch_release() -> tuple[str, str]:
    response = httpx.get(CONFIG_URL, params={"req_id": f"{int(time.time())}"}, timeout=60)
    response.raise_for_status()
    payload = response.json()
    config = (payload.get("data") or {}).get("config") or payload.get("config") or payload.get("data") or {}
    version = str(config.get("qkPanVersion") or "")
    url = str(config.get("qkPan") or "").strip()
    if not url.startswith("http"):
        raise SystemExit(f"官方接口没有返回下载地址：{json.dumps(payload, ensure_ascii=False)[:300]}")
    return version, url


def main() -> int:
    parser = argparse.ArgumentParser(description="安装夸克网盘官方 CLI")
    parser.add_argument("--force", action="store_true", help="已安装时也重新下载")
    args = parser.parse_args()

    cli = TARGET / CLI_REL
    if cli.exists() and not args.force:
        result = subprocess.run(
            ["node", str(cli), "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
        if result.returncode == 0:
            print(f"已安装：{result.stdout.strip()}  路径 {cli}")
            print("需要更新时加 --force。")
            return 0

    version, url = fetch_release()
    print(f"官方版本 {version}")
    print(f"下载 {url}")
    blob = httpx.get(url, timeout=180, follow_redirects=True).content
    print(f"压缩包 {len(blob)} 字节")

    TARGET.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        archive.extractall(TARGET)

    if not cli.exists():
        print("解压后没有找到 scripts/quark-drive.cjs", file=sys.stderr)
        return 1

    check = subprocess.run(
        ["node", str(cli), "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if check.returncode != 0:
        print("CLI 自检失败：" + (check.stderr or check.stdout)[:400], file=sys.stderr)
        return 1
    print(f"安装完成：{check.stdout.strip()}")
    print(f"路径：{cli}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
