"""从 HEAD 构建本机运行包，并在临时解压目录中验证面板和数据库。"""

from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
NAME = "cloud-drive-promotion"
INCLUDE = (
    "README.md", "start.bat", "main.py", "requirements.txt",
    "quark_promo", "scripts", "tests",
    "docs/screenshots/01-overview.png", "docs/screenshots/03-detail.png",
)

CHECK = """
from pathlib import Path
from fastapi.testclient import TestClient
from main import Settings, create_app
from quark_promo.config import ROOT

assert ROOT == Path.cwd().resolve()
assert not (ROOT / "config.json").exists()
settings = Settings.load()
settings.data["schedule"]["enabled"] = False
with TestClient(create_app(settings)) as client:
    health = client.get("/api/health").raise_for_status().json()
    assert health["ok"] and health["database"] == "ok"
    assert not health["scheduler"]["enabled"]
    assert client.get("/api/resources").raise_for_status().json()["items"] == []
    for path in ("/", "/static/style.css", "/static/js/app.js"):
        assert client.get(path).raise_for_status().content, path
"""


def build() -> None:
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        package = Path(tmp) / f"{NAME}.zip"
        subprocess.run(
            ["git", "archive", "--format=zip", f"--prefix={NAME}/",
             f"--output={package}", "HEAD", "--", *INCLUDE],
            cwd=ROOT, check=True,
        )
        with zipfile.ZipFile(package) as archive:
            for item in archive.infolist():
                if item.is_dir():
                    continue
                path = Path(item.filename).relative_to(NAME)
                if path.as_posix() not in INCLUDE and path.suffix not in {
                    ".py", ".ps1", ".js", ".css", ".html",
                }:
                    raise ValueError(f"发现未列入发布范围的文件 {path}")
            archive.extractall(tmp)
        subprocess.run([sys.executable, "-E", "-X", "utf8", "-c", CHECK],
                       cwd=Path(tmp) / NAME, check=True)
        content = package.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        (dist / package.name).write_bytes(content)
        (dist / f"{package.name}.sha256").write_text(
            f"{digest}  {package.name}\n", encoding="ascii", newline="\n",
        )
        print(f"Verified {package.name}  SHA256 {digest}")


if __name__ == "__main__":
    build()
