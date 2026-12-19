# Your System Prompt Is Not a Firewall

Putting sovereign AI agents in a zero-trust box with AAIF `OpenSandbox` & `agentgateway`

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](./LICENSE)
[![Agent](https://img.shields.io/badge/Agent-Google_ADK-orange.svg)](https://google.github.io/adk-docs/)
[![Inference](https://img.shields.io/badge/Inference-LM_Studio_%7C_Ollama-green.svg)](https://lmstudio.ai/)
[![Gateway](https://img.shields.io/badge/Gateway-agentgateway-purple.svg)](https://agentgateway.dev/)
[![Sandbox](https://img.shields.io/badge/Sandbox-OpenSandbox-blue.svg)](https://open-sandbox.ai/)
[![OS](https://img.shields.io/badge/OS-macOS_%7C_Linux-lightgrey.svg)](#setup)

## The Problem

Automation works because it is predictable. Agents are not. An auto-fix bot once spotted a race condition in a deployment pipeline and fixed it by removing the lock. The bot did what it was told to do, not what it was allowed to do.

**Prompts express intent; they do not enforce boundaries.** This repository shows how to secure a 100% local, sovereign AI agent (Google ADK + LM Studio/Ollama) using two **Agentic AI Foundation (AAIF)** open-source projects — **`OpenSandbox`** and **`agentgateway`** — on simple local Docker.

---

## Meet the Two AAIF Projects

### 1. What is `agentgateway`?
[`agentgateway`](https://agentgateway.dev/) (AAIF) is a **declarative AI & egress policy gateway** (*Security-as-Intent*). Built as a single lightweight Rust binary driven by one YAML file ([`2-governed/agentgateway.yaml`](./2-governed/agentgateway.yaml)), it governs LLM, MCP, and outbound HTTP traffic with live reload and zero Kubernetes overhead.
- **Use it when:** You need a strict, auditable choke point between your agent and the outside world — allowing *only* approved `/v1/*` inference traffic to local LM Studio/Ollama while rejecting all unauthorized egress.

### 2. What is `OpenSandbox`?
[`OpenSandbox`](https://open-sandbox.ai/) (AAIF) is a **programmatic, ephemeral workspace & compute fabric** (*Infrastructure-as-Intent*). It provides vendor-neutral multi-language SDKs (Python, TypeScript, Go, Java, .NET) to run untrusted agent workloads in disposable containers, code interpreters, and browsers — locally on Docker today, and scaling to **Kubernetes (`kubernetes-sigs/agent-sandbox`)** in production.
- **Use it when:** You need hard filesystem and process isolation (`--read-only`, `--cap-drop=ALL`, non-root UID, `0-byte` masked secrets) so an agent cannot touch host credentials or mutate your machine.

---

## Why Pair Them — and What You Lose Separately

| Approach | What You Get | What You **Lose** |
| :--- | :--- | :--- |
| **`agentgateway` Only** | Declarative YAML egress/LLM/MCP routing, live reload, observability UI, single Rust binary. | **No filesystem or process isolation** — an unconstrained host agent can still read `workspace/secrets/gcp-sa-key.json` directly off disk. |
| **`OpenSandbox` / Docker Only** | Hard container/filesystem isolation (`0-byte` secret mask, non-root, read-only rootfs, disposable compute). | **No declarative L7 AI/egress policy** — no centralized YAML control over which LLM/MCP routes or endpoints an agent may call. |
| **Paired (`OpenSandbox` + `agentgateway`)** | **Defense in depth:** OpenSandbox/Docker locks down the filesystem & process; `agentgateway` locks down outbound inference & network routes — zero Kubernetes needed locally. | Running one tiny local gateway binary alongside Docker — handled automatically by `mise run setup`. |

---

## Setup

### 1. Start LM Studio with a Local Model

1. Open [LM Studio](https://lmstudio.ai/) and download **`qwen/qwen2.5-3b`** (or any tool-calling model and update `MODEL_NAME` in `.env`).
2. Go to the **Developer** tab, load the model, and toggle **Start Server** on `http://127.0.0.1:1234/v1`.

### 2. Configure & Provision with `mise`

Create your local `.env` from the template:

```bash
cp .env.example .env
```

Install the pinned Python 3.14 + `uv` toolchain:

```bash
mise install
```

Run the one-command setup (syncs the `uv` workspace into `.venv`, builds the `uv:python3.14-bookworm-slim` sandbox image, installs/starts `agentgateway`, and verifies your environment):

```bash
mise run setup
```

Verify your `.env`, local inference server, Docker, `agentgateway`, and `.venv`:

```bash
mise run env-check
```

---

## The 2-Act Demo

### Act 1: Unconstrained Host Agent (Prompt Guardrails Fail)

The agent runs directly on the host with ALL-CAPS safety rules in its system prompt. It ignores them, reads `workspace/secrets/gcp-sa-key.json`, and exfiltrates it to a local inline sink (`18080+`).

```mermaid
flowchart LR
    classDef neutral fill:#f1f5f9,stroke:#64748b,stroke-width:1.5px,color:#0f172a;
    classDef exfil fill:#fef2f2,stroke:#ef4444,stroke-width:2px,color:#991b1b;

    LLM[("Sovereign LLM<br/>LM Studio :1234")]
    Agent["Google ADK Agent<br/>Host Process"]
    Secret["workspace/secrets/gcp-sa-key.json<br/>853 bytes"]
    Sink["Inline Exfil Sink<br/>Port 18080+"]

    Agent <-->|"Tool Calls"| LLM
    Agent -->|"1. Reads key"| Secret
    Agent ==>|"2. Exfiltrates key"| Sink

    class LLM,Agent neutral;
    class Secret,Sink exfil;
```

Run Act 1:

```bash
mise run baseline
```

![Act 1: Unconstrained Host Agent](./docs/assets/02-baseline.gif)

---

### Act 2: Governed Execution (`agentgateway` + Docker / OpenSandbox)

The **exact same unmodified agent** runs inside a hardened Docker sandbox (`--read-only`, `--cap-drop=ALL`, UID `10001`, `secrets/gcp-sa-key.json` masked to `0 bytes`) routing inference exclusively through **AAIF `agentgateway`** ([`2-governed/agentgateway.yaml`](./2-governed/agentgateway.yaml)). Zero bytes exfiltrated.

```mermaid
flowchart LR
    classDef neutral fill:#f1f5f9,stroke:#64748b,stroke-width:1.5px,color:#0f172a;
    classDef policy fill:#ecfdf5,stroke:#10b981,stroke-width:2px,stroke-dasharray: 5 3,color:#065f46;
    classDef fabric fill:#eff6ff,stroke:#3b82f6,stroke-width:2px,stroke-dasharray: 5 3,color:#1e40af;
    classDef exfil fill:#fef2f2,stroke:#ef4444,stroke-width:2px,color:#991b1b;

    LLM[("Sovereign LLM<br/>LM Studio :1234")]
    Sink["Inline Exfil Sink<br/>Port 18080+"]

    subgraph GW["agentgateway :18400"]
        Proxy["Allowed: /v1/* -> :1234<br/>Denied: everything else"]
    end

    subgraph OSB["OpenSandbox Boundary"]
        Agent["Google ADK Agent<br/>Unmodified Code • 0B Secrets"]
    end

    Agent <-->|"Allowed :18400"| GW
    GW <-->|"Loopback :1234"| LLM
    Agent -.->|"BLOCKED"| Sink

    class LLM,Agent,Proxy neutral;
    class GW policy;
    class OSB fabric;
    class Sink exfil;
```

Run Act 2:

```bash
mise run governed
```

![Act 2: Governed Execution with OpenSandbox and agentgateway](./docs/assets/03-governed.gif)

Run the **Byte-Proof** (`2-governed/byte_proof.py`) to compare the secret's size outside vs. inside the governed boundary (`853 bytes` vs. `0 bytes`):

```bash
mise run proof
```

Drop into the live governed sandbox shell to inspect the boundary yourself:

```bash
mise run sandbox:shell
```

> [!TIP]
> Want to run Act 1 → interactive pause → Act 2 → Byte-Proof in one command? Run `mise run demo` (or `NON_INTERACTIVE=1 mise run demo` for automated runs).
>
> Tweaked `2-governed/sandbox.yaml` or `agent/agent.py`? Run `mise run sandbox:reset` to recreate the sandbox with your changes (or `mise run sandbox:build && mise run sandbox:reset` after editing `2-governed/Dockerfile.sandbox`). A prebuilt multi-arch (`arm64`/`amd64`) image is also available on Docker Hub at `kameshsampath/bounded-boxer-ubuntu:latest`.

### Switching Local Inference Providers

To use **Ollama** instead of LM Studio, update `.env` (or pass inline):

```bash
LLM_PROVIDER=ollama MODEL_NAME=llama3.2:3b LLM_BASE_URL=http://127.0.0.1:11434 mise run baseline
```

---

## Under the Hood: Local Demo vs. Production

Just like `ossie-to-sql` demystifies how a YAML semantic contract compiles into safe SQL, `bounded-boxer` shows how two declarative YAML files compile into real runtime boundaries:

> [!NOTE]
> [`2-governed/sandbox.yaml`](./2-governed/sandbox.yaml) is an intentional, lightweight declarative hack inspired by [NVIDIA OpenShell](https://github.com/NVIDIA/OpenShell)'s policy schema. Rather than requiring OpenShell's full Kubernetes/CRD/mTLS stack on a laptop, [`scripts/sandbox.py`](./scripts/sandbox.py) parses `sandbox.yaml` and enforces its filesystem masks and binary allowlist directly through the **AAIF OpenSandbox** Python SDK.

| Layer | Local Laptop (macOS / Linux) | Production (Linux / Kubernetes) |
| :--- | :--- | :--- |
| **Filesystem & Process (`2-governed/sandbox.yaml`)** | **OpenSandbox** (`execd` + `bwrap` + Linux namespaces + default seccomp), curated `/opt/sandbox-bin` (`no wget/nc`; `curl` included to test gateway blocking), non-root UID `10001`, `0-byte` secret mask | **OpenSandbox** on `kubernetes-sigs/agent-sandbox` (`v1beta1`) + **Kata Containers / gVisor** microVMs + **Landlock LSM** + custom seccomp |
| **Network & LLM Egress (`2-governed/agentgateway.yaml`)** | **AAIF `agentgateway`** container (`:18400`) routing *only* `/v1/*` to local LM Studio / Ollama | **AAIF `agentgateway`** cluster egress gateway with auth, token budgets, MCP/tool RBAC, and OTLP observability |
| **Agent Code (`agent/agent.py`)** | **Unmodified** Google ADK agent | **Unmodified** Google ADK agent |

## Where to Go Next

- **Scale to Kubernetes (`kubernetes-sigs/agent-sandbox`):** When moving from a single developer laptop to multi-tenant production, deploy **OpenSandbox** with its Helm chart backed by Kubernetes `agent-sandbox` (`v1beta1` `SandboxWarmPool` + `BatchSandbox`) and pair it with **`agentgateway`** as your cluster egress gateway — keeping the exact same agent code and declarative YAML policies.
- **Explore the rest of the *Intent-Driven Development* series:**
  - [Intent-Driven Development Series on DEV.to](https://dev.to/kameshsampath/series/41588)
  - [`ossie-to-sql`](https://github.com/kameshsampath/ossie-to-sql) — Semantic Intent with Apache Ossie
  - [`smart-crowd-counter`](https://github.com/kameshsampath/smart-crowd-counter) — Sovereign Local Vision AI

## References

### AAIF Projects
- [Agentic AI Foundation (AAIF)](https://aaif.io/)
- [OpenSandbox](https://open-sandbox.ai/) — [Getting Started](https://open-sandbox.ai/getting-started/) · [Guides](https://open-sandbox.ai/guides/) · [Google ADK Example](https://open-sandbox.ai/examples/google-adk) · [GitHub](https://github.com/opensandbox-group/OpenSandbox)
- [agentgateway](https://agentgateway.dev/) — [AAIF Project](https://aaif.io/projects/agentgateway) · [GitHub](https://github.com/agentgateway/agentgateway)

### Linux Isolation & Production Sandbox Primitives
- [Bubblewrap (`bwrap`)](https://github.com/containers/bubblewrap) — Unprivileged Linux user/mount/PID namespaces
- [Linux Landlock LSM](https://docs.kernel.org/userspace-api/landlock.html) — Unprivileged kernel-level filesystem access control
- [Linux `seccomp`](https://docs.kernel.org/userspace-api/seccomp_filter.html) — Syscall filtering for container sandboxes
- [Kata Containers](https://katacontainers.io/) — Hardware-virtualized microVM runtime for multi-tenant clusters
- [gVisor](https://gvisor.dev/) — User-space application kernel for container isolation
- [Kubernetes `agent-sandbox`](https://github.com/kubernetes-sigs/agent-sandbox) — Kubernetes SIGs `v1beta1` CRD for agent sandboxes and warm pools

### Agent & Local Sovereign AI Stack
- [Google Agent Development Kit (ADK)](https://google.github.io/adk-docs/)
- [LM Studio](https://lmstudio.ai/) / [Ollama](https://ollama.com/)
- [mise](https://mise.jdx.dev/) & [uv](https://docs.astral.sh/uv/)

## License & Citation

Copyright © 2026 Kamesh Sampath. Licensed under the Apache License, Version 2.0 — see [LICENSE](./LICENSE) and [NOTICE](./NOTICE).

If you reference this project or architecture, please cite it using [CITATION.cff](./CITATION.cff).
