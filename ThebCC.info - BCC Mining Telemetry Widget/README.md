```markdown
<div align="center">

<img src="BCC.png" alt="Bitconnectcoin Emblem" width="84" />

# ThebCC.info — BCC Mining Telemetry Widget (Portrait)

**Zero-RPC • Read-Only Binary Forensics • Live Proof-of-Stake & Timechain Telemetry**

![Release](https://img.shields.io/badge/RELEASE-V1.0-f38b1c?style=for-the-badge)
![Mode](https://img.shields.io/badge/MODE-ZERO--RPC%20READ--ONLY-22c55e?style=for-the-badge)
![Python](https://img.shields.io/badge/PYTHON-3.12%2B-3f3f3f?style=for-the-badge)
![Platform](https://img.shields.io/badge/PLATFORM-WINDOWS%20%7C%20LINUX%20%7C%20MACOS-2d2d2d?style=for-the-badge)

</div>

> [!IMPORTANT]
> **100% Zero-RPC & Zero-Footprint Architecture:** This widget never opens RPC ports, never binds network sockets, and never writes to your wallet directory. It parses your local `blk0001.dat` file directly in read-only binary mode (`"rb"`), keeping your private keys and running daemon completely isolated.

---

## Key Capabilities

* **Live 100-Block Rolling Forensics** — Monitors newest block arrival age, chain continuity and cadence (blocks per hour, average/median intervals, flurry detection), block gap range, transaction and UTXO density, windowed BCC output volume, network target difficulty (`nBits`), double-SHA256 leading-zero bit depth, Proof-of-Stake share, coinstake split percentage, and active staker script fingerprints.
* **8-Tier UTXO Distribution & Gini Coefficient** — Tracks real-time stake output distribution across 8 BCC tiers (`< 0.1` through `10,000+` BCC) with spring-physics animated bars and peak-hold paddles.
* **50-Block Interactive Timechain Tape** — Visualizes recent block cadence, user transfer spikes, sub-second flurries, and Golden Kernel Hash events; hover or click any tile to pin its breakdown.
* **100-Block Chronological Replay (`R` / `Space`)** — Replays the trailing 100 mined blocks chronologically across every gauge and bar before snapping back to live telemetry.
* **Automatic Wallet Process Awareness** — Automatically pauses live polling when `bitconnect-qt` / `bitconnectd` is closed and resumes the moment new blocks arrive.

---

## Screenshots

| Live Dashboard | 100-Block Replay |
| :---: | :---: |
| ![Live Dashboard](screenshots/dashboard-live.PNG) | ![100-Block Replay](screenshots/dashboard-replay.PNG) |

---

## Keyboard Shortcuts

| Key | Action |
| :--- | :--- |
| `R` or `Space` | Start / stop 100-block chronological replay |
| `U` | Update now (read newly appended blocks) |
| `F5` | Recheck now (re-read trailing 100 blocks fresh from disk) |
| `Esc` | Stop replay or unpin selected blockstream tile |

---

## Running & Building

```bash
pip install pillow pyinstaller
python widget_app.py
