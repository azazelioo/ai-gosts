#!/usr/bin/env bash
# Remove generated experiment output and caches. Run from anywhere:
#   ./scripts/clean-experiments.sh [--models] [--chroma] [--dry-run]
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
DRY_RUN=false
MODELS=false
CHROMA=false

usage() {
  cat <<'EOF'
Usage: scripts/clean-experiments.sh [--models] [--chroma] [--dry-run]

Without options, removes test reports and Python tool caches from this checkout.
  --models  also removes the local FastEmbed/HuggingFace model cache.
  --chroma  also removes the local Chroma vector index; standards must be re-indexed.
  --dry-run print paths without deleting them.
EOF
}

for arg in "$@"; do
  case "$arg" in
    --models) MODELS=true ;;
    --chroma) CHROMA=true ;;
    --dry-run) DRY_RUN=true ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done

remove() {
  local path=$1
  [[ -e "$path" || -L "$path" ]] || return
  printf '%s %s\n' "$($DRY_RUN && echo 'Would remove:' || echo 'Removing:')" "$path"
  $DRY_RUN || rm -rf -- "$path"
}

remove "$ROOT/test-results"
remove "$ROOT/.pytest_cache"
remove "$ROOT/.ruff_cache"
while IFS= read -r -d '' path; do
  remove "$path"
done < <(find "$ROOT" \
  \( -path "$ROOT/.git" -o -path "$ROOT/.venv" \) -prune -o \
  -type d -name __pycache__ -print0)

if $MODELS; then
  if [[ -n ${APP_DATA_DIR:-} ]]; then
    data_dir=$APP_DATA_DIR
  elif [[ $(uname) == Darwin ]]; then
    data_dir="$HOME/Library/Application Support/DocumentFormatter"
  else
    data_dir="${XDG_DATA_HOME:-$HOME/.local/share}/DocumentFormatter"
  fi
  remove "$data_dir/cache"
fi

if $CHROMA; then
  # The repository may contain a seed index; this intentionally clears it too.
  remove "$ROOT/app/storage/chroma"
fi
