"""drydock-09 脚本共享支持：本地 uvicorn 子进程 / 登录 / 常量。

骨签：drydock-09-贯验未过禁抬坞态闸
尾签：drydock-09
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"

BONE_TAG = "drydock-09-贯验未过禁抬坞态闸"
TAIL_SIGN = "drydock-09"
GATE_CODE = "DD_F09_GATE_BLOCKED"
HAILAN_NAME = "海岚号"
HAILAN_IMO = "9870123"
HAILAN_SURVEY_NO = "EX-2026-077"
SEAWORTHY_TARGET = "适航"

FIVE_PAGES_IN_ORDER = [
    ("/exit-survey", "出坞贯验"),
    ("/ships", "船名册"),
    ("/seaworth-cert", "适航放行证"),
    ("/detention-vault", "扣留匣"),
    ("/dock-intake", "进坞申请"),
]


def free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


class LiveServer:
    """以独立子进程启动 uvicorn（真实 HTTP + 线程池 + 进程锁 + SQLite）。"""

    def __init__(
        self,
        port: int | None = None,
        data_dir: str | Path | None = None,
        log_path: str | Path | None = None,
    ) -> None:
        self.port = port or free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.data_dir = Path(data_dir) if data_dir else Path(
            tempfile.mkdtemp(prefix="drydock-dd-f09-srv-")
        )
        self.log_path = Path(log_path) if log_path else ROOT / "dd_f09_server.log"
        self.proc: subprocess.Popen[bytes] | None = None
        self._log_f: Any = None

    def __enter__(self) -> "LiveServer":
        self.data_dir.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["DRYDOCK_DATA"] = str(self.data_dir)
        py_path = str(BACKEND)
        if env.get("PYTHONPATH"):
            py_path = py_path + os.pathsep + env["PYTHONPATH"]
        env["PYTHONPATH"] = py_path
        env.setdefault("DRYDOCK_SESSION_SECRET", "drydock-dd-f09-script-secret-2026")
        self._log_f = open(self.log_path, "ab")  # noqa: SIM115
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--log-level",
                "warning",
            ],
            cwd=str(BACKEND),
            env=env,
            stdout=self._log_f,
            stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 45
        last_err: Exception | None = None
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"uvicorn 提前退出 rc={self.proc.returncode}，日志见 {self.log_path}"
                )
            try:
                resp = requests.get(self.base_url + "/login", timeout=2)
                if resp.status_code == 200:
                    return self
            except requests.RequestException as exc:
                last_err = exc
            time.sleep(0.25)
        raise RuntimeError(f"uvicorn 45s 内未就绪：{last_err}；日志见 {self.log_path}")

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        if self._log_f is not None:
            try:
                self._log_f.close()
            except Exception:
                pass


def login_session(
    base_url: str, username: str = "dispatcher", password: str = "drydock"
) -> requests.Session:
    sess = requests.Session()
    resp = sess.post(
        base_url + "/login",
        data={"username": username, "password": password},
        allow_redirects=False,
        timeout=15,
    )
    if resp.status_code != 303:
        raise RuntimeError(f"登录 {username} 失败：HTTP {resp.status_code}")
    return sess


def session_cookie(sess: requests.Session) -> str | None:
    return sess.cookies.get("session")


def write_json_report(path: str | Path, payload: dict[str, Any]) -> Path:
    path = Path(path)
    path.write_text(
        __import__("json").dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path
