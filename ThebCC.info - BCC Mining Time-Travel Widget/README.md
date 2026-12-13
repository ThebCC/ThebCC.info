<div align="center">

<img src="BCC.png" alt="Bitconnectcoin Emblem" width="84" />

# ThebCC.info — BCC Mining Time-Travel Widget

**Zero-RPC • Bidirectional 100-Block Time-Travel Replay • 100-Block Forward Difficulty & Cadence Forecast**

![Release](https://img.shields.io/badge/RELEASE-V1.1-f38b1c?style=for-the-badge)
![Mode](https://img.shields.io/badge/MODE-ZERO--RPC%20READ--ONLY-22c55e?style=for-the-badge)
![Python](https://img.shields.io/badge/PYTHON-3.12%2B-3f3f3f?style=for-the-badge)
![Platform](https://img.shields.io/badge/PLATFORM-WINDOWS%20%7C%20LINUX%20%7C%20MACOS-2d2d2d?style=for-the-badge)

</div>

> [!IMPORTANT]
> **100% Zero-RPC, Zero-Socket & Zero-Disk-Write Architecture:** Like every tool in the **ThebCC.info** suite, the Time-Travel Widget runs purely in volatile RAM and reads `blk0001.dat` via an OS read-only (`"rb"`) handle—never opening ports, never saving files, and never touching `wallet.dat`, `peers.dat`, or `bitconnect.conf`.

---

## What's New in v1.1 (Widescreen Time-Travel Console)

* **Bidirectional 100-Block Time-Travel Scrubbing (`1×` / `2×` / `4×`)** — Step backward and forward block-by-block through the trailing 100 mined blocks using `Left` / `Right` arrow keys, pause (`P`) on any sub-second flurry or whale stake, or sweep through history at `1×`, `2×`, or `4×` speed with deterministic slice recomputation.
* **100-Block Forward Extrapolation (`Forecast 100` / Key `F`)** — Projects up to 100 blocks into the future using the observed 100-block median inter-block cadence and clamped per-block geometric difficulty drift—explicitly labeled `FORECAST` and `(projected)` so mathematical trend projections are never confused with confirmed wire history.
* **Expanded 14-Row Widescreen Telemetry** — Adds dedicated live readouts for **Proof-of-Stake vs Proof-of-Work** (`BCC PoS • BCC PoW`), **Average Output & Next Block** (mean UTXO size plus live median-pace arrival countdown), **Block Payload & Footprint**, and **Protocol & Nonce Stamp**.
* **7-Line Forensic Local File Proof & 14-Row Blockstream Feed** — Surfaces median gap, interval spread (`±`), Gini dispersion, largest-to-median output ratio, window input-to-output flow, block byte bounds, and full per-block wire details (`BCC`, `bytes`, `zero bits`, and `#staker` ID).

---

## Screenshots

| Live Widescreen Console | Time-Travel Replay & Forecast |
| :---: | :---: |
| ![Live Widescreen Console](screenshots/dashboard-live.PNG) | ![Time-Travel Replay](screenshots/dashboard-replay.PNG) |

---

## Keyboard Shortcuts

| Key | Action |
| :--- | :--- |
| `R` or `Space` | Start / stop 100-block time-travel replay + 100-block forecast |
| `F` | Jump directly into the **Forecast 100** future extrapolation phase |
| `P` | Pause / resume time-travel playback |
| `Left` / `Right` | Scrub backward / forward one block at a time while paused |
| `1` / `2` / `4` | Switch playback speed (`1×`, `2×`, `4×`) |
| `U` | Update now (read newly appended blocks) |
| `F5` | Recheck now (re-read trailing 100 blocks fresh from disk) |
| `Esc` | Stop time-travel mode or unpin selected blockstream tile |

---

## Running & Building

```bash
pip install pillow pyinstaller
python widget_app.py
