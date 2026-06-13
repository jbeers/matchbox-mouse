---
name: build-flash-esp32
description: >-
  Build, flash, and monitor MatchBox BoxLang applications on ESP32 microcontrollers
  (ESP32-S3, ESP32-C3, ESP32). Covers environment setup, full-flash, fast-deploy,
  watch mode, monitor troubleshooting, and common failure modes.
applyTo: "**/*.bxs **/*.bxm **/matchbox-esp32-runner/**"
---

# MatchBox ESP32 Build & Flash Agent Skill

## Overview

Build and deploy BoxLang (`.bxs`) scripts to ESP32 microcontrollers using MatchBox's `--target esp32` pipeline. The workflow compiles BoxLang to bytecode, bundles it with the ESP32 runner, flashes via `espflash`, and supports iterative development with fast bytecode-only deploys.

## Prerequisites

### Required Tools

| Tool | Install | Notes |
|------|---------|-------|
| Rust ESP32 toolchain | `cargo install espup && espup install` | Installs Xtensa/RISC-V Rust toolchains; use `rustup run esp` |
| ESP-IDF v5.2.3 | Clone esp-idf and run `install.sh` | MatchBox targets `xtensa-esp32s3-espidf` |
| `espflash` 3.3.0+ | `cargo install espflash` | Flashing the device |
| `ldproxy` | `cargo install ldproxy` | ESP32 runner linker |
| C build tools, Python, CMake, Ninja | System package manager | Required by `esp-idf-sys` |

### MatchBox CLI

The MatchBox CLI is a pre-built binary. Do **not** use `cargo run` (it rebuilds every time):

```
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox
```

### Shell Environment

**⚠️ CRITICAL: You MUST source ESP-IDF before running the MatchBox CLI.** Without this, the build will fail silently or with cryptic linker errors.

```bash
# Activate ESP-IDF before any MatchBox ESP32 command
source /home/jacob/esp/esp-idf/export.sh

# Run MatchBox from this same shell session
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox ...
```

Do not layer other ESP export scripts on top. If you get build errors, verify ESP-IDF is sourced:

```bash
echo $IDF_PATH   # Should print /home/jacob/esp/esp-idf
echo $IDF_TOOLS_PATH
```

### Serial Device Permissions (Linux)

If flash fails with permission denied on `/dev/ttyACM0` (or similar):

```bash
# Add your user to the dialout group
sudo usermod -aG dialout $USER
# Log out and back in for the change to take effect
```

Alternatively, identify your distro's serial group (`uucp`, `dialout`, etc.):

```bash
ls -la /dev/ttyACM0
```

### WSL USB Passthrough

If using WSL2, attach the USB device from an **Administrator PowerShell** on Windows:

```powershell
usbipd list
usbipd attach --busid <BUSID> --auto-attach
```

## Partition Table Layout

The ESP32 runner uses a custom partition table (`crates/matchbox-esp32-runner/partitions.csv`):

```
Name       Type   SubType   Offset   Size
─────────  ─────  ────────  ───────  ────────
nvs        data   nvs                0x4000     (16K - non-volatile storage)
otadata    data   ota                0x2000     (8K - OTA metadata)
phy_init   data   phy                0x1000     (4K - RF calibration data)
factory    app    factory   0x10000  3M         (application firmware)
coredump   data   coredump  0x310000 64K        (crash dumps)
storage    data   0x81      0x320000 0x2F0000   (~3MB - BoxLang bytecode)
```

**Key offsets to remember:**
- `0x310000` — coredump partition (for `espflash read-bin`)
- `0x320000` — storage partition (where bytecode is written)

## Build & Flash Workflows

### 1. Initial Full Flash

Required the **first time** flashing a device. Installs the runner firmware + custom partition table.

```bash
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox \
  app.bxs --target esp32 --chip esp32s3 --full-flash
```

If your script uses the embedded web server subset, add `--esp32-web`:

```bash
/home/jacob/dev/ortus-boxlang/matchx/target/release/matchbox \
  app.bxs --target esp32 --chip esp32s3 --esp32-web --full-flash
```

**What `--esp32-web --full-flash` does:**
1. Rebuilds the Rust runner firmware with web server support
2. Flashes the entire partition table + factory firmware
3. Automatically writes the embedded route table to the storage partition
4. Does **not** write bytecode separately (route table is the artifact)

**Chip aliases:** `esp32`, `esp32s3`, `esp32c3`

### 2. Fast Deploy (Bytecode-Only)

After the runner is flashed, update only the BoxLang bytecode (~1 second):

```bash
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox \
  app.bxs --target esp32 --chip esp32s3 --flash
```

This writes bytecode to the storage partition at `0x320000` without rebuilding the runner.

### 3. Watch Mode (Live Coding)

Watches for `.bxs` file changes, auto-redeploys bytecode, and restarts the monitor:

```bash
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox \
  app.bxs --target esp32 --chip esp32s3 --watch
```

What watch mode does:
1. Initial fast-deploy of the script
2. Opens `espflash monitor` with hardware reset
3. On file save: kills monitor, re-flashes bytecode, restarts monitor + reset

## Manual Flash Fallback

If MatchBox builds the ELF but can't open the serial device, flash manually:

```bash
espflash flash \
  --chip esp32s3 \
  --port /dev/ttyACM0 \
  --partition-table crates/matchbox-esp32-runner/partitions.csv \
  app.elf
```

## Monitoring

After flashing, open the serial monitor:

```bash
espflash monitor --chip esp32s3 --port /dev/ttyACM0
```

Or use `matchbox` watch mode which manages monitor lifecycle automatically.

### HID Mode Note

When USB HID is active, the serial console may be disabled (CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG affects console behavior). Use status routes or diagnostics BIFs for debug output when in HID mode.

## Troubleshooting

### `ldproxy` not found

```bash
cargo install ldproxy
```

### Stale build artifacts after changing ESP-IDF or chip target

```bash
rm -rf crates/matchbox-esp32-runner/target
rm -rf target/esp32_stubs
```

Then retry the full flash.

### Monitor already running

```bash
# Find and kill the existing monitor process
pkill -f espflash.monitor
# or
lsof /dev/ttyACM0
```

### Serial device busy

If another process (monitor, serial terminal, IDE) holds the port:

```bash
lsof /dev/ttyACM0
# Kill the owning process or close the other application
```

### Device not responding after flash

Press the **EN/RST** button on the ESP32 board, or use `espflash reset`:

```bash
espflash reset --port /dev/ttyACM0
```

## Verification Checklist

After following this skill, confirm:

- [ ] ESP-IDF environment activates without errors (`source /home/jacob/esp/esp-idf/export.sh`)
- [ ] `espup`-managed Rust toolchain reports correct Xtensa/RISC-V targets
- [ ] `ldproxy` is installed and on PATH
- [ ] Serial device is writable by your user (no `sudo` needed)
- [ ] MatchBox CLI binary exists at `/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox`
- [ ] `--full-flash` succeeds and flashes all partitions (nvs, otadata, phy, factory, coredump, storage)
- [ ] `--esp32-web --full-flash` builds web-enabled firmware and auto-deploys route table
- [ ] Monitor output shows MatchBox boot and script execution
- [ ] Fast deploy (`--flash`) completes in ~1 second and writes to storage partition at 0x320000
- [ ] Watch mode detects file changes and auto-redeploys
- [ ] Manual flash fallback via `espflash flash` works if automated flash fails

## Related Skills

- **coredump-esp32** — Reading ESP32 coredumps from MatchBox apps
- **debug-esp32-app** — Debugging ESP32 MatchBox applications
- **build-esp32-app** — Authoring MatchBox ESP32 applications
