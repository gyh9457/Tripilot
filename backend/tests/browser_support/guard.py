"""Fail closed before DNS or outbound sockets; accepted TCP replies remain untouched.

AF_UNIX is allowed for asyncio's local wakeup sockets. No IP datagram transport is
needed by these services. This guard is scoped to Python sockets, not an OS sandbox.
"""

import json
import os
import socket
import time
from pathlib import Path

_installed = False


def install_from_env() -> None:
    global _installed
    if _installed:
        return
    ports = {int(value) for value in os.environ["E2E_ALLOWED_PORTS"].split(",")}
    if not ports or any(port < 1 or port > 65535 for port in ports):
        raise ValueError("E2E_ALLOWED_PORTS must contain valid allocated ports")
    results = Path(os.environ["E2E_RESULTS_DIR"])
    results.mkdir(parents=True, exist_ok=True)
    violations = results / "network-violations.jsonl"

    def deny(operation, port=None):
        # Deliberately omit hostname/address: malformed destinations can contain credentials.
        record = {
            "operation": operation,
            "port": port if isinstance(port, int) else None,
            "pid": os.getpid(),
            "time": time.time(),
        }
        with violations.open("a", encoding="utf-8") as output:
            output.write(json.dumps(record) + "\n")
        raise PermissionError(f"Browser E2E blocked network operation: {operation}")

    def check(operation, host, port=None):
        if host not in ("127.0.0.1", b"127.0.0.1"):
            deny(operation, port)
        if port is not None and (not isinstance(port, int) or port not in ports):
            deny(operation, port)

    original_getaddrinfo = socket.getaddrinfo

    def getaddrinfo(host, port, *args, **kwargs):
        check("getaddrinfo", host, port)
        return original_getaddrinfo(host, port, *args, **kwargs)

    socket.getaddrinfo = getaddrinfo
    for name in ("gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
        original = getattr(socket, name)

        def lookup(host, _original=original, _name=name):
            check(_name, host)
            return _original(host)

        setattr(socket, name, lookup)

    original_getnameinfo = socket.getnameinfo

    def getnameinfo(address, flags):
        check("getnameinfo", address[0], address[1])
        return original_getnameinfo(address, flags)

    socket.getnameinfo = getnameinfo

    for name in ("connect", "connect_ex", "sendto", "sendmsg"):
        if not hasattr(socket.socket, name):
            continue
        original = getattr(socket.socket, name)

        def outbound(sock, *args, _original=original, _name=name, **kwargs):
            if sock.family != socket.AF_UNIX:
                if sock.family != socket.AF_INET or sock.type != socket.SOCK_STREAM:
                    deny(_name)
                if _name == "sendmsg":
                    if len(args) >= 4 or "address" in kwargs:
                        deny(_name)
                    # CPython asyncio gathers writes with sendmsg. connect/connect_ex
                    # already validated outgoing peers; accepted replies use ephemeral ports.
                    check(_name, sock.getpeername()[0])
                elif _name == "sendto":
                    deny(_name)
                else:
                    address = args[0]
                    check(_name, address[0], address[1])
            return _original(sock, *args, **kwargs)

        setattr(socket.socket, name, outbound)
    _installed = True
