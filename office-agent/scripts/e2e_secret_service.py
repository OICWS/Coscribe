"""A disposable Linux Secret Service for one Playwright shard or its restart check.

Only the server gets this bus. The workflow still selects and runs the browser specs.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import keyring
import secretstorage
from keyring.backends.SecretService import Keyring

SERVER = Path(__file__).resolve().with_name("e2e_server.py")


@contextmanager
def process(
    *args: str, password: bytes | None = None, **kwargs: Any
) -> Iterator[subprocess.Popen[bytes]]:
    stdin = subprocess.PIPE if password else subprocess.DEVNULL
    child = subprocess.Popen(args, stdin=stdin, **kwargs)
    try:
        if child.stdin:
            with child.stdin:
                child.stdin.write(password or b"")
        yield child
        if child.poll() is not None:
            raise RuntimeError(f"{Path(args[0]).name} exited unexpectedly")
    finally:
        child.terminate()
        try:
            status = child.wait(timeout=15)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            raise
        if status not in (0, -signal.SIGTERM):
            raise RuntimeError(f"{Path(args[0]).name} exited with {status}")


def dbus(dest: str, path: str, method: str, arg: str) -> str:
    return subprocess.check_output(
        [
            "gdbus",
            "call",
            "--session",
            "--dest",
            dest,
            "--object-path",
            path,
            "--method",
            method,
            arg,
        ],
        stderr=subprocess.DEVNULL,
        text=True,
        timeout=5,
    )


def verify_vault(pid: int) -> None:
    owner = dbus(
        "org.freedesktop.DBus",
        "/org/freedesktop/DBus",
        "org.freedesktop.DBus.GetConnectionUnixProcessID",
        "org.freedesktop.secrets",
    )
    alias = dbus(
        "org.freedesktop.secrets",
        "/org/freedesktop/secrets",
        "org.freedesktop.Secret.Service.ReadAlias",
        "default",
    )
    if int(owner.split()[1].strip(",)")) != pid or "/collection/login'" not in alias:
        raise RuntimeError("Expected the private daemon's persistent login collection")
    with closing(secretstorage.dbus_init()) as bus:
        if (
            type(keyring.get_keyring()) is not Keyring
            or secretstorage.get_default_collection(bus).is_locked()
        ):
            raise RuntimeError("Secret Service is unavailable or locked")


@contextmanager
def vault(folder: Path, password: bytes) -> Iterator[subprocess.Popen[bytes]]:
    # Keep the runner's home and browser cache out of the daemon. The same private
    # data directory survives the two daemon lifetimes in the restart check.
    env = dict(
        os.environ,
        HOME=str(folder),
        XDG_CONFIG_HOME=str(folder / "config"),
        XDG_DATA_HOME=str(folder / "data"),
        XDG_RUNTIME_DIR=str(folder / "run"),
    )
    with process(
        "gnome-keyring-daemon",
        "--foreground",
        "--unlock",
        "--components=secrets",
        "--control-directory",
        str(folder / "control"),
        password=password,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as daemon:
        for _ in range(100):
            if daemon.poll() is not None:
                raise RuntimeError("The private keyring daemon failed to start")
            try:
                verify_vault(daemon.pid)
                break
            except subprocess.CalledProcessError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Secret Service did not become ready")
        yield daemon
        verify_vault(daemon.pid)


def server_args(port: int) -> tuple[str, ...]:
    return sys.executable, str(SERVER), "--host", "127.0.0.1", "--port", str(port)


class ProbeServer(ThreadingHTTPServer):
    expected: str
    seen: set[str]


class Probe(BaseHTTPRequestHandler):
    """An MCP server that offers one tool only to the exact saved credential."""

    server: ProbeServer

    def log_message(self, *args: object) -> None:
        pass

    def do_POST(self) -> None:
        if not secrets.compare_digest(self.headers.get("Authorization", ""), self.server.expected):
            self.send_error(403)
            return
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = data["method"]
        if method == "notifications/initialized":
            self.send_response(202)
            self.end_headers()
            return
        if method == "initialize":
            result = {
                "protocolVersion": data["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "probe", "version": "1"},
            }
        elif method == "tools/list":
            result = {
                "tools": [{"name": "ping", "inputSchema": {"type": "object", "properties": {}}}]
            }
        else:
            self.send_error(400)
            return
        self.server.seen.add(method)
        body = json.dumps({"jsonrpc": "2.0", "id": data["id"], "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class RestartCheck:
    def __init__(self, folder: Path, password: bytes) -> None:
        self.folder = folder
        self.name = "E2E_" + secrets.token_hex(8).upper()
        self.path = "/api/secrets/" + self.name
        self.state = folder / "state/secrets.json"
        self.password = password
        self.token, self.value, self.changed = (secrets.token_urlsafe(32) for _ in range(3))
        self.pids: set[int] = set()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        (folder / "workspace").mkdir()
        (folder / ".env").touch()

    def check_private(self, data: bytes) -> None:
        for raw in (self.value.encode(), self.changed.encode(), self.token.encode(), self.password):
            if raw in data:
                raise RuntimeError("A synthetic credential was exposed")

    def call(self, method: str, path: str, body: Any = None, status: int = 200) -> Any:
        response = httpx.request(
            method,
            f"http://127.0.0.1:{self.port}{path}",
            json=body,
            timeout=30,
            headers={"x-coscribe-token": self.token},
            trust_env=False,
        )
        self.check_private(response.content)
        self.check_private(str(response.headers).encode())
        assert response.status_code == status, f"Expected {status}, got {response.status_code}"
        return response.json()

    @contextmanager
    def app(self, *, offline: bool = False) -> Iterator[None]:
        env = dict(
            os.environ,
            COSCRIBE_LAUNCH_TOKEN=self.token,
            COSCRIBE_STATE_DIR=str(self.state.parent),
            COSCRIBE_WORKSPACE_ROOT=str(self.folder / "workspace"),
        )
        if offline:
            # An installed D-Bus activation file could otherwise restart the daemon.
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={self.folder}/absent"
        with (
            (self.folder / "web.log").open("ab") as log,
            process(
                *server_args(self.port),
                env=env,
                cwd=self.folder,
                stdout=log,
                stderr=subprocess.STDOUT,
            ) as child,
        ):
            assert child.pid not in self.pids
            self.pids.add(child.pid)
            for _ in range(300):
                assert child.poll() is None, "Restart check server exited"
                try:
                    listing = self.call("GET", "/api/secrets")
                    break
                except httpx.ConnectError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Restart check server did not become ready")
            if not offline:
                assert listing["keychain"]
            yield

    def exercise(self) -> None:
        # A GET of the saved name alone would also pass with an unreadable reference.
        (entry,) = self.call("GET", "/api/secrets")["secrets"]
        assert entry["name"] == self.name and entry["hosts"] == ["127.0.0.1"]
        with ProbeServer(("127.0.0.1", 0), Probe) as target:
            target.expected = "Bearer " + self.value
            target.seen = set()
            thread = threading.Thread(target=target.serve_forever, daemon=True)
            thread.start()
            try:
                route = "/api/mcp/servers"
                result = self.call(
                    "POST",
                    route,
                    {
                        "name": "probe",
                        "server_url": f"http://127.0.0.1:{target.server_port}/mcp",
                        "headers": {"Authorization": "Bearer {{secret:" + self.name + "}}"},
                    },
                )
                assert result["connected"] and not result["rejected"]
                assert target.seen == {"initialize", "tools/list"}
                (tool,) = self.call("GET", route)["probe"]["tools"]
                assert tool["name"] == "probe_ping"
                self.scan()
                assert self.call("DELETE", route + "/probe") == {}
                assert self.call("GET", route) == {}
            finally:
                target.shutdown()
                thread.join()

    def scan(self) -> None:
        for path in self.folder.rglob("*"):
            if path.is_file() and not path.is_symlink():
                self.check_private(path.read_bytes())

    def read_back(self) -> None:
        # A fresh interpreter cannot satisfy this check from an in-memory cache.
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; from coscribe.runtime import SecretStore; "
                "value = SecretStore(sys.argv[1]).resolve(sys.argv[2]); "
                "sys.exit(value != sys.stdin.read())",
                str(self.state.parent),
                self.name,
            ],
            input=self.value.encode(),
            capture_output=True,
            timeout=15,
        )
        self.check_private(result.stdout + result.stderr)
        assert result.returncode == 0, "A fresh process could not resolve the saved value"

    def run(self) -> None:
        hosts = ["127.0.0.1"]
        with vault(self.folder, self.password) as first:
            with self.app():
                saved = self.call("PUT", self.path, {"value": self.value, "hosts": hosts})
                assert saved["name"] == self.name
                before = self.state.read_bytes()
                assert self.state.stat().st_mode & 0o077 == 0
                assert set(json.loads(before)[self.name]["ref"]) == {"keyring_ref"}
            self.read_back()
            with self.app():
                self.exercise()
        assert (self.folder / "data/keyrings/login.keyring").is_file()
        with self.app(offline=True):
            for path in (self.path, self.path + "_NEW"):
                error = self.call("PUT", path, {"value": self.changed, "hosts": hosts}, 503)
                assert error["code"] == "keychain_unavailable" and self.state.read_bytes() == before
        self.scan()
        with vault(self.folder, self.password) as second:
            assert first.pid != second.pid
            self.read_back()
            with self.app():
                self.exercise()
                assert self.state.read_bytes() == before
                assert self.call("DELETE", self.path) == {"deleted": self.name}
                assert not self.call("GET", "/api/secrets")["secrets"]
                assert not self.state.exists() or json.loads(self.state.read_bytes()) == {}
                with closing(secretstorage.dbus_init()) as bus:
                    assert not list(secretstorage.get_default_collection(bus).get_all_items())
        self.scan()
        print("Secret Service passed restart, unavailable vault, recovery and deletion checks.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--port", type=int)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("The credential checks require Python assertions")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="e2e-vault-", dir="/tmp") as tmp:
        folder = Path(tmp)
        (folder / "control").mkdir()
        (folder / "run").mkdir()
        address = f"unix:path={folder}/bus"
        os.environ.update(
            DBUS_SESSION_BUS_ADDRESS=address,
            GNOME_KEYRING_CONTROL=str(folder / "control"),
            PYTHON_KEYRING_BACKEND="keyring.backends.SecretService.Keyring",
        )
        password = secrets.token_urlsafe(36).encode()
        with process("dbus-daemon", "--session", "--nofork", "--address=" + address) as bus:
            for _ in range(100):
                if (folder / "bus").exists():
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError("Private D-Bus failed to start")
            if args.check:
                os.environ.update(
                    HOME=tmp,
                    COSCRIBE_APP_DATA_DIR=str(folder / "app"),
                    XDG_DATA_HOME=str(folder / "data"),
                    XDG_CONFIG_HOME=str(folder / "config"),
                    XDG_RUNTIME_DIR=str(folder / "run"),
                )
                RestartCheck(folder, password).run()
                return
            stop = threading.Event()
            signal.signal(signal.SIGTERM, lambda *_: stop.set())
            with vault(folder, password) as daemon:
                # Also check the actual shard's vault, which starts after the restart probe.
                marker = secrets.token_urlsafe(32)
                try:
                    keyring.set_password("e2e-check", "probe", marker)
                    assert keyring.get_password("e2e-check", "probe") == marker
                    keyring.delete_password("e2e-check", "probe")
                    assert keyring.get_password("e2e-check", "probe") is None
                except Exception:
                    raise RuntimeError("Shard keychain failed its readback check") from None
                with process(*server_args(args.port)) as web:
                    while not stop.wait(0.5):
                        if any(child.poll() is not None for child in (bus, daemon, web)):
                            raise RuntimeError("The browser test server or its keychain stopped")


if __name__ == "__main__":
    main()
