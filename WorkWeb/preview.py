"""WorkWeb 静态预览：demo.js 驱动，零实例请求，业务 API 一律不可达。

与 `python -m http.server --directory WorkWeb` 等价，另外把
`/assets/ui/tokens.css` 映射到仓库公共真源 `web/ui/tokens.css`，
让静态预览与实例入口（`/assets/ui/tokens.css`，V2 静态挂载）读到
同一份 WorkWeb 色板。

用法：uv run --no-sync python WorkWeb/preview.py --port 8773
打开 http://127.0.0.1:8773/ui/ 。这里只验证演示，禁止用演示结果结算真实业务。
"""

from __future__ import annotations

import argparse
import http.server
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
PUBLIC_TOKENS = ROOT.parent / "web/ui/tokens.css"


class PreviewHandler(http.server.SimpleHTTPRequestHandler):
    """静态预览处理器：WorkWeb 目录 + 单一公共令牌映射。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, format, *args):  # noqa: A002 - signature from stdlib
        pass

    def translate_path(self, path):
        # 只映射这一个文件：预览目录里没有 /assets，实例入口下由 V2 静态挂载提供。
        clean = path.split("?", 1)[0].split("#", 1)[0]
        if clean == "/assets/ui/tokens.css":
            return str(PUBLIC_TOKENS)
        return super().translate_path(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="WorkWeb 静态预览（demo 数据，零实例请求）")
    parser.add_argument("--port", type=int, default=8773)
    parser.add_argument("--bind", default="127.0.0.1")
    args = parser.parse_args()
    server = http.server.ThreadingHTTPServer((args.bind, args.port), PreviewHandler)
    print(f"WorkWeb 静态预览 http://{args.bind}:{args.port}/ui/ （demo 数据，不发实例请求）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
