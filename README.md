<div align="center">
  <img src="ThebCC.info%20-%20BCC%20Mining%20Telemetry%20Widget%20(Portrait)/BCC.png" alt="Bitconnectcoin Emblem" width="88" />
  <h1>ThebCC.info</h1>
  <p>
    <strong>Open-Source, Zero-RPC Desktop Tooling for the Bitconnectcoin (BCC) Community</strong>
  </p>
  <p>
    <img src="https://img.shields.io/badge/Maintainer-%40thebcc-f38b1c?style=for-the-badge" alt="Maintainer @thebcc" />
    <img src="https://img.shields.io/badge/Architecture-Zero--RPC%20Read--Only-22c55e?style=for-the-badge" alt="Zero-RPC Read-Only" />
    <img src="https://img.shields.io/badge/License-MIT-363636?style=for-the-badge" alt="MIT License" />
    <img src="https://img.shields.io/badge/OS-Windows%20%7C%20Linux%20%7C%20macOS-2d2d2d?style=for-the-badge" alt="OS" />
  </p>
  <p>
    <a href="https://thebcc.app"><strong>ThebCC.app</strong></a> •
    <a href="../../releases"><strong>Releases</strong></a> •
    <a href="https://github.com/bitconnectcoin/bitconnectcoin/tree/master/setup"><strong>Official BCC Wallet Setup</strong></a>
  </p>
</div>

---

## Core Philosophy

Every desktop tool under **ThebCC.info** is engineered around **verifiable, read-only local data**:

* **Zero RPC & Zero Network Exposure** — Reads your local `blk0001.dat` directly in read-only binary mode (`"rb"`). No RPC ports opened, no sockets bound, and no wallet files touched.
* **Live Chain Transparency** — Metrics are calculated directly from raw block headers, coinstake transactions, and UTXO payloads on disk—no simulated numbers or hidden assumptions.
* **Cross-Platform Desktop First** — Built in Python with standalone executables packaged for Windows, Linux/Ubuntu, and macOS.

---

## Projects in This Repository

| Project | Version | Overview |
| :--- | :---: | :--- |
| [**BCC Mining Telemetry Widget (Portrait)**](./ThebCC.info%20-%20BCC%20Mining%20Telemetry%20Widget%20(Portrait)/) | `v1.0` | Live Proof-of-Stake cadence, 8-tier UTXO distribution, Gini Coefficient, 50-block interactive timechain tape, and 100-block chronological replay. |
| **Zero-RPC Desktop Block Explorer** | `Planned` | Local read-only block, transaction, and staker explorer powered directly by `blk0001.dat`. |

---

## Downloads & Source

* **Pre-Built Binaries:** Grab the latest standalone builds for Windows, Linux, and macOS from [**Releases**](../../releases).
* **Running from Source:** Open any project folder above and follow its dedicated `README.md` (requires **Python 3.12+** and **Pillow**).

---

## License & Assets

* **Code:** Released under the [MIT License](LICENSE) by `@thebcc`.
* **Chain Emblems:** Bitconnectcoin (`BCC`) icons and emblems are pre-existing community assets included for visual identification.
