---
name: matchbox-cli
description: >-
  Reference guide for MatchBox CLI commands and flags. Covers build, flash,
  watch, and ESP32 web server workflows. Documents correct binary path,
  ESP-IDF sourcing requirement, and flag combinations.
applyTo: "**/*.bx **/*.bxs **/*.bxm"
---

# MatchBox CLI Reference Skill

## Overview

The MatchBox CLI compiles BoxLang bytecode, builds ESP32 firmware, flashes devices, and optionally runs a live coding watch server. This skill documents the correct usage patterns, flag combinations, and common workflows.

## Critical Prerequisites

### ESP-IDF Environment

**MUST source ESP-IDF before running MatchBox CLI:**

```bash
source /home/jacob/esp/esp-idf/export.sh
```

Without this, builds will fail with missing toolchain errors. ESP-IDF v5.2.3 is required, located at `/home/jacob/esp/esp-idf/`.

### MatchBox CLI Binary Path

**Use the pre-compiled release binary:**

```bash
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox [command] [flags]
```

**Do NOT use `cargo run`** — this rebuilds MatchBox every time (~54s release build). Use the pre-built binary for fast iteration.

### Rust Toolchain

MatchBox is built with Rust using the Xtensa ESP32-S3 target:

```bash
rustup run esp matchbox [command] [flags]
```

The `esp` toolchain provides the `xtensa-esp32s3-espidf` target required for cross-compilation.

## Core Commands

### `matchbox build`

Compile BoxLang source files to bytecode.

```bash
matchbox build [--watch] [--esp32-web]

matchbox build my-app/
matchbox build my-app/ --watch
matchbox build my-app/ --esp32-web
```

**Flags:**
- `--watch` (optional): Start a file watcher that recompiles and sends live updates to a connected device (live coding mode). Device must be running MatchBox firmware and connected via USB.
- `--esp32-web` (optional): Enable ESP32 web server route table compilation. Required when building apps with `.bxs` or `.bxm` route handlers.

**When to use:**
- Use `--esp32-web` for any app that has app/ directory with route handlers
- Use `--watch` for rapid development iteration without reflashing

### `matchbox flash`

Flash compiled bytecode to an ESP32 device.

```bash
matchbox flash [--full-flash] [--chip esp32s3] [--port /dev/ttyACM0]

matchbox flash my-app/
matchbox flash my-app/ --full-flash
matchbox flash my-app/ --full-flash --chip esp32s3
```

**Flags:**
- `--full-flash` (optional): Rebuild and flash the entire ESP32 firmware (bootloader, partitions, app, bytecode). Without this flag, only flushes new bytecode to the storage partition (~1s fast flash).
- `--chip` (optional): Target chip type. Default: `esp32s3`. Valid values: `esp32`, `esp32s2`, `esp32s3`, `esp32c3`, `esp32c6`.
- `--port` (optional): Serial port for flashing. Default: `/dev/ttyACM0` on Linux.

**When to use:**
- Use without `--full-flash` for fast bytecode-only updates (~1s)
- Use `--full-flash` when changing Application.bx, app/ routes, or configuration (rebuilds firmware)

### `matchbox build-flash`

Combined build + flash operation (most common workflow).

```bash
matchbox build-flash [--full-flash] [--esp32-web] [--watch] [--chip esp32s3]

matchbox build-flash my-app/
matchbox build-flash my-app/ --full-flash --esp32-web
matchbox build-flash my-app/ --watch --esp32-web
```

**Behavior:**
- Compiles BoxLang bytecode from source files
- Builds ESP32 firmware if `--full-flash` or first flash
- Flashed bytecode goes to storage partition at `0x320000`
- If `--esp32-web` is set, route table is embedded in firmware

**Flags:**
- All flags from `build` and `flash` commands apply
- `--full-flash` rebuilds entire firmware (~54s), without it only flushes bytecode (~1s)
- `--esp32-web` enables web server route table compilation
- `--watch` starts live coding mode after flash

## ESP32 Web Server Flag Behavior

### `--esp32-web`

Enables the ESP32 web server flavor with HTTP route support.

**Effects:**
- Compiles `.bxm` templates and `.bxs` handlers into embedded route table
- Route table is written to firmware during flash
- Enables HTTP server on port 80 (or configured port)

### `--esp32-web --full-flash` Interaction

**Critical behavior:**

When both flags are used together:
1. Route table is embedded in firmware (from app/ directory)
2. Firmware is rebuilt completely (not incremental)
3. Bytecode is NOT flushed separately — it's baked into firmware
4. Any changes to app/ routes require `--full-flash` to take effect

**Example workflow:**

```bash
# First time or when routes change:
matchbox build-flash my-app/ --full-flash --esp32-web

# Iterating on BoxLang logic only (no route changes):
matchbox build-flash my-app/ --esp32-web
```

## Common Workflows

### Fast Development (Bytecode Only)

For rapid BoxLang code iteration without changing routes:

```bash
source /home/jacob/esp/esp-idf/export.sh
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox build-flash app/ --esp32-web
```

This typically takes ~1-2 seconds because it only flushes new bytecode to the storage partition.

### Route Changes (Full Flash Required)

When adding, removing, or modifying app/ route handlers:

```bash
source /home/jacob/esp/esp-idf/export.sh
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox build-flash app/ --full-flash --esp32-web
```

This takes ~54-60 seconds as it rebuilds the entire firmware with new route table.

### Live Coding (Watch Mode)

For rapid development with automatic live reload:

```bash
source /home/jacob/esp/esp-idf/export.sh
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox build-flash app/ --full-flash --esp32-web --watch
```

**Watch mode behavior:**
- Watches app/ directory for file changes
- Automatically recompiles changed files
- Sends updated bytecode to device over USB (no rebuild needed)
- Device must be running and connected

**Requirements:**
- Device must be flashed with MatchBox firmware first
- USB connection must be active
- Only works for BoxLang code changes, not route or configuration changes

### Initial Device Setup

First-time setup requiring full firmware flash:

```bash
source /home/jacob/esp/esp-idf/export.sh
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox build-flash app/ --full-flash --esp32-web
```

This builds and flashes:
- ESP32 bootloader
- Partition table (factory, storage, nvs, coredump)
- MatchBox runtime with embedded routes
- Compiled BoxLang bytecode

## Partition Table Layout

Current MatchBox ESP32 partition configuration:

| Partition | Offset | Size | Purpose |
|-----------|--------|------|---------|
| nvs | `0x9000` | `0x4000` | Non-volatile storage (diagnostics, counters) |
| otadata | `0xd000` | `0x2000` | OTA update metadata |
| phy_init | `0xf000` | `0x1000` | PHY calibration data |
| factory (app) | `0x10000` | `0x300000` | MatchBox firmware + routes (~3MB) |
| coredump | `0x310000` | `0x10000` | Crash dump storage (64KB) |
| storage | `0x320000` | `0x2F0000` | BoxLang bytecode (~3MB) |

**Partition file location:**
```
crates/matchbox-esp32-runner/partitions.csv
```

## Hardware Configuration

### ESP32-S3 Default Settings

- **Chip**: ESP32-S3 (revision v0.2)
- **Flash**: 8MB (64Mbit)
- **USB**: USB-Serial/JTAG at `/dev/ttyACM0` (Linux default)
- **UART**: 115200 baud
- **WiFi**: Both station and AP modes supported
- **USB HID**: Native support via esp32RegisterAsHID()

## Monitoring and Debugging

### Serial Monitor

View device output and MatchBox logs:

```bash
espflash monitor --chip esp32s3 --port /dev/ttyACM0
```

**Key log patterns:**
```
[matchbox] ESP32 bundled runner starting
[matchbox] Application fiber scheduler started
[matchbox] Embedded app server listening on http://192.168.4.1
[matchbox] Executing embedded route method=POST path=/hid
```

### Diagnostic Endpoint

Check device health via built-in status endpoint:

```
GET /__matchbox/status
```

Returns JSON with:
- Heap status (free, fragmentation metrics)
- Diagnostics (boot count, reset reason, uptime)
- Route table listing
- Application state

### Core Dump Reading

If device crashes, read the coredump partition:

```bash
# Recommended: use helper script
./scripts/read-coredump.sh /dev/ttyACM0

# Manual method
espflash read-bin 0x310000 0x10000 /tmp/coredump.raw --chip esp32s3 --port /dev/ttyACM0
source /home/jacob/esp/esp-idf/export.sh
espcoredump.py info_corefile --core /tmp/coredump.raw \
  crates/matchbox-esp32-runner/target/xtensa-esp32s3-espidf/release/matchbox-esp32-runner
```

See **coredump-esp32** skill for full coredump analysis workflow.

## Troubleshooting

### "cargo run" rebuilds MatchBox

**Symptom:** Build takes 50+ seconds every time

**Cause:** Using `cargo run --release` rebuilds the MatchBox CLI from source

**Solution:** Use pre-compiled release binary:
```bash
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox ...
```

### ESP-IDF not sourced

**Symptom:** Build fails with missing Rust/Espflash errors or toolchain not found

**Cause:** MatchBox requires the ESP-IDF toolchain (Xtensa compiler, ESPflash, etc.)

**Solution:** Always source ESP-IDF first:
```bash
source /home/jacob/esp/esp-idf/export.sh
```

### Routes don't update after change

**Symptom:** Added/changed route in app/ but it's not accessible on device

**Cause:** Route table is embedded in firmware, not in bytecode storage partition

**Solution:** Use `--full-flash` flag to rebuild firmware:
```bash
matchbox build-flash app/ --full-flash --esp32-web
```

### Watch mode can't connect to device

**Symptom:** `--watch` mode fails to push updates to device

**Cause:** Device not running MatchBox firmware, or USB not connected

**Solution:**
1. Flash device first: `matchbox build-flash app/ --full-flash --esp32-web`
2. Verify serial monitor shows `[matchbox] Application fiber scheduler started`
3. Ensure USB cable is connected (check `/dev/ttyACM0` exists)
4. Then enable watch: `matchbox build-flash app/ --full-flash --esp32-web --watch`

### Bytecode size too large

**Symptom:** Flash fails with partition size error

**Cause:** Compiled bytecode exceeds storage partition (3MB limit)

**Solution:**
- Reduce number of BoxLang source files
- Remove unused functions/variables
- Use `du -sh app.compiled/` to check bytecode size before flashing
- Optimize large string literals or array definitions

## Related Skills

- **build-flash-esp32** — Full build, flash, and monitor workflows
- **build-esp32-app** — Authoring MatchBox ESP32 applications
- **coredump-esp32** — Reading and analyzing ESP32 crash dumps
- **debug-esp32-app** — Systematic debugging strategies
