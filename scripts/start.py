"""One-click start: builds what is missing, starts the bank and says where to open it, on this computer and on a phone.

Started by 一键启动-Windows.bat or 一键启动-Mac.command (both run this with uv); on Linux: bash scripts/start.sh.

    --local     this computer only (no phone on the same Wi-Fi)
    --port N    the port to try first (default 8000; the next free one is used if it is taken)
    --rebuild   build the web app again even if a build exists

The AI model is used only when .env says so (LLM_ENABLED=true with a key); otherwise the built-in planner answers and
everything still works. Stop with Ctrl+C or by closing the window.
"""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
BACKEND = ROOT / "backend"


def say(zh: str, en: str) -> None:
    print(f"{zh}\n  {en}", flush=True)


def stop(zh: str, en: str) -> None:
    say("✗ " + zh, en)
    sys.exit(1)


def build_web_app(rebuild: bool) -> None:
    if (FRONTEND / "dist" / "index.html").exists() and not rebuild:
        return
    npm = shutil.which("npm")
    if not npm:
        stop("需要 Node.js 20 或更高版本来构建网页：请从 https://nodejs.org 或 https://npmmirror.com/mirrors/node 安装后重试。",
             "Node.js 20 or newer is needed to build the web app: install it from https://nodejs.org and try again.")
    say("→ 正在构建网页（第一次大约一两分钟）……", "Building the web app (a minute or two the first time)...")
    if not (FRONTEND / "node_modules").exists():
        subprocess.run([npm, "ci"], cwd=FRONTEND, check=True)
    subprocess.run([npm, "run", "build"], cwd=FRONTEND, check=True)


def free_port(first: int, host: str) -> int:
    for port in range(first, first + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    stop(f"端口 {first} 到 {first + 19} 都被占用了。", f"Ports {first} to {first + 19} are all in use.")
    return first


def running(first: int) -> str | None:
    """A copy already started (double-clicked twice): only one may use the data folder, so that one is opened."""
    for port in range(first, first + 20):
        try:
            with urllib.request.urlopen(f"http://localhost:{port}/api/health", timeout=0.3) as response:
                if b'"planner"' in response.read():
                    return f"http://localhost:{port}"
        except OSError:
            continue
    return None


def lan_address() -> str | None:
    """This computer's address on the Wi-Fi (connecting a UDP socket sends nothing)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            address = s.getsockname()[0]
        except OSError:
            return None
    return None if address.startswith("127.") else address


def open_when_ready(url: str) -> None:
    for _ in range(120):
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=1):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.5)


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the Central Union Bank demo.")
    parser.add_argument("--local", action="store_true", help="this computer only")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()

    if not (ROOT / ".env").exists():
        shutil.copyfile(ROOT / ".env.example", ROOT / ".env")
        say("→ 已根据 .env.example 创建 .env（未配置 AI 模型时由内置规划器回答，功能完整）。",
            "Created .env from .env.example (without an AI model the built-in planner answers; everything works).")
    build_web_app(args.rebuild)
    if already := running(args.port):
        say(f"中联银行演示已经在运行：{already}（已在浏览器中打开）。", f"The demo is already running at {already} (opened in the browser).")
        webbrowser.open(already)
        return

    host = "127.0.0.1" if args.local else "0.0.0.0"
    port = free_port(args.port, host)
    local = f"http://localhost:{port}"
    phone = None if args.local else lan_address()
    print()
    say("中联银行 · 小狐 已启动", "Central Union Bank is running")
    say(f"  电脑打开：{local}", f"  On this computer: {local}")
    if phone:
        say(f"  手机打开：http://{phone}:{port}  （手机和电脑连同一个 Wi-Fi；手机上用短信验证码，通行密钥只在电脑上可用）",
            f"  On a phone: http://{phone}:{port}  (same Wi-Fi; phones use the SMS code, passkeys work on the computer)")
        say("  Windows 若弹出防火墙提示，请选择“允许”。只在可信的网络中使用。",
            "  If Windows asks about the firewall, allow it. Use this only on a network you trust.")
    say("  进入后点“打开演示银行”，无需注册。按 Ctrl+C 或关闭窗口即可停止。",
        "  Press “Open the demo bank”: no sign-up. Ctrl+C or closing the window stops it.")
    print(flush=True)

    env = {**os.environ, "PUBLIC_BASE_URL": local, "EXTRA_HOSTS": phone or ""}
    if phone and not env.get("WECOM_APP_URL"):  # the WeCom bot's confirm links open on a phone on the same Wi-Fi
        env["WECOM_APP_URL"] = f"http://{phone}:{port}"
    threading.Thread(target=open_when_ready, args=(local,), daemon=True).start()
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", host, "--port", str(port)],
                              cwd=BACKEND, env=env)
    try:
        server.wait()
    except KeyboardInterrupt:
        server.terminate()
        server.wait()


if __name__ == "__main__":
    main()
