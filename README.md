# QUALIA MaixCAM

QUALIA is a poetic sensing terminal built for MaixCAM. It records speech, captures blurred visual traces, sends audio and image context to Qwen ASR / Qwen-VL, generates bilingual poetry, and prints the English poem through a DP-628 thermal printer.

The project is designed as a small embodied writing machine: it listens to a moment, sees it imperfectly, turns that trace into language, and leaves the result as a thermal paper artifact.

## Hardware

- MaixCAM
- DP-628 TTL thermal printer
- Independent USB-C power supply for the printer
- TTL UART wiring
- Network access for DashScope / Qwen API calls

## Wiring

```text
MaixCAM TX  → DP-628 TTL RX
MaixCAM GND → DP-628 TTL GND
Printer USB-C independent power supply
Do not connect MaixCAM VBUS to printer VH
UART: /dev/ttyS0
Baudrate: 9600
```

## Software Setup

1. Copy `config.example.py` to `config.py`.
2. Put your own DashScope API key in `config.py`.
3. Keep `config.py` private. It is ignored by `.gitignore`.
4. Make sure MaixCAM can access the network.
5. Install or enable the MaixCAM runtime modules used by the script: camera, display, touchscreen, audio, UART, and image support.

## How to Run

Copy the project files to MaixCAM and run:

```bash
python main.py
```

The app captures audio to `/root/qualia_whisper.wav`, sends it for Qwen ASR, combines it with camera imagery, asks Qwen-VL to create a poem, displays the result, and prints the English poem through the DP-628 printer.

## Packaging as MaixCAM App

The included `app.yaml` and `app.png` are prepared for MaixVision / MaixCAM app packaging.

Expected app files:

```text
main.py
app.yaml
app.png
config.py
```

Do not include `config.py` in a public GitHub repository. Add it only on your local device or during private deployment.

## Notes

- This repository intentionally includes `config.example.py` instead of a real API key.
- The printer receives English text only for stable thermal output.
- Runtime audio files, zip packages, and build output are ignored.
- The default UART is `/dev/ttyS0` at `9600` baud.
- If the printer does not respond, check TX/RX direction, shared GND, and independent printer power first.
