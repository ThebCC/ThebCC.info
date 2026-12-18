<div align="center">

<img src="ThebCC.info%20-%20BCC%20bitconnectCoin%20Timechain%20Native%20Block-Explorer/BCC.png" alt="BitconnectCoin Emblem" width="88" />

# ThebCC.info

**Open-Source, Zero-RPC Desktop Tooling for the BitconnectCoin (BCC) & BitconnectX (BCCX) Community**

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

- **Zero RPC & Zero Network Exposure** — Reads local `blk0001.dat` files directly in read-only binary mode (`"rb"`). Never requires `server=1`, plaintext `rpcuser` / `rpcpassword`, or open localhost ports, and never touches `wallet.dat`, `peers.dat`, or configuration files.
- **Zero-Byte Disk Footprint** — Runs 100% in volatile RAM with zero SQLite databases, zero log files, zero config files, and zero Windows Registry, macOS `.plist`, or Linux service modifications.
- **Honest Raw-Wire Forensics** — Parses wire frames (`0x325e6f86` for `BCC` and `0xb8087209` for `BCCX`) directly from local block data without guessing or inventing unprovable estimates from single-block bytes.
- **Self-Contained Cross-Platform Delivery** — Built on Python's standard library (`tkinter`, `struct`, `hashlib`, `statistics`, `threading`) and `Pillow`, with release workflows packaging standalone archives for **Windows**, **Linux / Ubuntu**, and **macOS**.

---

## Applications in This Repository

| Application | Form Factor | Status / Release | Best For |
| :--- | :--- | :--- | :--- |
| **[ThebCC.info - BCC bitconnectCoin Timechain Native Block-Explorer](./ThebCC.info%20-%20BCC%20bitconnectCoin%20Timechain%20Native%20Block-Explorer)** | Resizable Desktop (`GUI + CLI`) | `v1.2` | Native `BCC` blockstream & raw-wire inspector with a 4-column gradient table (`Height`, `Time`, `Age`, `Kind`), scroll-preserving raw wire inspector, block/hash/txid search, and local node lock indicator. |
| **[ThebCC.info - bitconnectLocal Wire-Stream Console](./ThebCC.info%20-%20bitconnectLocal%20Wire-Stream%20Console)** | CRT 4:3 Broadcast (`1120 × 840`) | `v1.3` | Dual-chain (`BCC` + `BCCX`) live broadcast console with bounded `512 KB` tail-seek, live Decadeometers, UTXO & stake silos, 100-block scatter plots, `8×8` Merkle sigils, chyron headlines, and live wire signals. |
| **[ThebCC.info - BCC Mining Time-Travel Widget](./ThebCC.info%20-%20BCC%20Mining%20Time-Travel%20Widget)** | Widescreen (`1216 × 662`) | `v1.1` | Two-column `BCC` forensic console with live metrics, 14-row blockstream tape, local proof lines, `1×/2×/4×` replay scrubbing, and 100-block projection. |
| **[ThebCC.info - BCC Mining Telemetry Widget](./ThebCC.info%20-%20BCC%20Mining%20Telemetry%20Widget)** | Portrait (`760 × 882`) | `v1.0` | Compact single-column live `BCC` dashboard beside `bitconnect-qt` with core telemetry metrics, UTXO tier bars, 50-block tape, and 100-block replay. |

---

## Latest Release Highlight: BCC Timechain Native Block-Explorer (`v1.2`)

<div align="center">

<img src="ThebCC.info%20-%20BCC%20bitconnectCoin%20Timechain%20Native%20Block-Explorer/screenshots/splash-screen.PNG" alt="BCC Timechain Native Block-Explorer Startup Splash" width="240" />

<br />

<img src="ThebCC.info%20-%20BCC%20bitconnectCoin%20Timechain%20Native%20Block-Explorer/screenshots/dashboard-live.PNG" alt="BCC Timechain Native Block-Explorer Live Dashboard" width="880" />

</div>

- **4-Column Gradient Blockstream & Raw Wire Inspector** — Displays evenly scaled `Height`, `Time`, `Age`, and `Kind` rows alongside full parsed header fields, transaction inputs/outputs/scripts/hex, raw 80-byte header and payload hex, and explicit wire-data honesty notes.
- **Scroll-Locked Live Polling & Search** — Preserves your inspector scroll position across live background refreshes, supports block height, block hash, and transaction ID lookups (active RAM first, then chunked read-only scan), and shows `Synced` / `No Node Sync` / `No Data` status.
- **Companion CLI (`bcc_timechain_cli.py`)** — Prints live or single-shot (`--once`) local-time snapshots straight from the same read-only `LiveLatestChainReader` engine.

---

## Quick Start

### Standalone Binaries
Download platform archives and `SHA256SUMS.txt` checksums from the **[Releases](https://github.com/ThebCC/ThebCC.info/releases)** page.

### Run From Source

```bash
pip install pillow

# BCC bitconnectCoin Timechain Native Block-Explorer (v1.2)
python "ThebCC.info - BCC bitconnectCoin Timechain Native Block-Explorer/widget_app.py"

# Companion CLI snapshot
python "ThebCC.info - BCC bitconnectCoin Timechain Native Block-Explorer/bcc_timechain_cli.py" --once

# Dual-Chain Wire-Stream Console (BCC + BCCX)
python "ThebCC.info - bitconnectLocal Wire-Stream Console/widget_app.py"

# BCC Time-Travel Widget
python "ThebCC.info - BCC Mining Time-Travel Widget/widget_app.py"

# BCC Mining Telemetry Widget
python "ThebCC.info - BCC Mining Telemetry Widget/widget_app.py"
