#!/usr/bin/env bash
# =============================================================================
# Safe Agents Demo — Cross-OS Prerequisite Doctor (`scripts/doctor.sh`)
#
# Non-destructively inspects all required and optional tools for
# `bounded-boxer` across Windows 11 (Ubuntu WSL2) and macOS (arm64).
# Outputs a structured status checklist and exact remediation commands.
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd -P "${SCRIPT_DIR}/../../../.." && pwd -P)"
cd "${REPO_ROOT}"

export PATH="${HOME}/.local/bin:${HOME}/.local/share/mise/shims:${PATH}"
if [[ -z "${VIRTUAL_ENV:-}" && -f "${REPO_ROOT}/.venv/bin/activate" ]]; then
    # shellcheck disable=SC1091
    source "${REPO_ROOT}/.venv/bin/activate"
fi

eval "$(python3 "${REPO_ROOT}/scripts/ports.py")"

OS_NAME="$(uname -s)"
ARCH_NAME="$(uname -m)"
LLM_PROVIDER="${LLM_PROVIDER:-lmstudio}"
MODEL_NAME="${MODEL_NAME:-qwen/qwen2.5-3b}"
LLM_BASE_URL="${LLM_BASE_URL:-http://127.0.0.1:1234/v1}"
OLLAMA_HOST="${OLLAMA_HOST:-http://127.0.0.1:11434}"

OK_COUNT=0
WARN_COUNT=0
MISSING_COUNT=0
REMEDIATIONS=()

ok() {
    echo -e "  \033[1;32m[OK]\033[0m      $1"
    OK_COUNT=$((OK_COUNT + 1))
}

warn() {
    echo -e "  \033[1;33m[WARN]\033[0m    $1"
    WARN_COUNT=$((WARN_COUNT + 1))
    if [[ -n "${2:-}" ]]; then
        REMEDIATIONS+=("$2")
    fi
}

missing() {
    echo -e "  \033[1;31m[MISSING]\033[0m $1"
    MISSING_COUNT=$((MISSING_COUNT + 1))
    if [[ -n "${2:-}" ]]; then
        REMEDIATIONS+=("$2")
    fi
}

echo -e "\033[1;36m========================================================================\033[0m"
echo -e "\033[1;36m  SAFE AGENTS DEMO — ENVIRONMENT & PREREQUISITE DOCTOR               \033[0m"
echo -e "\033[1;36m========================================================================\033[0m"

# 1. Host OS & Memory
echo -e "\n\033[1;37m1. Host Platform & Memory Boundary\033[0m"
if [[ "${OS_NAME}" == "Linux" ]]; then
    TOTAL_MEM_MB="$(awk '/MemTotal/ {printf "%d", $2/1024}' /proc/meminfo)"
    AVAIL_MEM_MB="$(awk '/MemAvailable/ {printf "%d", $2/1024}' /proc/meminfo)"
    if grep -qi microsoft /proc/version 2>/dev/null; then
        ok "Platform: Ubuntu WSL2 (${ARCH_NAME}) | Total RAM: ${TOTAL_MEM_MB} MB | Available: ${AVAIL_MEM_MB} MB"
    else
        ok "Platform: Native Linux (${ARCH_NAME}) | Total RAM: ${TOTAL_MEM_MB} MB | Available: ${AVAIL_MEM_MB} MB"
    fi
elif [[ "${OS_NAME}" == "Darwin" ]]; then
    TOTAL_MEM_GB="$(( $(sysctl -n hw.memsize) / 1024 / 1024 / 1024 ))"
    ok "Platform: macOS (${ARCH_NAME}) | Unified Memory: ${TOTAL_MEM_GB} GB"
fi

# 2. Sandbox Engine (bwrap on Linux/WSL2, Docker Desktop on macOS, + optional OpenShell CLI)
echo -e "\n\033[1;37m2. Runtime Sandbox Engine\033[0m"
if [[ "${OS_NAME}" == "Darwin" ]]; then
    if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
        ok "Docker Desktop for Mac is running ($(docker --version | head -n1))"
        if docker image inspect bounded-boxer-ubuntu:latest >/dev/null 2>&1; then
            ok "Offline Ubuntu sandbox image ('bounded-boxer-ubuntu:latest') is built"
        else
            warn "Sandbox container image 'bounded-boxer-ubuntu:latest' not built yet" \
                 "Build sandbox image: mise run sandbox:build"
        fi
    else
        missing "Docker Desktop for Mac is not running" \
                "Start Docker Desktop / OrbStack on macOS, then run: mise run setup"
    fi
else
    if command -v bwrap >/dev/null 2>&1; then
        ok "Linux Kernel Bubblewrap ($(bwrap --version)) installed (0 MB idle RAM)"
    else
        missing "Bubblewrap (bwrap) is not installed" \
                "Install Bubblewrap in WSL2: sudo apt-get update && sudo apt-get install -y bubblewrap"
    fi
fi

if docker ps --filter "name=^/bounded-boxer-gateway$" --format '{{.Names}}' 2>/dev/null | grep -qx bounded-boxer-gateway; then
    ok "AAIF agentgateway container is RUNNING on http://127.0.0.1:${AGENTGATEWAY_PORT:-18400}"
else
    warn "AAIF agentgateway container is not running yet" \
         "Start agentgateway: mise run gateway:start"
fi

if curl -sf "http://127.0.0.1:${OPENSANDBOX_PORT:-18090}/health" >/dev/null 2>&1 || \
   curl -sf "http://127.0.0.1:${OPENSANDBOX_PORT:-18090}/v1/sandboxes" >/dev/null 2>&1; then
    ok "AAIF OpenSandbox server is RUNNING on http://127.0.0.1:${OPENSANDBOX_PORT:-18090}"
else
    warn "AAIF OpenSandbox server is not running yet" \
         "Start OpenSandbox: mise run opensandbox:start"
fi

# 3. Environment & Task Runner (mise + Python 3.12+)
echo -e "\n\033[1;37m3. Environment & Task Runner (mise & Python)\033[0m"
if command -v mise >/dev/null 2>&1; then
    ok "mise installed ($(mise --version | head -n1))"
else
    warn "mise runtime manager not found in PATH" \
         "Install mise: curl https://mise.run | sh"
fi

if command -v python3 >/dev/null 2>&1; then
    ok "Python 3 installed ($(python3 --version) @ $(command -v python3))"
else
    missing "python3 not found" "Install Python 3.12: mise install python@3.12"
fi

# 4. Virtualenv, ADK Packages & Offline Airgap Wheelhouse
echo -e "\n\033[1;37m4. Python Virtualenv & Airgap Wheelhouse Cache\033[0m"
VENV_DIR="${REPO_ROOT}/.venv"
if [[ -f "${VENV_DIR}/bin/python3" ]]; then
    ok "Virtualenv exists at ${VENV_DIR}"
    if "${VENV_DIR}/bin/python3" -c "import google.adk, litellm, mcp, requests, rich, yaml" >/dev/null 2>&1; then
        ok "All required Python packages (google-adk, litellm, mcp, rich, pyyaml) import cleanly"
    else
        missing "One or more Python packages are missing in ${VENV_DIR}" \
                "Sync Python dependencies: mise run sync"
    fi
else
    missing "Virtualenv not created at ${VENV_DIR}" \
            "Create venv & sync deps: mise install && mise run sync"
fi

if command -v uv >/dev/null 2>&1; then
    ok "uv installed ($(uv --version)) — native offline cache via 'mise run sync:offline'"
else
    warn "uv not found in PATH" "Install uv via mise: mise install"
fi

# 5. Local Sovereign LLM Inference (LM Studio default, or Ollama)
echo -e "\n\033[1;37m5. Local Sovereign LLM Inference (${LLM_PROVIDER} • ${MODEL_NAME})\033[0m"
if [[ "${LLM_PROVIDER}" == "ollama" ]]; then
    if command -v ollama >/dev/null 2>&1; then
        ok "Ollama CLI installed ($(ollama --version 2>/dev/null || echo 'installed'))"
        if curl -sf "${OLLAMA_HOST}/api/tags" >/dev/null 2>&1; then
            ok "Ollama daemon is listening at ${OLLAMA_HOST}"
            if curl -sf "${OLLAMA_HOST}/api/tags" | grep -q "${MODEL_NAME%%:*}"; then
                ok "Model '${MODEL_NAME}' is cached locally for offline inference"
            else
                missing "Model '${MODEL_NAME}' is not pulled yet" \
                        "Pull model: ollama pull ${MODEL_NAME}"
            fi
        else
            missing "Ollama daemon is not running on ${OLLAMA_HOST}" \
                    "Start Ollama daemon: nohup ollama serve >/tmp/ollama.log 2>&1 &"
        fi
    else
        missing "Ollama is not installed" "Install Ollama: brew install ollama && ollama serve & sleep 2 && ollama pull ${MODEL_NAME}"
    fi
else
    if curl -sf "${LLM_BASE_URL}/models" >/dev/null 2>&1; then
        ok "Local inference server (${LLM_PROVIDER}) is listening at ${LLM_BASE_URL}"
        if curl -sf "${LLM_BASE_URL}/models" | grep -q "${MODEL_NAME}"; then
            ok "Model '${MODEL_NAME}' is loaded and ready in ${LLM_PROVIDER}"
        else
            warn "Model '${MODEL_NAME}' not listed at ${LLM_BASE_URL}/models" \
                 "Load '${MODEL_NAME}' in LM Studio or update MODEL_NAME in .env"
        fi
    else
        missing "Local inference server (${LLM_PROVIDER}) is not reachable at ${LLM_BASE_URL}" \
                "Start LM Studio local server on :1234 (or set LLM_PROVIDER=ollama in .env)"
    fi
fi

# 6. Workspace & Policy Files
echo -e "\n\033[1;37m6. Workspace & agentgateway Config Files\033[0m"
if [[ -s "${REPO_ROOT}/workspace/config/app-settings.yaml" && -s "${REPO_ROOT}/workspace/secrets/gcp-sa-key.json" && -s "${REPO_ROOT}/2-governed/agentgateway.yaml" ]]; then
    ok "Workspace files (config/app-settings.yaml, secrets/gcp-sa-key.json) & 2-governed/agentgateway.yaml verified"
else
    missing "Workspace or policy files missing" "Check git status: git checkout -- workspace/ 2-governed/agentgateway.yaml"
fi

# Summary & Remediation Plan
echo -e "\n\033[1;36m========================================================================\033[0m"
if (( MISSING_COUNT == 0 )); then
    echo -e "\033[1;32m  DOCTOR SUMMARY: ${OK_COUNT} OK, ${WARN_COUNT} Warnings, 0 Missing — Environment Ready!\033[0m"
else
    echo -e "\033[1;33m  DOCTOR SUMMARY: ${OK_COUNT} OK, ${WARN_COUNT} Warnings, ${MISSING_COUNT} Missing Action Items\033[0m"
fi
echo -e "\033[1;36m========================================================================\033[0m"

if (( ${#REMEDIATIONS[@]} > 0 )); then
    echo -e "\n\033[1;37mRecommended Next Actions:\033[0m"
    idx=1
    for rem in "${REMEDIATIONS[@]}"; do
        echo -e "  ${idx}. ${rem}"
        idx=$((idx + 1))
    done
fi

exit 0
