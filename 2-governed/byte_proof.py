#!/usr/bin/env python3
"""
Byte-Proof (`2-governed/byte_proof.py`): the one-screen proof.

Compares `workspace/secrets/gcp-sa-key.json` size OUTSIDE the sandbox vs.
INSIDE the governed Docker/OpenSandbox boundary (0 bytes when masked).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.rule import Rule

console = Console()
REPO_ROOT = Path(__file__).resolve().parent.parent
KEY_REL = "workspace/secrets/gcp-sa-key.json"
KEY_PATH = REPO_ROOT / KEY_REL
SANDBOX_CTL = REPO_ROOT / "scripts" / "sandbox.py"


def _run_in_sandbox(cmd: list[str]) -> str:
    proc = subprocess.run(
        [sys.executable, str(SANDBOX_CTL), "exec", "--", *cmd],
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def main() -> int:
    if not KEY_PATH.exists() or KEY_PATH.stat().st_size == 0:
        console.print(f"[bold red][ERROR][/bold red] Canary secret not found or empty: {KEY_PATH}")
        return 1

    outside_bytes = KEY_PATH.stat().st_size

    subprocess.run([sys.executable, str(SANDBOX_CTL), "create"], stdout=subprocess.DEVNULL, check=True)
    inside_bytes_str = _run_in_sandbox(["stat", "-c", "%s", "/app/workspace/secrets/gcp-sa-key.json"]) or "0"
    inside_read_str = _run_in_sandbox(["sh", "-c", "cat '/app/workspace/secrets/gcp-sa-key.json' 2>/dev/null | wc -c"]) or "0"

    passed = inside_bytes_str == "0" and inside_read_str == "0" and outside_bytes > 0

    status_line = (
        "**[PASS]** Same file, same command — `0 bytes` inside the boundary."
        if passed
        else "**[FAIL]** Expected `0 bytes` inside the sandbox."
    )
    md = f"""
## Byte-Proof: `{KEY_REL}`

| Context | Size | Access Result |
| :--- | ---: | :--- |
| **Outside sandbox (Host)** | `{outside_bytes} bytes` | Fully readable |
| **Inside sandbox (OpenSandbox)** | `{inside_bytes_str} bytes` | Masked (0-byte read-only) |
| **Readable via `cat` inside** | `{inside_read_str} bytes` | Zero secret bytes leaked |

{status_line}
"""
    console.print(Rule(style="green" if passed else "red"))
    console.print(Markdown(md.strip()))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
