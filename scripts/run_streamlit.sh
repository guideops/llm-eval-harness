#!/usr/bin/env bash
set -euo pipefail

cd /root/llm-eval-harness

export UV_CACHE_DIR="${UV_CACHE_DIR:-/root/.cache/uv}"
export PYTHONPATH="/root/llm-eval-harness${PYTHONPATH:+:$PYTHONPATH}"

exec /root/.local/bin/uv run streamlit run app/Home.py \
  --server.address 127.0.0.1 \
  --server.port 8501 \
  --server.headless true \
  --browser.gatherUsageStats false
