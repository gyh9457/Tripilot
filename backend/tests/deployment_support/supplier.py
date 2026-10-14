"""Strict protocol fixture with real TLS at the fixed production MCP hostname."""

import asyncio
import json
import os
import socket
import struct
from pathlib import Path

import uvicorn
from fastapi import Request
from fastapi.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings

from tests.browser_support.fake_services import create_app


def append_denial(reason: str) -> None:
    with (Path(os.environ["E2E_RESULTS_DIR"]) / "network-violations.jsonl").open("a") as output:
        output.write(json.dumps({"process": "supplier-dns", "reason": reason}) + "\n")


class DNS(asyncio.DatagramProtocol):
    """No recursive resolver: unknown hostnames are recorded and refused."""

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, packet, address):
        try:
            offset, labels = 12, []
            while packet[offset]:
                size = packet[offset]
                if size > 63:
                    raise ValueError("compressed DNS question unsupported")
                labels.append(packet[offset + 1:offset + 1 + size].decode("ascii"))
                offset += size + 1
            offset += 1
            question = packet[12:offset + 4]
            hostname = ".".join(labels).lower()
            kind, _ = struct.unpack("!HH", packet[offset:offset + 4])
            allowed = {"mcp.amap.com", "llm.tripilot.test", "tripilot.test", "fonts.googleapis.com", "fonts.gstatic.com"}
            if hostname in {"db", "redis"}:
                # Docker resolves live service aliases before forwarding here.
                # During the deliberate dependency outage these names are absent:
                # preserve NXDOMAIN rather than treating an internal retry as exfiltration.
                reply = packet[:2] + struct.pack("!HHHHH", 0x8183, 1, 0, 0, 0) + question
            elif hostname not in allowed:
                append_denial("unapproved DNS hostname: " + hostname)
                reply = packet[:2] + struct.pack("!HHHHH", 0x8183, 1, 0, 0, 0) + question
            elif kind == 1:
                ip = socket.inet_aton(os.environ["PROXY_IP" if hostname == "tripilot.test" else "FIXTURE_IP"])
                reply = (packet[:2] + struct.pack("!HHHHH", 0x8180, 1, 1, 0, 0) + question
                         + b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 10, 4) + ip)
            else:
                reply = packet[:2] + struct.pack("!HHHHH", 0x8180, 1, 0, 0, 0) + question
            self.transport.sendto(reply, address)
        except (ValueError, IndexError, UnicodeError, struct.error):
            append_denial("invalid DNS request")


app = create_app(gate_timeout=120, transport_security=TransportSecuritySettings(
    allowed_hosts=["mcp.amap.com", "mcp.amap.com:*", "fixture", "fixture:*", "127.0.0.1:*"],
    allowed_origins=["https://mcp.amap.com", "https://llm.tripilot.test"],
))


@app.middleware("http")
async def exact_hosts(request: Request, call_next):
    if request.url.hostname not in {"mcp.amap.com", "llm.tripilot.test", "fixture", "127.0.0.1"}:
        append_denial("unapproved supplier HTTP hostname")
        return JSONResponse(status_code=403, content={"error": "unapproved_hostname"})
    return await call_next(request)


async def main():
    await asyncio.get_running_loop().create_datagram_endpoint(DNS, local_addr=("0.0.0.0", 53))
    server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=443,
        ssl_certfile="/certs/server.pem", ssl_keyfile="/certs/server.key", access_log=False))
    await server.serve()


if __name__ == "__main__":
    asyncio.run(main())
