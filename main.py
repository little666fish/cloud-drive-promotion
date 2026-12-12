"""启动入口。

    python main.py                 # 按 config.json 的 host/port 启动
    python main.py --port 8900     # 临时换端口
"""

from __future__ import annotations

import argparse
import logging
import sys

import uvicorn

from quark_promo.app import create_app
from quark_promo.config import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="夸克网盘 AI 推广中枢")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%H:%M:%S",
    )
    # HTTPX 的 INFO 请求行包含公众号密钥、access_token 或完整 Webhook 地址。
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings.load()
    host = args.host or settings.get("server", "host", default="127.0.0.1")
    port = args.port or int(settings.get("server", "port", default=8899))

    app = create_app(settings)
    print(f"\n  夸克推广中枢已就绪  →  http://{host}:{port}\n")
    uvicorn.run(app, host=host, port=port, log_level="info", reload=args.reload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
