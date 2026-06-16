# MatchBox ESP32 Mouse Jiggler

This project is a BoxLang mouse jiggler script intended to run on an ESP32-S2 or
ESP32-S3 with native USB-OTG support.

The ESP32 starts its own Wi-Fi access point, serves a small control page, and
lets you trigger bounded USB mouse movements from a browser.

## Hardware

Use an ESP32-S2 or ESP32-S3 board connected through its native USB port. Classic
ESP32 and ESP32-C3 boards cannot enumerate as a USB HID mouse through their USB
serial bridge.

## MatchBox Location

The MatchBox repo is expected at:

```bash
/home/jacob/dev/ortus-boxlang/matchbox
```

The path `/dev/ortus-boxlang/matchbox` does not exist on this machine.

## ESP32 HID BIFs

This app uses ESP32 Wi-Fi and HID BIFs provided by the MatchBox ESP32 runner.
`Application.bx` configures the device at boot:

```boxlang
esp32WifiAccessPoint( ssid, password )
esp32RegisterAsHID( name )
```

The `/move` endpoint then sends mouse reports:

```boxlang
esp32USBMouseMove( dx, dy )
```

`esp32RegisterAsHID( name )` configures the USB product name before HID is
registered. These BIFs are intended for ESP-IDF builds on ESP32-S2 or ESP32-S3.

## Deploy

Activate ESP-IDF and the Rust ESP toolchain first:

```bash
source /path/to/esp-idf/export.sh
export RUSTUP_TOOLCHAIN=esp
```

Build and flash the native fusion firmware:

```bash
cd /home/jacob/dev/ortus-boxlang/matchbox
cargo run -- /home/jacob/dev/jbeers/mouse-jiggler/Application.bx --target esp32 --chip esp32s3 --esp32-web --strip-source --full-flash
```

Use `--full-flash` after changing the MatchBox ESP32 runner, because the HID
BIFs are compiled into the firmware. For script-only edits after the firmware
already contains the BIFs, use the fast bytecode flash:

```bash
cd /home/jacob/dev/ortus-boxlang/matchbox
cargo run -- /home/jacob/dev/jbeers/mouse-jiggler/Application.bx --target esp32 --chip esp32s3 --esp32-web --strip-source --flash
```

If your board is not an ESP32-S3, replace `esp32s3` with the matching MatchBox
chip value.
