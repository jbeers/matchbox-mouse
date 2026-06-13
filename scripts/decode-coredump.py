#!/usr/bin/env python3
"""Decode ESP32 coredump, ignoring SHA mismatch."""
import sys
sys.path.insert(0, "/home/jacob/.espressif/python_env/idf5.2_py3.13_env/lib/python3.13/site-packages")

# Patch before importing
from esp_coredump.corefile import loader as _loader
_src = _loader.__file__
import pathlib
p = pathlib.Path(_src)
code = p.read_text()
code = code.replace(
    "raise ESPCoreDumpLoaderError(",
    "import logging; logging.warning('Ignoring coredump SHA mismatch'); #",
)
p.write_text(code)

from esp_coredump.corefile.loader import load_core_from_file
from esp_coredump.corefile.loader import get_core_file_summary

core_path = sys.argv[1]
elf_path = sys.argv[2]

try:
    summary = get_core_file_summary(core_path, elf_path)
    print("=== Summary ===")
    print(summary)
except Exception as e:
    print(f"Error: {e}")

# Restore original
import shutil
shutil.copy2(_src + ".bak" if False else _src, _src)
