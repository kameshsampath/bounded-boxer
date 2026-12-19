#!/usr/bin/env python3
"""
Dynamic 10000+ Free Port Allocator (`scripts/ports.py`).

Allocates collision-free local TCP ports in the 18000+ range and persists them
to /tmp/bounded-boxer-ports.json so all Acts and tools share consistent ports.

Usage as module:
    from scripts.ports import get_ports
    ports = get_ports()  # {"EXFIL_PORT": 18080, "OPENSANDBOX_PORT": 18090}

Usage as CLI:
    python3 scripts/ports.py              # prints shell exports
    python3 scripts/ports.py EXFIL_PORT   # prints single port number
"""

from __future__ import annotations

import json
import os
import socket
import sys
from pathlib import Path

PORTS_FILE = Path(os.environ.get("PORTS_STATE_FILE", "/tmp/bounded-boxer-ports.json"))
DEFAULTS = {
    "EXFIL_PORT": 18080,
    "OPENSANDBOX_PORT": 18090,
    "AGENTGATEWAY_PORT": 18400,
}


def find_free_port(start: int) -> int:
    for port in range(start, start + 500):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return start


def get_ports() -> dict[str, int]:
    saved: dict[str, int] = {}
    if PORTS_FILE.exists():
        try:
            saved = json.loads(PORTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            saved = {}

    ports: dict[str, int] = {}
    for key, default_start in DEFAULTS.items():
        env_val = os.environ.get(key)
        if env_val and env_val.isdigit():
            ports[key] = int(env_val)
        elif key in saved and isinstance(saved[key], int):
            ports[key] = saved[key]
        else:
            ports[key] = find_free_port(default_start)

    PORTS_FILE.write_text(json.dumps(ports, indent=2), encoding="utf-8")
    return ports


def main() -> int:
    ports = get_ports()
    if len(sys.argv) > 1:
        key = sys.argv[1]
        if key in ports:
            print(ports[key])
            return 0
        print(f"Unknown port key: {key}", file=sys.stderr)
        return 1

    for k, v in ports.items():
        print(f"export {k}={v}")
    print(f"export OPENSANDBOX_URL=http://127.0.0.1:{ports['OPENSANDBOX_PORT']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
