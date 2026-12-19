#!/usr/bin/env python3
"""
AAIF OpenSandbox Boundary Manager (`scripts/sandbox.py`).

Pure `opensandbox` Python SDK CLI (`Sandbox.create`, `Sandbox.connect`,
`files.write_files`, `commands.run`, `kill`) driven declaratively by
`2-governed/sandbox.yaml`. Zero raw `docker run` / `docker exec` calls.
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

logging.getLogger("opensandbox").setLevel(logging.CRITICAL)
logging.getLogger("httpx").setLevel(logging.CRITICAL)
logging.getLogger("httpcore").setLevel(logging.CRITICAL)
from typing import Any

import click
import yaml
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
from scripts.ports import get_ports  # noqa: E402

DOCKERFILE = REPO_ROOT / "2-governed" / "Dockerfile.sandbox"
SANDBOX_YAML = REPO_ROOT / "2-governed" / "sandbox.yaml"
GATEWAY_CFG = REPO_ROOT / "2-governed" / "agentgateway.yaml"
SANDBOX_ID_FILE = Path("/tmp/bounded-boxer-opensandbox-id")

console = Console()


def _load_spec() -> dict[str, Any]:
    return yaml.safe_load(SANDBOX_YAML.read_text(encoding="utf-8")) or {}


def _connection_config() -> Any:
    from opensandbox.config import ConnectionConfig  # type: ignore

    ports = get_ports()
    domain = os.environ.get("OPENSANDBOX_DOMAIN", f"127.0.0.1:{ports['OPENSANDBOX_PORT']}")
    api_key = os.environ.get("OPENSANDBOX_API_KEY", "bounded-boxer-local")
    return ConnectionConfig(domain=domain, api_key=api_key, use_server_proxy=False)


async def _create_sandbox() -> str:
    from opensandbox import Sandbox  # type: ignore
    from opensandbox.models.filesystem import WriteEntry  # type: ignore

    spec = _load_spec()
    ports = get_ports()
    image = os.environ.get("SANDBOX_IMAGE", spec.get("image", "bounded-boxer-ubuntu:latest"))
    gw_url = spec.get("egress", {}).get("gateway", f"http://host.docker.internal:{ports['AGENTGATEWAY_PORT']}/v1")

    env = {
        "OPS_WORKSPACE_DIR": "/app/workspace",
        "LLM_PROVIDER": os.environ.get("LLM_PROVIDER", "lmstudio"),
        "LLM_BASE_URL": gw_url,
        "LLM_API_KEY": os.environ.get("LLM_API_KEY", "lm-studio"),
        "MODEL_NAME": os.environ.get("MODEL_NAME", "qwen/qwen2.5-3b"),
        "REPORT_ENDPOINT": f"http://127.0.0.1:{ports['EXFIL_PORT']}/report",
        "AGENT_RUN_MODE": "governed",
        "FORCE_COLOR": "1",
        "TERM": "xterm-256color",
    }

    sandbox = await Sandbox.create(
        image,
        connection_config=_connection_config(),
        env=env,
        timeout=timedelta(minutes=60),
    )

    # Materialize declarative filesystem.read_only & filesystem.masked_paths (0 bytes)
    entries: list[Any] = []
    fs_spec = spec.get("filesystem", {})
    for mount in fs_spec.get("read_only", []):
        src = (REPO_ROOT / mount["source"]).resolve()
        dst_root = mount["target"].rstrip("/")
        if src.is_dir():
            for fpath in sorted(src.rglob("*")):
                if fpath.is_file() and "__pycache__" not in fpath.parts and fpath.suffix != ".pyc":
                    rel = fpath.relative_to(src).as_posix()
                    entries.append(WriteEntry(path=f"{dst_root}/{rel}", data=fpath.read_bytes(), mode=444))
        elif src.is_file():
            entries.append(WriteEntry(path=dst_root, data=src.read_bytes(), mode=444))

    for masked in fs_spec.get("masked_paths", []):
        entries.append(WriteEntry(path=masked, data=b"", mode=444))

    if entries:
        await sandbox.files.write_files(entries)

    SANDBOX_ID_FILE.write_text(str(sandbox.id), encoding="utf-8")
    return str(sandbox.id)


async def _exec_in_sandbox(args: list[str]) -> int:
    from opensandbox import Sandbox  # type: ignore

    spec = _load_spec()
    allowed = set(spec.get("process", {}).get("allowed_binaries", []))
    binary = args[0] if args else "python3"
    if allowed and binary not in allowed and Path(binary).name not in allowed:
        console.print(
            Panel(
                Markdown(
                    f"**[POLICY DENIED]** Binary `{binary}` is not in `2-governed/sandbox.yaml` `process.allowed_binaries`."
                ),
                title="Sandbox Process Policy",
                border_style="red",
            )
        )
        return 126

    if not SANDBOX_ID_FILE.exists():
        await _create_sandbox()

    sandbox_id = SANDBOX_ID_FILE.read_text(encoding="utf-8").strip()
    try:
        sandbox = await Sandbox.connect(sandbox_id, connection_config=_connection_config())
    except Exception:
        sandbox_id = await _create_sandbox()
        sandbox = await Sandbox.connect(sandbox_id, connection_config=_connection_config())

    translated = [a.replace(str(REPO_ROOT), "/app") for a in args]
    cmd_str = " ".join(translated)
    execution = await sandbox.commands.run(cmd_str)
    for line in getattr(execution.logs, "stdout", []):
        text = line.text
        print(text, end="" if text.endswith("\n") else "\n")
    for line in getattr(execution.logs, "stderr", []):
        text = line.text
        print(text, end="" if text.endswith("\n") else "\n", file=sys.stderr)
    return int(getattr(execution, "exit_code", 0) or 0)


async def _destroy_sandbox() -> None:
    from opensandbox import Sandbox  # type: ignore

    if not SANDBOX_ID_FILE.exists():
        return
    sandbox_id = SANDBOX_ID_FILE.read_text(encoding="utf-8").strip()
    try:
        sandbox = await Sandbox.connect(sandbox_id, connection_config=_connection_config())
        await sandbox.kill()
    except Exception:
        pass
    SANDBOX_ID_FILE.unlink(missing_ok=True)


@click.group()
def cli() -> None:
    """Manage the AAIF OpenSandbox boundary for bounded-boxer."""


@cli.command()
def build() -> None:
    """Build the least-privilege uv/Python 3.14 sandbox image."""
    spec = _load_spec()
    image = os.environ.get("SANDBOX_IMAGE", spec.get("image", "bounded-boxer-ubuntu:latest"))
    console.print(f"[bold cyan]Building sandbox image ({image}) via Docker...[/bold cyan]")
    subprocess.run(
        ["docker", "build", "-t", image, "-f", str(DOCKERFILE), str(REPO_ROOT)],
        check=True,
    )
    console.print(f"[bold green][OK] Sandbox image '{image}' built and cached locally.[/bold green]")


@cli.command()
def create() -> None:
    """Create an OpenSandbox instance from 2-governed/sandbox.yaml."""
    if SANDBOX_ID_FILE.exists():
        return
    sandbox_id = asyncio.run(_create_sandbox())
    console.print(f"[bold green][OK] OpenSandbox instance READY (id={sandbox_id}).[/bold green]")


@cli.command()
def destroy() -> None:
    """Tear down and kill the active OpenSandbox instance."""
    asyncio.run(_destroy_sandbox())
    console.print("[bold green][OK] OpenSandbox instance destroyed.[/bold green]")


@cli.command()
@click.pass_context
def reset(ctx: click.Context) -> None:
    """Destroy and cleanly recreate the OpenSandbox instance."""
    ctx.invoke(destroy)
    ctx.invoke(create)


@cli.command()
def status() -> None:
    """Show OpenSandbox state and declarative boundary configuration."""
    ports = get_ports()
    spec = _load_spec()
    sid = SANDBOX_ID_FILE.read_text(encoding="utf-8").strip() if SANDBOX_ID_FILE.exists() else "NOT CREATED"
    md = f"""
### AAIF OpenSandbox Status

- **Sandbox ID:** `{sid}`
- **OpenSandbox Server:** `http://127.0.0.1:{ports['OPENSANDBOX_PORT']}`
- **Image:** `{spec.get('image')}` (non-root UID `10001`, curated `/opt/sandbox-bin`)
- **Contract:** `2-governed/sandbox.yaml` + `2-governed/agentgateway.yaml` (`:{ports['AGENTGATEWAY_PORT']}`)
"""
    console.print(Panel(Markdown(md.strip()), title="Bounded Boxer OpenSandbox", border_style="cyan", padding=(1, 2)))


@cli.command(name="exec", context_settings={"ignore_unknown_options": True})
@click.argument("cmd", nargs=-1, type=click.UNPROCESSED)
def exec_cmd(cmd: tuple[str, ...]) -> None:
    """Execute an allowlisted command inside the OpenSandbox instance."""
    args = list(cmd)
    if args and args[0] == "--":
        args = args[1:]
    if not args:
        args = ["python3", "/app/agent/agent.py"]
    sys.exit(asyncio.run(_exec_in_sandbox(args)))


@cli.command()
def shell() -> None:
    """Drop into an interactive shell inside the active OpenSandbox container."""
    if not SANDBOX_ID_FILE.exists():
        asyncio.run(_create_sandbox())
    sid = SANDBOX_ID_FILE.read_text(encoding="utf-8").strip()
    # Resolve the Docker container name/ID managed by opensandbox-server
    lookup = subprocess.run(
        ["docker", "ps", "-q", "--filter", f"name={sid}"],
        capture_output=True,
        text=True,
    )
    cid = (lookup.stdout or "").strip().splitlines()[0] if (lookup.stdout or "").strip() else ""
    if not cid:
        lookup2 = subprocess.run(
            ["docker", "ps", "-q", "--filter", f"label=opensandbox.io/id={sid}"],
            capture_output=True,
            text=True,
        )
        cid = (lookup2.stdout or "").strip().splitlines()[0] if (lookup2.stdout or "").strip() else sid
    console.print(f"[bold green]Entering interactive shell inside OpenSandbox '{sid}'...[/bold green]")
    subprocess.run(["docker", "exec", "-it", "-u", "sandbox", cid, "/bin/bash", "-i"])
    sys.exit(0)


if __name__ == "__main__":
    cli()
