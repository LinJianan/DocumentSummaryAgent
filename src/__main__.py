from __future__ import annotations

import argparse

from src import gui, web_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Document Summary Agent")
    parser.add_argument("--gui", action="store_true", help="启动 Tkinter 桌面界面")
    parser.add_argument("--host", default=web_app.HOST, help="Web 服务监听地址")
    parser.add_argument("--port", default=web_app.PORT, type=int, help="Web 服务端口")
    parser.add_argument("--no-open", action="store_true", help="启动 Web 服务后不自动打开浏览器")
    args = parser.parse_args()

    if args.gui:
        gui.main()
    else:
        web_app.main(host=args.host, port=args.port, open_browser=not args.no_open)


if __name__ == "__main__":
    main()
