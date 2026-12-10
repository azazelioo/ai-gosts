import argparse
import multiprocessing
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from app.utils.paths import (
    get_cache_dir,
    get_data_dir,
    get_exe_dir,
    is_frozen,
    seed_bundled_storage,
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000


def _configure_console_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def configure_runtime_env() -> None:
    load_env_file(get_data_dir() / ".env")
    load_env_file(get_exe_dir() / ".env")

    os.environ.setdefault("LOCAL_CHAT_BASE_URL", "http://127.0.0.1:11434")

    if is_frozen() or os.getenv("APP_DATA_DIR", "").strip():
        cache_dir = get_cache_dir()
        fastembed_dir = cache_dir / "fastembed"
        hf_dir = cache_dir / "huggingface"
        fastembed_dir.mkdir(parents=True, exist_ok=True)
        hf_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("FASTEMBED_CACHE_PATH", str(fastembed_dir))
        os.environ.setdefault("HF_HOME", str(hf_dir))

    if is_frozen() and not os.getenv("SSL_CERT_FILE"):
        try:
            import certifi

            os.environ["SSL_CERT_FILE"] = certifi.where()
        except Exception:
            pass


def find_free_port(host: str, preferred_port: int, max_attempts: int = 20) -> int:
    for port in range(preferred_port, preferred_port + max_attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def wait_and_open_browser(url: str, open_browser: bool, timeout: float = 30.0) -> None:
    health_url = f"{url}/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with opener.open(health_url, timeout=1.5) as resp:
                if resp.status == 200:
                    print(f"\nПриложение запущено: {url}", flush=True)
                    print("Закройте это окно (или нажмите Ctrl+C), чтобы остановить сервер.\n", flush=True)
                    if open_browser:
                        webbrowser.open(url)
                    return
        except Exception:
            time.sleep(0.3)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Document Formatter desktop launcher")
    parser.add_argument("--host", default=os.getenv("APP_HOST", DEFAULT_HOST))
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--no-browser", action="store_true")
    return parser.parse_args()


def main() -> int:
    _configure_console_utf8()
    args = parse_args()
    configure_runtime_env()
    seed_bundled_storage()

    env_port = os.getenv("APP_PORT", "").strip()
    if args.port is not None:
        port = args.port
    elif env_port.isdigit():
        port = int(env_port)
    else:
        port = find_free_port(args.host, DEFAULT_PORT)

    open_browser = not args.no_browser and os.getenv("APP_NO_BROWSER", "").strip().lower() not in {"1", "true", "yes"}
    browser_host = "127.0.0.1" if args.host in {"0.0.0.0", "::"} else args.host
    url = f"http://{browser_host}:{port}"

    print("Запуск Document Formatter...", flush=True)
    if is_frozen():
        print(f"Каталог данных: {get_data_dir()}", flush=True)

    import uvicorn

    from app.main import app

    watcher = threading.Thread(
        target=wait_and_open_browser,
        args=(url, open_browser),
        daemon=True,
    )
    watcher.start()

    config = uvicorn.Config(
        app=app,
        host=args.host,
        port=port,
        log_level="info",
    )
    server = uvicorn.Server(config)
    server.run()
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(0)
    except Exception as exc:
        print(f"\nОшибка запуска: {exc}", file=sys.stderr, flush=True)
        if is_frozen() and sys.stdin and sys.stdin.isatty():
            input("Нажмите Enter для выхода...")
        raise SystemExit(1)
