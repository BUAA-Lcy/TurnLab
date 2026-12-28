#!/usr/bin/env bash
# Reference configuration for vLLM 0.33.0 on a single CUDA GPU.
set -euo pipefail

dry=0
if [[ ${1:-} == --dry-run ]]; then
  dry=1
  shift
fi
if [[ $# -ne 1 ]]; then
  echo "Usage: bash infra/vllm.sh [--dry-run] /path/to/local/instruct-model" >&2
  exit 2
fi
if [[ ! -r "$1/config.json" ]]; then
  echo "Choose an existing model directory with config.json (see lesson 08)." >&2
  exit 2
fi
model=$(cd -- "$1" && pwd -P)
apc=${TURNLAB_APC:-on}
case "$apc" in
  on) cache_flag=--enable-prefix-caching ;;
  off) cache_flag=--disable-prefix-caching ;;
  *) echo 'TURNLAB_APC must be on or off' >&2; exit 2 ;;
esac
length=${TURNLAB_LEN:-2048}
seqs=${TURNLAB_SEQS:-8}
port=${TURNLAB_PORT:-8000}
util=${TURNLAB_UTIL:-0.65}
if ! [[ "$length" =~ ^[1-9][0-9]*$ && "$seqs" =~ ^[1-9][0-9]*$ &&
        "$port" =~ ^[1-9][0-9]{0,4}$ && "$port" -le 65535 &&
        "$util" =~ ^0\.[0-9]*[1-9][0-9]*$ ]]; then
  echo 'Invalid length, sequence count, port, or memory fraction (0 < fraction < 1).' >&2
  exit 2
fi

cmd=(vllm serve "$model" --served-model-name turnlab-local
     --host 127.0.0.1 --port "$port" --max-model-len "$length"
     --max-num-seqs "$seqs" --gpu-memory-utilization "$util" "$cache_flag")
if (( dry )); then
  printf '%q ' "${cmd[@]}"
  printf '\n'
  exit 0
fi
if ! command -v vllm >/dev/null; then
  echo "vllm not in PATH. Activate the serving environment from lesson 08." >&2
  exit 2
fi
# Never put an API key on the command line or print it.
if [[ -n "${TURNLAB_API_KEY:-}" ]]; then
  export VLLM_API_KEY="$TURNLAB_API_KEY"
fi
export HF_HUB_OFFLINE=1
exec "${cmd[@]}"

