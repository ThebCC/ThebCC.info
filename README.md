<div align="center">

<img src="ThebCC.info%20-%20BCC%20Mining%20Telemetry%20Widget/BCC.png" alt="Bitconnectcoin Emblem" width="88" />

# ThebCC.info

**Open-Source, Zero-RPC Desktop Tooling for the Bitconnectcoin (BCC) & BitconnectX (BCCX) Community**

![Maintainer](https://img.shields.io/badge/MAINTAINER-%40THEBCC-f38b1c?style=for-the-badge)
![Architecture](https://img.shields.io/badge/ARCHITECTURE-ZERO--RPC%20READ--ONLY-22c55e?style=for-the-badge)
![License](https://img.shields.io/badge/LICENSE-MIT-3f3f3f?style=for-the-badge)
![OS](https://img.shields.io/badge/OS-WINDOWS%20%7C%20LINUX%20%7C%20MACOS-2d2d2d?style=for-the-badge)

- [ThebCC.app](https://thebcc.app)
- [Releases](https://github.com/ThebCC/ThebCC.info/releases)
- [Official BCC & BCCX Software Releases](https://github.com/bitconnectcoin)

</div>

---

## Core Philosophy

Every desktop tool under **ThebCC.info** is engineered around **verifiable, read-only local data** and zero exposure of your staking node:

- **Zero RPC & Zero Network Exposure** — Reads your local `blk0001.dat` archives directly in read-only binary mode (`"rb"`). Never requires `server=1`, plaintext `rpcuser` / `rpcpassword`, or open localhost ports, and never touches `wallet.dat`, `peers.dat`, or configuration files.
- **Zero-Byte Disk Footprint** — Runs 100% in volatile RAM (`~1.38 MB` peak parser memory, `0.1 ms` idle polling) with zero SQLite databases, zero log files, zero config files, and zero Windows Registry, macOS `.plist`, or Linux service modifications.
- **Zero-Index Dual-Chain Wire Forensics** — Parses Proof-of-Stake coinstake splits, pre-split staked inputs, 6-hex-character `SHA256(scriptPubKey)` staker fingerprints, Gini dispersion, 8-tier UTXO distributions, compact `nBits` target difficulty, double-SHA256 leading-zero bit depth, and sub-second flurry streaks directly from raw wire frames (`0x325e6f86` for `BCC` and `0xb8087209` for `BCCX`).
- **Self-Contained Cross-Platform Delivery** — Built exclusively on Python's standard library (`tkinter`, `struct`, `hashlib`, `statistics`, `threading`) and `Pillow`, packaged into standalone, double-clickable native binaries for **Windows**, **Linux / Ubuntu**, and **macOS**.

---

## Applications in This Repository

| Application | Form Factor | Version | Best For |
| :--- | :--- | :--- | :--- |
| **[ThebCC.info - bitconnectLocal Wire-Stream Console](./ThebCC.info%20-%20bitconnectLocal%20Wire-Stream%20Console)** | CRT 4:3 Broadcast (`1120 × 840`) | `v1.3` | **Dual-chain (`BCC` + `BCCX`) 24/7 live broadcast monitor** with bounded `512 KB` tail-seek, live Decadeometers, 8-tier UTXO & pre-split stake silos, 100-block log-scale scatter plots, `8×8` tip Merkle sigils, lower-third breaking news chyron, and **40 real-time signals** (20 per chain). |
| **[ThebCC.info - BCC Mining Time-Travel Widget](./ThebCC.info%20-%20BCC%20Mining%20Time-Travel%20Widget)** | Widescreen (`1216 × 662`) | `v1.1` | Full two-column `BCC` forensic console with 14 live metrics (`Proof-of-Stake vs Proof-of-Work`, next-block cadence outlook), 14 blockstream rows, 7 local proof lines, `1×/2×/4×` bidirectional scrubbing, and **Forecast 100** extrapolation. |
| **[ThebCC.info - BCC Mining Telemetry Widget](./ThebCC.info%20-%20BCC%20Mining%20Telemetry%20Widget)** | Portrait (`760 × 882`) | `v1.0` | Compact single-column live `BCC` dashboard beside `bitconnect-qt` with 10 core telemetry metrics, 8-tier UTXO bars, 50-block tape, and 100-block replay. |

---

## Featured Release: bitconnectLocal Wire-Stream Console (`v1.3`)

<div align="center">

<img src="ThebCC.info%20-%20bitconnectLocal%20Wire-Stream%20Console/screenshots/splash-screen.PNG" alt="bitconnectLocal Wire-Stream Console bX Boot Splash" width="160" />

<br />

<img src="ThebCC.info%20-%20bitconnectLocal%20Wire-Stream%20Console/screenshots/dashboard-live.PNG" alt="bitconnectLocal Wire-Stream Console Dual-Chain Live Dashboard" width="880" />

</div>

- **Side-by-Side Dual-Chain Broadcast Deck (`BCC` + `BCCX`)** — Tracks live chain heights, highlights the latest block hit (`LAST HIT` / `TWIN PULSE`), balances real-time block cadence across the **Dual-Chain Momentum Beam**, and rotates live network headlines in the lower-third chyron.
- **Decadeometer Progress Bars** — Live cycle countdowns from each chain's Genesis block (`2016-12-24` for `BCC` approaching its 10-year milestone, and `2018-02-11` for `BCCX`).
- **8-Tier UTXO & Pre-Split Stake Silos + `8×8` Merkle Sigils** — Animated falling-orb silos and rolling 100-block log-scale scatter plots (`< 0.1` to `10K+ BCC` spendable outputs; `< 960` baseline up to `1M+ BCCX` reconstructed pre-split staked inputs), paired with deterministic symmetric sigils generated in RAM from each tip's Merkle root.
- **40 Live Signals (20 per Chain)** — Block pace (`blocks/hr`), fork/sibling detection, difficulty drift, Gini dispersion, P2PK/P2PKH script ratios, double-SHA256 zero-bit depth, clock-skew checks, coin-age turnover, and P25–P75 next-block arrival windows.

---

## Quick Start

### Standalone Binaries (Recommended)
Download the latest prebuilt archive for **Windows**, **macOS**, or **Linux / Ubuntu** (with `SHA256SUMS.txt` verification) from the **[Releases](https://github.com/ThebCC/ThebCC.info/releases)** page—no Python installation required.

### Run From Source

```bash
pip install pillow

# Dual-Chain Wire-Stream Console (BCC + BCCX)
python "ThebCC.info - bitconnectLocal Wire-Stream Console/widget_app.py"

# BCC Time-Travel Widget
python "ThebCC.info - BCC Mining Time-Travel Widget/widget_app.py"

# BCC Mining Telemetry Widget
python "ThebCC.info - BCC Mining Telemetry Widget/widget_app.py"
