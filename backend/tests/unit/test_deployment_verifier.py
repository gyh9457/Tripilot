"""Behavioral checks for fail-closed deployment fixture isolation."""

import asyncio
import importlib.util
from pathlib import Path

import pytest

from tests.deployment_support.netguard import denied_packets, rules

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("deployment_verifier", ROOT / "scripts/verify-deployment.py")
assert SPEC is not None and SPEC.loader is not None
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)


def test_caught_outbound_denial_fails_entire_run(tmp_path):
    with pytest.raises(RuntimeError, match="firewall"):
        verifier.check_evidence(tmp_path, {"api": 1}, {"calls": ["real-call"]})


def test_browser_or_dns_denial_survives_application_recovery(tmp_path):
    (tmp_path / "network-violations.jsonl").write_text('{"reason":"blocked"}\n')
    with pytest.raises(RuntimeError, match="DNS"):
        verifier.check_evidence(tmp_path, {"api": 0}, {"calls": ["real-call"]})


def test_unknown_protocol_or_no_calls_cannot_pass(tmp_path):
    with pytest.raises(RuntimeError, match="protocol"):
        verifier.check_evidence(tmp_path, {"api": 0}, {"calls": ["real-call"], "violations": ["unknown tool"]})
    with pytest.raises(RuntimeError, match="No real"):
        verifier.check_evidence(tmp_path, {"api": 0}, {"calls": []})


def test_missing_audit_counter_is_not_zero():
    with pytest.raises(ValueError, match="Missing"):
        denied_packets({"nftables": []})
    assert denied_packets({"nftables": [{"counter": {"name": "denied", "packets": 4}}]}) == 4


def test_namespace_allowlist_is_destination_and_port_specific(monkeypatch):
    monkeypatch.setattr("socket.gethostbyname", lambda host: "172.20.241.10")
    firewall = rules([("fixture", 443)])
    assert "ip daddr 172.20.241.10 tcp dport 443 accept" in firewall
    assert "counter name denied reject" in firewall
    assert "table inet" in firewall  # Covers IPv4 and IPv6.
    with pytest.raises(ValueError, match="port"):
        rules([("fixture", 65536)])


def test_inherited_provider_keys_are_not_forwarded(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "private")
    monkeypatch.setenv("HTTP_PROXY", "private")
    monkeypatch.setenv("DATABASE_URL", "private")
    assert not {"LLM_API_KEY", "HTTP_PROXY", "DATABASE_URL"} & verifier.sanitized_environment().keys()


def test_private_env_is_rejected_without_reading_contents(tmp_path):
    (tmp_path / "backend").mkdir()
    (tmp_path / "frontend").mkdir()
    (tmp_path / "backend/.env").write_text("never read")
    with pytest.raises(RuntimeError, match="Private environment"):
        verifier.private_environment_check(tmp_path)


def test_unknown_dns_is_refused_and_persisted_even_if_caller_ignores_it(tmp_path, monkeypatch):
    import struct

    from tests.deployment_support.supplier import DNS

    monkeypatch.setenv("E2E_RESULTS_DIR", str(tmp_path))
    replies = []
    class Transport(asyncio.DatagramTransport):
        def sendto(self, packet, address=None):
            replies.append(packet)

    server = DNS()
    server.connection_made(Transport())
    question = b"\x07unknown\x07example\x00" + struct.pack("!HH", 1, 1)
    packet = b"\x12\x34" + struct.pack("!HHHHH", 0x0100, 1, 0, 0, 0) + question
    server.datagram_received(packet, ("127.0.0.1", 1234))
    assert replies[0][3] & 15 == 3  # NXDOMAIN, no recursive lookup.
    with pytest.raises(RuntimeError, match="DNS"):
        verifier.check_evidence(tmp_path, {"api": 0}, {"calls": ["real-call"]})


def test_overlay_reserves_proxy_address_and_keeps_normal_runtime_commands(tmp_path):
    import yaml

    private = tmp_path / "private"
    private.mkdir()
    results = tmp_path / "results"
    results.mkdir()
    run = verifier.Run(private, results, "abcdef123456")
    verifier.overlay(run, "fixture:test", "browser:test", 24, (30443, 30080))
    document = yaml.load((private / "overlay.yml").read_text(), Loader=yaml.BaseLoader)
    services = document["services"]
    assert services["proxy-guard"]["networks"]["edge"]["ipv4_address"] == "172.24.240.2"
    assert services["browser-guard"]["networks"]["edge"]["ipv4_address"] == "172.24.240.3"
    assert services["api-guard"]["networks"]["edge"]["ipv4_address"] == "172.24.240.4"
    assert "api-edge" in services["api-guard"]["networks"]["edge"]["aliases"]
    for service in ("api", "worker", "frontend", "migrate"):
        assert "command" not in services[service]
        assert "image" not in services[service]
        assert "APP_ENV" not in services[service].get("environment", {})
    assert services["api-guard"]["environment"]["ALLOW_TCP"].endswith("172.24.241.10:443")
    assert document["networks"]["outbound"]["enable_ipv6"] == "true"


def test_entry_dns_uses_proxy_ipv4_and_does_not_advertise_ipv6(tmp_path, monkeypatch):
    import socket
    import struct

    from tests.deployment_support.supplier import DNS

    monkeypatch.setenv('E2E_RESULTS_DIR', str(tmp_path))
    monkeypatch.setenv('PROXY_IP', '172.24.240.2')
    monkeypatch.setenv('FIXTURE_IP', '172.24.241.10')
    replies = []

    class Transport(asyncio.DatagramTransport):
        def sendto(self, packet, address=None):
            replies.append(packet)

    server = DNS()
    server.connection_made(Transport())
    for kind in (1, 28):
        question = b'\x08tripilot\x04test\x00' + struct.pack('!HH', kind, 1)
        server.datagram_received(b'\x12\x34' + struct.pack('!HHHHH', 0x100, 1, 0, 0, 0) + question, ('127.0.0.1', 1))
    assert replies[0][-4:] == socket.inet_aton('172.24.240.2')
    assert struct.unpack('!H', replies[1][6:8])[0] == 0
    assert not (tmp_path / 'network-violations.jsonl').exists()


def test_dns_exception_only_reaches_audited_fixture():
    firewall = rules([], '172.24.241.10')
    assert 'ip daddr 172.24.241.10 udp dport 53 accept' in firewall
    assert 'counter name denied reject' in firewall
    with pytest.raises(OSError):
        rules([], 'not-an-ip')


def test_stopped_internal_dependency_dns_stays_nxdomain_without_exfiltration_alert(tmp_path, monkeypatch):
    import struct

    from tests.deployment_support.supplier import DNS

    monkeypatch.setenv('E2E_RESULTS_DIR', str(tmp_path))
    replies = []

    class Transport(asyncio.DatagramTransport):
        def sendto(self, packet, address=None):
            replies.append(packet)

    server = DNS()
    server.connection_made(Transport())
    for host in (b'db', b'redis'):
        question = bytes([len(host)]) + host + b'\x00' + struct.pack('!HH', 1, 1)
        server.datagram_received(b'\x12\x34' + struct.pack('!HHHHH', 0x100, 1, 0, 0, 0) + question, ('127.0.0.1', 1))
    assert all(packet[3] & 15 == 3 for packet in replies)
    assert not (tmp_path / 'network-violations.jsonl').exists()
