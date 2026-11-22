#!/usr/bin/env bash
set -euo pipefail

editor_dir=${EDITOR_WORKDIR:-/workspace/work/video-editor}
skill_dir=${EDITONNY_SKILL_DIR:-"$HOME/.agents/skills/editonny"}
if [[ ! -f "$skill_dir/engine/uv.lock" ]]; then
  skill_dir=/workspace/editonny-package/skills/editonny
fi

for program in python3 uv ffmpeg ffprobe npx chromium curl sha256sum; do
  command -v "$program" >/dev/null || { printf 'Ferramenta ausente: %s\n' "$program" >&2; exit 1; }
done

mkdir -p "$editor_dir"/{models,cache}
export UV_CACHE_DIR="$editor_dir/cache/uv"
export npm_config_cache="$editor_dir/cache/npm"
export XDG_CACHE_HOME="$editor_dir/cache"
export HYPERFRAMES_BROWSER_PATH="${HYPERFRAMES_BROWSER_PATH:-$(command -v chromium)}"
export PUPPETEER_SKIP_DOWNLOAD=true PYTHONDONTWRITEBYTECODE=1 HYPERFRAMES_NO_TELEMETRY=1

python3 -B "$skill_dir/scripts/editonny.py" doctor
ffmpeg -version | sed -n '1p'
ffprobe -version | sed -n '1p'

whisper_python="$editor_dir/whisper-env/bin/python"
if [[ ! -x "$whisper_python" ]]; then
  uv venv --python "$(command -v python3)" "$editor_dir/whisper-env"
fi
uv pip install --python "$whisper_python" --only-binary=:all: 'pywhispercpp==1.5.1'

model_path="$editor_dir/models/ggml-small.bin"
model_sha=1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b
model_url=https://github.com/pedrofuentes/kawsay/releases/download/models-v1/ggml-small.bin
if [[ ! -f "$model_path" ]] || ! printf '%s  %s\n' "$model_sha" "$model_path" | sha256sum --check --status; then
  partial="$(mktemp "$editor_dir/models/ggml-small.XXXXXX")"
  trap 'rm -f -- "$partial"' EXIT
  curl --fail --silent --show-error --location --retry 2 --max-time 240 --output "$partial" "$model_url"
  printf '%s  %s\n' "$model_sha" "$partial" | sha256sum --check --status
  mv -- "$partial" "$model_path"
fi

hyperframes_version=$(python3 -B - "$skill_dir/engine/project-template/package.json" <<'PY'
import json
import re
import sys

with open(sys.argv[1], encoding="utf-8") as manifest:
    command = json.load(manifest)["scripts"]["render"]
match = re.search(r"\bhyperframes@(\d+\.\d+\.\d+)\b", command)
if match is None:
    raise SystemExit("Versão do HyperFrames ausente no Editonny.")
print(match.group(1))
PY
)
npx --yes "hyperframes@$hyperframes_version" --version
"$whisper_python" -B -c 'from pywhispercpp.model import __version__; print(f"pywhispercpp {__version__}")'
printf 'Whisper Small verificado em %s\n' "$model_path"
