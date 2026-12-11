### Default Blockchain Data Paths
On startup, the widget automatically locates `blk0001.dat` in your standard Bitconnectcoin data directory (or you can click **Choose Data File** to point to any local `blk*.dat` file)[cite: 10, 13]:

| Operating System | Default `blk0001.dat` Location |
| :--- | :--- |
| **Windows** | `%APPDATA%\bitconnect\blk0001.dat` |
| **macOS** | `~/Library/Application Support/bitconnect/blk0001.dat` |
| **Linux / Ubuntu** | `~/bitconnect/blk0001.dat` |

---

## 🛠️ Building Standalone Binaries

```bash
pip install pillow pyinstaller
pyinstaller --noconfirm ThebCC-BCC-Mining-Telemetry-Widget.spec
```

---

## 📂 Project Files

* `widget_app.py` — Tkinter + Pillow desktop telemetry interface, splash renderer, blockstream tape, and replay engine.
* `chain_reader.py` — Zero-RPC binary `blk0001.dat` parser, magic-byte scanner (`0x325e6f86`), UTXO tier classifier, and Gini Coefficient calculator[cite: 10].
* `ThebCC-BCC-Mining-Telemetry-Widget.spec` — PyInstaller build specification bundling all visual assets[cite: 12].
* `BCC.png`, `BC1.png`, `BC2.png`, `thebcc.ico`, `bitconnectPlanet.webp`, `bitconnectSplash.gif` — Application icons, compatibility badges, and splash animations[cite: 11, 13, 14, 15, 16, 17].

---

## 📄 License & Attribution

* **Source Code:** Licensed under the [MIT License](../LICENSE) by `@thebcc` (`ThebCC.info`)[cite: 18].
* **Community & Network Assets:** Bitconnectcoin (`BCC`) emblems and network icons are pre-existing community assets included for chain identification[cite: 18]. Compatible with [Bitconnectcoin official wallet setup releases](https://github.com/bitconnectcoin/bitconnectcoin/tree/master/setup)[cite: 13].
