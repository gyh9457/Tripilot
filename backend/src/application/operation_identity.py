"""Stable semantic fingerprints; distinct operation IDs never merge by content."""
import hashlib
import json


def fingerprint(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
