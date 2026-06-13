#!/usr/bin/env bash
set -euo pipefail

PORT="${1:-/dev/ttyACM0}"
ELF="${2:-/home/jacob/dev/ortus-boxlang/matchbox/crates/matchbox-esp32-runner/target/xtensa-esp32s3-espidf/release/matchbox-esp32-runner}"
CORE="${3:-/tmp/matchbox-coredump.raw}"
PATCH_ROOT="/tmp/matchbox-esp-coredump-python"
ESP_IDF="${IDF_PATH:-/home/jacob/esp/esp-idf}"

source "$ESP_IDF/export.sh" >/dev/null

PYTHON_BIN="${PYTHON:-}"
if [[ -z "$PYTHON_BIN" ]]; then
    PYTHON_BIN="$(command -v python || command -v python3)"
fi

PY_SITE="$("$PYTHON_BIN" - <<'PY'
import site
for path in site.getsitepackages():
    print(path)
    break
PY
)"

mkdir -p "$PATCH_ROOT"
cp -R "$PY_SITE/esp_coredump" "$PATCH_ROOT/"

"$PYTHON_BIN" - "$PATCH_ROOT/esp_coredump/corefile/loader.py" <<'PY'
from pathlib import Path
import sys

loader = Path(sys.argv[1])
source = loader.read_text()
old = """                    if core_sha_trimmed != app_sha_trimmed:
                        raise ESPCoreDumpLoaderError(
                            'Invalid application image for coredump: coredump SHA256({}) != app SHA256({}).'
                            .format(core_sha_trimmed, app_sha_trimmed))
"""
new = """                    if core_sha_trimmed != app_sha_trimmed:
                        logging.warning(
                            'Ignoring coredump app SHA mismatch: coredump SHA256(%s) != app SHA256(%s).',
                            core_sha_trimmed,
                            app_sha_trimmed)
"""
if old not in source:
    raise SystemExit("Unable to patch ESP core dump SHA check; decoder source changed")
loader.write_text(source.replace(old, new))
PY

esptool.py --chip esp32s3 -p "$PORT" read_flash 0x310000 0x10000 "$CORE"

PYTHONPATH="$PATCH_ROOT${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON_BIN" \
    "$ESP_IDF/components/espcoredump/espcoredump.py" \
    --chip esp32s3 \
    info_corefile \
    --core "$CORE" \
    --core-format raw \
    "$ELF"
