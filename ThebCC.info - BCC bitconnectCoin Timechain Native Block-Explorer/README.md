<div align="center">

<img src="BCC.png" alt="bitconnectCoin Emblem" width="84" />

# ThebCC.info - BCC bitconnectCoin Timechain Native Block-Explorer

**Zero-RPC • 100% Volatile RAM • Read-Only (`"rb"`) Local Block Stream & Inspector**

![Release](https://img.shields.io/badge/RELEASE-V1.2-f38b1c?style=for-the-badge)
![Mode](https://img.shields.io/badge/MODE-ZERO--RPC%20READ--ONLY-f38b1c?style=for-the-badge)
![Python](https://img.shields.io/badge/PYTHON-3.10%2B-3f3f3f?style=for-the-badge)
![Platform](https://img.shields.io/badge/PLATFORM-WINDOWS%20%7C%20LINUX%20%7C%20MACOS-2d2d2d?style=for-the-badge)

</div>

> [!IMPORTANT]
> **Zero-RPC, Volatile RAM & Read-Only Architecture:** Runs 100% in volatile memory and reads block data files (`blk0001.dat`) strictly via a read-only (`"rb"`) file handle. It never uses RPC, never writes config files, logs, or indexes to disk, and never opens or modifies `wallet.dat`, `peers.dat`, or `.conf` files.

---

## Screenshots

| Startup Splash | Fullscreen Blockstream |
| :---: | :---: |
| ![Startup Splash](screenshots/splash-screen.PNG) | ![Fullscreen Dashboard](screenshots/dashboard-fullscreen.PNG) |

| Live Tail View | No Node Sync |
| :---: | :---: |
| ![Live Dashboard](screenshots/dashboard-live.PNG) | ![No Node Sync View](screenshots/dashboard-node-close.PNG) |

| Pinned Block Lookup (`#1`) |
| :---: |
| ![Block #1 Lookup](screenshots/dashboard-search-block-1.PNG) |

---

## Key Features

* **5 Centered Top Metrics (Shortest → Longest Timeframe):**
  * **BLOCK HEIGHT** (highlighted in orange) — latest height in the loaded window
  * **LAST BLOCK** — live elapsed age since the newest block timestamp
  * **NEXT BLOCK EXPECTED** — arrival pace estimate based on the median interval (explicitly marked as an estimate)
  * **MEDIAN INTERVAL** — median spacing between consecutive blocks in the loaded window
  * **BLOCK SPEED** — average blocks per hour alongside the shortest-to-longest gap
* **Local-Only Timestamps:** Every timestamp in the table and inspector uses your system's local timezone with zero UTC labels or conversions.
* **4-Column Vertical Gradient Blockstream Table:** Displays evenly scaled, centered `Height`, `Time`, `Age`, and `Kind` columns (`Proof of Stake Split`, `Proof of Stake`, or `Block`) with the newest block lightest at the top stepping down into deeper amber.
* **Scroll-Preserving Raw Wire Block Inspector:** Displays header version, `nTime` presence, payload size, wire frame length, file byte offset, block hash, previous block hash, chain-link verification against the loaded window, Merkle root, leading zero bits, target `nBits`, nonce, transaction/input/positive-output counts, observed block output sum, per-transaction inputs/outputs/scripts/raw hex, 80-byte header hex, full payload hex, and parsed fields—preserving your scroll position across live background refreshes and including an explicit honesty note that raw wire data alone cannot prove spent inputs, exact fees, UTXO status, main-chain status, or future yield.
* **Focused Search & Confirmations:** Searches strictly by **block height**, **block hash**, or **transaction ID** (active RAM first, then chunked read-only file scan). Matching a transaction ID pins the block in the inspector and shows confirmations relative to the loaded window tip.
* **Node Lock & Sync Status Badge:**
  * **Synced** (orange + animated `bitconnectPlanet.webp`) when block data is loaded and a local node lock is held
  * **No Node Sync** (`bitconnectPlanet.webp` hidden) when no active node lock is detected
  * **No Data** (`bitconnectPlanet.webp` hidden) before a block window is loaded
* **Resizable, Screen-Clamped Window:** Unlocked (`resizable(True, True)`) with screen-aware default sizing, debounced layout refits, and dynamic column, KPI box, and inspector title fitting.

---

## Compatibility

<div align="center">
  <img src="BC1.png" alt="BCC Legacy" width="22" /> <b>BCC</b> &nbsp;&nbsp;
  <img src="BC2.png" alt="BCC Release" width="22" /> <b>BCC</b>
</div>

Reads local **bitconnectCoin (`BCC`)** flat-file block streams (`blk0001.dat`) in memory.

---

## Project Files

| File | Purpose |
| :--- | :--- |
| `widget_app.py` | Native Tkinter GUI explorer with volatile RAM state, local timestamps, node sync badge, 4-column blockstream table, and scroll-preserving raw wire block inspector |
| `chain_reader.py` | Zero-RPC, read-only (`"rb"`) bounded tail reader (`512 KB` startup seek, `4 MB` fallback) and chunked block/hash/txid lookup engine |
| `bcc_timechain_cli.py` | Lightweight terminal companion printing live snapshots from the same read-only reader using local time |
| `BCC.png`, `BC1.png`, `BC2.png`, `bitconnectPlanet.webp`, `bitconnectSplash.gif` | Local UI icons, node status globe, and 2-second splash animation assets |

---

## Requirements & Running from Source

* **Python:** 3.10+ (with standard library `tkinter`)
* **Optional Dependency (for splash, icons, and planet animation):** `Pillow` (`PIL`)

```bash
pip install pillow
python widget_app.py

# Single snapshot and exit
python bcc_timechain_cli.py --once

# Live refresh every 3 seconds (default)
python bcc_timechain_cli.py --interval 3.0

# Specify a custom block file path
python bcc_timechain_cli.py --blk /path/to/blk0001.dat
