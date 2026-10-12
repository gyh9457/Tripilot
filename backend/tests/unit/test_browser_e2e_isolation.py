"""Network guard checks execute in children so process patches never leak into pytest."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]


def run_child(code, tmp_path):
    env = os.environ.copy()
    env.update(E2E_ALLOWED_PORTS="32101,32102,32103,32104,32105", E2E_RESULTS_DIR=str(tmp_path))
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


@pytest.mark.parametrize(
    "call",
    [
        "socket.getaddrinfo('mcp.amap.com', 443)",
        "socket.gethostbyname('api.openai.com')",
        "socket.getnameinfo(('8.8.8.8', 443), socket.NI_NUMERICHOST | socket.NI_NUMERICSERV)",
        "socket.socket().connect(('8.8.8.8', 443))",
        "socket.socket().connect_ex(('127.0.0.1', 443))",
        "socket.socket(socket.AF_INET6).connect(('::1', 32101))",
        "socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b'x', ('8.8.8.8', 53))",
    ],
)
def test_blocked_attempt_is_recorded_even_when_caught(tmp_path, call):
    result = run_child(
        f"""
import socket
from tests.browser_support.guard import install_from_env
install_from_env()
try:
    {call}
except PermissionError:
    pass
else:
    raise AssertionError('outbound attempt was allowed')
""",
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    records = [
        json.loads(line)
        for line in (tmp_path / "network-violations.jsonl").read_text().splitlines()
    ]
    assert len(records) == 1
    assert records[0]["operation"]


def test_real_local_connection_and_server_reply_are_allowed(tmp_path):
    result = run_child(
        """
import os, socket
listener = socket.socket()
listener.bind(('127.0.0.1', 0))
listener.listen()
os.environ['E2E_ALLOWED_PORTS'] = str(listener.getsockname()[1])
from tests.browser_support.guard import install_from_env
install_from_env()
client = socket.create_connection(listener.getsockname())
peer, _ = listener.accept()
peer.sendall(b'ok')
assert client.recv(2) == b'ok'
client.close(); peer.close(); listener.close()
""",
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "network-violations.jsonl").exists()


VALID_ENV = """
os.environ.update(E2E_RUN_ID='abc123', E2E_FAKE_PORT='32101', E2E_API_PORT='32102',
 E2E_FRONTEND_PORT='32103', E2E_PG_PORT='32104', E2E_REDIS_PORT='32105',
 DATABASE_URL='postgresql+asyncpg://tripilot:tripilot@127.0.0.1:32104/tripilot_e2e_abc123',
 REDIS_URL='redis://127.0.0.1:32105/0', LLM_BASE_URL='http://127.0.0.1:32101/v1',
 LLM_API_KEY='e2e-only', AMAP_MCP_KEY='e2e-only', JWT_SECRET='e2e-only-not-production',
 COOKIE_SECURE='false', FRONTEND_URL='http://127.0.0.1:32103',
 OTEL_ENABLED='false', OTEL_METRICS_ENABLED='false', LITELLM_LOCAL_MODEL_COST_MAP='True')
"""


@pytest.mark.parametrize(
    "override",
    [
        "",
        "DATABASE_URL='postgresql+asyncpg://tripilot:tripilot@127.0.0.1:32104/tripilot_dev'",
        "LLM_BASE_URL=''",
        "REDIS_URL='redis://127.0.0.1:6379/0'",
        "AMAP_MCP_KEY='real-key'",
    ],
)
def test_environment_accepts_only_generated_resources(tmp_path, override):
    code = "import os\n" + VALID_ENV
    if override:
        code += f"os.environ.update({override})\n"
    code += "from tests.browser_support.bootstrap import validate_environment\n"
    code += (
        "validate_environment()\n"
        if not override
        else "try:\n    validate_environment()\nexcept ValueError:\n    pass\nelse:\n    raise AssertionError('unsafe environment accepted')\n"
    )
    result = run_child(code, tmp_path)
    assert result.returncode == 0, result.stderr


def test_private_environment_file_refused(tmp_path):
    checkout = tmp_path / "checkout"
    (checkout / "backend").mkdir(parents=True)
    (checkout / "frontend").mkdir()
    (checkout / "frontend" / ".env.production.local").write_text("SECRET=never-print")
    result = run_child(
        f"""
from pathlib import Path
from tests.browser_support.bootstrap import refuse_private_env_files
try:
    refuse_private_env_files(Path({str(checkout)!r}))
except ValueError as exc:
    assert 'never-print' not in str(exc)
else:
    raise AssertionError('private env accepted')
""",
        tmp_path,
    )
    assert result.returncode == 0, result.stderr


def test_dns_is_blocked_before_resolver_and_diagnostics_omit_credentials(tmp_path):
    result = run_child(
        """
import socket
from tests.browser_support.guard import install_from_env
def unexpected_lookup(*args, **kwargs):
    raise AssertionError('resolver ran')
socket.getaddrinfo = unexpected_lookup
install_from_env()
try:
    socket.getaddrinfo('secret-key@external.example', 443)
except PermissionError:
    pass
else:
    raise AssertionError('external resolution permitted')
""",
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert "secret-key" not in (tmp_path / "network-violations.jsonl").read_text()


def test_asyncio_local_wakeup_sockets_are_allowed(tmp_path):
    result = run_child(
        """
from tests.browser_support.guard import install_from_env
install_from_env()
import asyncio
async def work():
    return 42
assert asyncio.run(work()) == 42
""",
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "network-violations.jsonl").exists()


def test_connected_tcp_sendmsg_and_accepted_reply_are_allowed(tmp_path):
    result = run_child(
        """
import os, socket
listener = socket.socket()
listener.bind(('127.0.0.1', 0))
listener.listen()
os.environ['E2E_ALLOWED_PORTS'] = str(listener.getsockname()[1])
from tests.browser_support.guard import install_from_env
install_from_env()
client = socket.create_connection(listener.getsockname())
peer, _ = listener.accept()
client.sendmsg([b're', b'quest'])
assert peer.recv(7) == b'request'
peer.sendmsg([b're', b'ply'])
assert client.recv(5) == b'reply'
client.close(); peer.close(); listener.close()
""",
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "network-violations.jsonl").exists()


@pytest.mark.parametrize("socket_type", ["SOCK_STREAM", "SOCK_DGRAM"])
def test_sendmsg_with_explicit_destination_is_blocked(tmp_path, socket_type):
    result = run_child(
        f"""
import socket
from tests.browser_support.guard import install_from_env
install_from_env()
sock = socket.socket(socket.AF_INET, socket.{socket_type})
try:
    sock.sendmsg([b'never-sent'], [], 0, ('127.0.0.1', 32101))
except PermissionError:
    pass
else:
    raise AssertionError('explicit destination permitted')
""",
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "network-violations.jsonl").exists()
