<div align="center">

<img src="ThebCC.info%20-%20BCC%20Mining%20Telemetry%20Widget/BCC.png" alt="Bitconnectcoin Emblem" width="88" />

# ThebCC.info

**Open-Source, Zero-RPC Desktop Tooling for the Bitconnectcoin (BCC) Community**

![Maintainer](https://img.shields.io/badge/MAINTAINER-%40THEBCC-f38b1c?style=for-the-badge)
![Architecture](https://img.shields.io/badge/ARCHITECTURE-ZERO--RPC%20READ--ONLY-22c55e?style=for-the-badge)
![License](https://img.shields.io/badge/LICENSE-MIT-3f3f3f?style=for-the-badge)
![OS](https://img.shields.io/badge/OS-WINDOWS%20%7C%20LINUX%20%7C%20MACOS-2d2d2d?style=for-the-badge)

[ThebCC.app](https://thebcc.app) • [Releases](https://github.com/ThebCC/ThebCC.info/releases) • [Official BCC Wallet Setup](https://github.com/bitconnectcoin/bitconnectcoin/tree/master/setup)

</div>

---

## Core Philosophy

Every desktop tool under **ThebCC.info** is engineered around **verifiable, read-only local data** and zero exposure of your staking node:

* **Zero RPC & Zero Network Exposure** — Reads your local `blk0001.dat` directly in read-only binary mode (`"rb"`). Never requires `server=1`, plaintext `rpcuser` / `rpcpassword`, or open localhost ports, and never touches `wallet.dat`, `peers.dat`, or `bitconnect.conf`.
* **Zero-Byte Disk Footprint** — Runs 100% in volatile RAM (`~1.38 MB` peak parser memory, `0.1 ms` idle 1 Hz polling) with zero SQLite databases, zero log files, zero config files, and zero Windows Registry, macOS `.plist`, or Linux service modifications.
* **Zero-Index Wire Forensics** — Parses Proof-of-Stake coinstake splits, 6-hex-character `SHA256(scriptPubKey)` staker fingerprints, Gini wealth dispersion, 8-tier UTXO distributions, compact `nBits` target difficulty, double-SHA256 leading-zero bit depth, and sub-second flurry streaks directly from raw wire frames (`0x325e6f86`).
* **Self-Contained Cross-Platform Delivery** — Built exclusively on Python's standard library (`tkinter`, `struct`, `hashlib`, `statistics`, `threading`) and `Pillow`, packaged into standalone, double-clickable native binaries for **Windows**, **Linux / Ubuntu**, and **macOS**.

---

## Applications in This Repository

| Application | Form Factor | Version | Best For |
| :--- | :--- | :--- | :--- |
| **[ThebCC.info - BCC Mining Telemetry Widget](./ThebCC.info%20-%20BCC%20Mining%20Telemetry%20Widget)** | Portrait (`760 × 882`) | `v1.0` | Compact single-column live dashboard beside `bitconnect-qt` with 10 core telemetry metrics, 8-tier UTXO bars, 50-block tape, and 100-block replay. |
| **[ThebCC.info - BCC Mining Time-Travel Widget](./ThebCC.info%20-%20BCC%20Mining%20Time-Travel%20Widget)** | Widescreen (`1216 × 662`) | `v1.1` | Full two-column forensic console with 14 live metrics (`Proof-of-Stake vs Proof-of-Work`, next-block cadence outlook), 14 blockstream rows, 7 local proof lines, `1×/2×/4×` bidirectional scrubbing, and **Forecast 100** extrapolation. |

---

## Quick Start (From Source)

```bash
pip install pillow
python "ThebCC.info - BCC Mining Time-Travel Widget/widget_app.py"
