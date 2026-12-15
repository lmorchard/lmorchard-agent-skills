#!/usr/bin/env bash
# Check the tools that the demo-video scripts need. Prints one line per tool and
# how to install what is missing. Exits 1 if anything is missing.
set -uo pipefail
SKILL="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODEL="${WHISPER_MODEL:-$HOME/.cache/whisper.cpp/ggml-base.en.bin}"
missing=0
check() {  # check <name> <test command> <install hint>
  if eval "$2" >/dev/null 2>&1; then echo "  ok       $1"; else echo "  MISSING  $1: $3"; missing=1; fi
}
check ffmpeg "command -v ffmpeg && ffmpeg -hide_banner -filters | grep afftdn" "brew install ffmpeg"
check python3 "command -v python3" "brew install python"
check whisper-cli "command -v whisper-cli" "brew install whisper-cpp"
check "whisper model" "test -f '$MODEL'" "curl -L -o '$MODEL' --create-dirs https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin"
check node "command -v node" "brew install node"
check playwright "test -d '$SKILL/scripts/node_modules/playwright'" "cd '$SKILL/scripts' && npm install && npx playwright install chromium"
check vhs "command -v vhs" "brew install vhs (only for terminal clips)"
CTC_PY="${CTC_VENV:-$HOME/.cache/demo-video/align-venv}/bin/python3"
CTC_DIR="${CTC_MODEL:-$HOME/.cache/demo-video/sherpa-onnx-nemo-ctc-en-conformer-small}"
if [ -x "$CTC_PY" ] && [ -f "$CTC_DIR/model.onnx" -o -f "$CTC_DIR/model.int8.onnx" ]; then
  echo "  ok       ctc aligner (optional)"
else
  echo "  optional ctc aligner: uv venv ~/.cache/demo-video/align-venv && uv pip install --python ~/.cache/demo-video/align-venv/bin/python3 onnxruntime kaldi-native-fbank numpy (plus sherpa-onnx-nemo-ctc-en-conformer-small)"
fi
exit $missing
