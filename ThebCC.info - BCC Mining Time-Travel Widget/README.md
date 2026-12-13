<div align="center">
  <img src="BCC.png" alt="Bitconnectcoin Emblem" width="84" />
  <h1>ThebCC.info — BCC Mining Telemetry Widget (Landscape)</h1>
  <p>
    <strong>Zero-RPC • Read-Only Binary Forensics • Live Proof-of-Stake &amp; Timechain Telemetry</strong>
  </p>
  <p>
    <img src="https://img.shields.io/badge/Release-v1.0-f38b1c?style=for-the-badge" alt="Release v1.0" />
    <img src="https://img.shields.io/badge/Mode-Zero--RPC%20Read--Only-22c55e?style=for-the-badge" alt="Zero-RPC Read-Only" />
    <img src="https://img.shields.io/badge/Python-3.12%2B-363636?style=for-the-badge&logo=python&logoColor=ffa938" alt="Python 3.12+" />
    <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-2d2d2d?style=for-the-badge" alt="Cross-Platform" />
  </p>
</div>

---

> [!IMPORTANT]
> **100% Zero-RPC & Zero-Footprint Architecture:** This widget never opens RPC ports, never binds network sockets, and never writes to your wallet directory. It parses your local `blk0001.dat` file directly in read-only binary mode (`"rb"`), keeping your private keys and running daemon completely isolated.

## ✨ Key Capabilities

* **Live 100-Block Rolling Forensics** — Monitors newest block arrival age, chain continuity and cadence (blocks per hour, average/median intervals, flurry detection), block gap range, transaction and UTXO density, windowed BCC output volume, network target difficulty (`bits`), double-SHA256 leading-zero bit depth, Proof-of-Stake share, coinstake split percentage, and active staker script fingerprints.
* **8-Tier UTXO Distribution & Gini Coefficient** — Tracks real-time stake output distribution across 8 BCC tiers (`< 0.1` through `10,000+ BCC`) alongside the live **Gini Coefficient** and largest/smallest transaction outputs.
* **Interactive 50-Block Timechain Tape** — Visualizes the latest 50 blocks with transaction spike bars, flurry highlights, and golden kernel hash outlines. Hover or click any block tile to pin and inspect its transaction count, output count, BCC volume, staker ID, and leading-zero hash bits.
* **Chronological 100-Block Replay Mode** — Step chronologically through the trailing 100 blocks across the entire dashboard (`R` or `Space`) to watch stake distribution, issuance, and network velocity unfold block by block.
* **Wallet-Aware & Snapshot-Ready** — Automatically detects when the desktop wallet is running (`Synced`) or closed (`Wallet Offline`), and lets you load or cycle through archived `blk*.dat` snapshots (`Choose Data File` / `Snapshots`).
* **Local File Proof Beacon** — Displays live binary scan metrics (scan duration in milliseconds, bytes read/parsed, magic-header matches `0x325e6f86`, and byte read offset) so every metric is verifiable on disk.

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| **`R`** or **`Space`** | Start or stop the **100-Block Chronological Replay** |
| **`U`** | **Update Now** — incrementally read newly appended blocks from disk |
| **`F5`** | **Recheck Now** — perform a fresh tail scan of the latest 100 blocks |
| **`Esc`** | Exit Replay mode or unpin a selected block tile on the Timechain Tape |

---

## 🚀 Quick Start

### Option A: Standalone Release Binaries (No Python Required)
Download the pre-built package for **Windows**, **Linux/Ubuntu**, or **macOS** from the repository's [**Releases**](../../releases) page, extract it, and launch `ThebCC-BCC-Mining-Telemetry-Widget`.

### Option B: Run from Source
Requires **Python 3.12+** and **Pillow** (`PIL`):

```bash
pip install Pillow
python widget_app.py
```

---

## 📸 Screenshots

<div align="center">

### 1. Startup Splash Screen
<img src="screenshots/splash-screen.PNG" alt="Startup Splash Screen" width="480" />

<br /><br />

### 2. Live 100-Block Proof-of-Stake Telemetry
<img src="screenshots/dashboard-live.PNG" alt="Live Telemetry Dashboard" width="680" />

<br /><br />

### 3. 100-Block Chronological Replay Mode
<img src="screenshots/dashboard-replay.PNG" alt="100-Block Chronological Replay" width="680" />

</div>
