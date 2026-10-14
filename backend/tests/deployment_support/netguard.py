"""Namespace firewall: a caught outbound failure remains a counted violation."""

import os
import socket
import subprocess
import time


def rules(destinations: list[tuple[str, int]], dns_ip: str | None = None) -> str:
    approved = []
    for host, port in destinations:
        address = socket.gethostbyname(host)
        socket.inet_aton(address)
        if not 1 <= port <= 65535:
            raise ValueError("Invalid allowlisted port")
        approved.append(f"ip daddr {address} tcp dport {port} accept")
    if dns_ip is not None:
        socket.inet_aton(dns_ip)
        approved.append(f"ip daddr {dns_ip} udp dport 53 accept")
    return "\n".join([
        "table inet tripilot_verification {",
        "counter denied {}",
        "set blocked4 { type ipv4_addr . inet_proto . inet_service; flags dynamic; }",
        "set blocked6 { type ipv6_addr . inet_proto . inet_service; flags dynamic; }",
        "set blockedicmp6 { type ipv6_addr . icmpv6_type; flags dynamic; }",
        "set blockedicmp4 { type ipv4_addr . icmp_type; flags dynamic; }",
        "chain output { type filter hook output priority 0; policy drop;",
        "oifname lo accept",
        "ct state established,related accept",
        # Link-local neighbor discovery is kernel control traffic, never a supplier request.
        "ip6 daddr { ff02::/16, fe80::/10 } meta l4proto ipv6-icmp accept",
        *approved,
        "meta l4proto { tcp, udp } add @blocked4 { ip daddr . meta l4proto . th dport }",
        "meta l4proto { tcp, udp } add @blocked6 { ip6 daddr . meta l4proto . th dport }",
        "meta l4proto ipv6-icmp add @blockedicmp6 { ip6 daddr . icmpv6 type }",
        "meta l4proto icmp add @blockedicmp4 { ip daddr . icmp type }",
        "counter name denied reject",
        "}", "}",
    ])


def denied_packets(document: dict) -> int:
    counters = [entry["counter"] for entry in document["nftables"]
                if "counter" in entry and entry["counter"].get("name") == "denied"]
    if len(counters) != 1:
        raise ValueError("Missing firewall denial counter")
    return counters[0]["packets"]


def main() -> None:
    destinations = [(host, int(port)) for host, port in
                    (item.rsplit(":", 1) for item in os.environ["ALLOW_TCP"].split(","))]
    subprocess.run(["nft", "-f", "-"], input=rules(destinations, os.environ["DNS_IP"]), text=True, check=True)
    # A route ensures even attempted IPv6 connections enter the inet OUTPUT hook.
    # Kernel rejection happens before neighbor discovery or transmission.
    addresses = subprocess.check_output(["ip", "-6", "-o", "addr", "show", "scope", "global"], text=True)
    if not addresses.strip():
        raise RuntimeError("IPv6 audit route unavailable")
    device = addresses.splitlines()[0].split()[1]
    subprocess.run(["ip", "-6", "route", "replace", "default", "dev", device], check=True)
    # This is a readiness marker only after kernel rules are installed.
    open("/tmp/firewall-ready", "w").close()
    while True:
        time.sleep(60)


if __name__ == "__main__":
    main()
