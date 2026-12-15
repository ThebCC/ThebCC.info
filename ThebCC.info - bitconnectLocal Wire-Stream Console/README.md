<div align="center">

<img src="BCC.png" alt="bitconnectCoin Emblem" width="76" /> &nbsp;&nbsp; <img src="BCCX.webp" alt="bitconnectX Emblem" width="76" />

# ThebCC.info - bitconnectLocal Wire-Stream Console

**Zero-RPC • Dual-Chain (`BCC` + `BCCX`) 4:3 CRT Wire Broadcast • Live 100-Block Telemetry**

![Release](https://img.shields.io/badge/RELEASE-V1.0-f38b1c?style=for-the-badge)
![Mode](https://img.shields.io/badge/MODE-ZERO--RPC%20READ--ONLY-1fc8a9?style=for-the-badge)
![Python](https://img.shields.io/badge/PYTHON-3.10%2B-3f3f3f?style=for-the-badge)
![Platform](https://img.shields.io/badge/PLATFORM-WINDOWS%20%7C%20LINUX%20%7C%20MACOS-2d2d2d?style=for-the-badge)

</div>

> [!IMPORTANT]
> **100% Zero-RPC, Zero-Socket & Zero-Disk-Write Architecture:** Like every tool in the **ThebCC.info** suite, the **bitconnectLocal Wire-Stream Console** runs purely in volatile RAM and reads `blk0001.dat` via an OS read-only (`"rb"`) handle—never opening network ports, never saving state files or logs, and never touching `wallet.dat`, `peers.dat`, or `.conf` files.

---

## Screenshots

| Startup Splash | Live 4:3 CRT Broadcast Console |
| :---: | :---: |
| ![Startup Splash](screenshots/splash-screen.PNG) | ![Live 4:3 CRT Broadcast Console](screenshots/dashboard-live.PNG) |

---

## Core Architecture & Security Guarantees

- **Zero RPC / Zero Network Sockets:** Connects directly to your local full nodes' flat-file block storage (`blk0001.dat`). Requires no `server=1`, `rpcuser`, `rpcpassword`, or external API endpoints.
- **100% Read-Only (`"rb"`) & Zero-Byte Disk Footprint:** Opens `blk0001.dat` strictly in read-only binary mode and performs all parsing, windowing, and rendering in volatile RAM.
- **Non-Modifying Wallet Lock Detection:** Detects whether your local **BCC** or **BCCX** Qt wallet/daemon is actively running via non-destructive OS lock checks on `.lock` / `blk0001.dat`.
- **Bounded Tail-Streaming (`100-Block Window`):** Seeks straight to the trailing bytes of `blk0001.dat` on startup and incrementally parses only newly appended blocks every 2 seconds, keeping CPU and RAM overhead minimal even on older hardware.

---

## Dual-Chain Live Telemetry (`BCC` & `BCCX`)

Designed in an authentic 4:3 CRT studio broadcast layout (`1120×840`), **bitconnectLocal** works across both **bitconnectCoin (`BCC`)** and **bitconnectX (`BCCX`)** simultaneously without time-travel scrubbing, recheck loops, or synthetic forward forecasting:

- **Side-by-Side Chain Columns:** Monitors `BCC • bitconnectCoin` (orange) and `BCCX • bitconnectX` (mint-teal) together with a shared top header, `LAST HIT` / `TWIN PULSE` indicator, momentum beam, and lower-third chyron ticker.
- **Decadeometers:** Tracks elapsed time through each chain's 10-year cycle (`DECADE 0` → `DECADE 1`) to `0.001%`.
- **8-Tier Distribution Silos (`BCC TIERS` & `BCCX TIERS`):**
  - **BCC:** Classifies spendable outputs across 8 value tiers (`< 0.1` to `10K+`) with animated drop orbs on incoming blocks.
  - **BCCX:** Classifies reconstructed pre-split, pre-reward staked inputs across 8 tiers (`< 960` baseline up to `1M+`) with live sub-960 stake tracking.
- **Log-Scale Scatter Plot & Merkle Sigil:** Plots the trailing 100 blocks chronologically (oldest → tip) alongside a deterministic 8×8 visual **Merkle Sigil** derived from the tip block's Merkle root.
- **20-Signal Live Matrix:** Tracks `BLOCK PACE`, `FORKS`, `DIFFICULTY`, `UTXO GROWTH`, `NODE STYLE`, `PRESSURE`, `SPREAD` (Gini), `SCHEDULES`, `QUIET HOURS`, `WALLET MODE`, `STAKE SHARE`, `MEDIAN UTXO` / `MED STAKE`, `TRANSFERS`, `SCRIPTS` (`P2PK` / `P2PKH`), `HEADER HASH` (zero bits), `CLOCK SYNC`, `CHAIN LINKS`, `COIN AGE`, `NEXT BLOCK` (P25–P75 window), and `PACE TREND`.

---

## Time-Travel & Mining Telemetry vs. Wire-Stream Console

| Aspect | Time-Travel & Mining Telemetry | bitconnectLocal Wire-Stream Console |
| :--- | :--- | :--- |
| **Primary Focus** | Historical block-by-block scrubbing (`1x` / `2x` / `4x`), forensic slice rechecks, and forward projection (`Forecast 100`) | Continuous 24/7 live dual-chain broadcast (`BCC` + `BCCX`) |
| **Chain Coverage** | Single-chain replay & mining/staking forensic inspection | Side-by-side dual-chain (`BCC` and `BCCX`) telemetry & cross-chain cadence |
| **Replay / Recheck / Forecast** | Interactive time-travel playback, manual slice re-evaluation, and extrapolated future cadence/difficulty | No replay scrubbing, recheck passes, or synthetic forecasting—strictly live trailing 100-block wire state |
| **Visual Presentation** | Widescreen forensic feed & projection dashboard | Fixed 4:3 CRT studio monitor (`1120×840`) with silos, scatter plot, Merkle Sigil, and 20-signal grid |

---

## Requirements & Running from Source

- **Python:** 3.10+ (with standard library `tkinter`)
- **Dependency:** `Pillow` (`PIL`)

```bash
pip install pillow
python widget_app.py