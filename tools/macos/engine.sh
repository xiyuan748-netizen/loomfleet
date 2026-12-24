#!/bin/bash
# Freeze one self-contained CLI. Invoke once with a matching Python per architecture.
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$root"
python="$1"
out="$2"
arch="$("$python" -c 'import platform; print(platform.machine())')"
case "$arch" in arm64|x86_64) ;; *) exit 2;; esac
mkdir -p "$out"
out="$(cd "$out" && pwd)"
export PYINSTALLER_CONFIG_DIR="$out/cache-$arch"
config="$out/config-$arch"
"$python" tools/macos/redistribute.py config "$config"
PYTHONPATH="$config" "$python" -m PyInstaller --noconfirm --clean --onedir --noupx \
  --target-arch "$arch" --name loomfleet \
  --distpath "$out/$arch" --specpath "$out/spec-$arch" --workpath "$out/work-$arch" \
  --add-data "$root/loomfleet/static:loomfleet/static" \
  --exclude-module loomfleet.rtc --exclude-module aiortc \
  --exclude-module playwright --exclude-module pytest --exclude-module PIL \
  "$root/launcher.py"
"$python" tools/macos/redistribute.py clean "$out/$arch/loomfleet/_internal"
"$python" tools/macos/notices.py "$out/notices-$arch"
"$out/$arch/loomfleet/loomfleet" --version
