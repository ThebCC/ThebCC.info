import hashlib
import math
import os
import random
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

from PIL import Image, ImageDraw, ImageOps, ImageSequence, ImageTk

from chain_reader import (
    LiveLatestChainReader,
    classify_tier_index,
    default_blk_path,
    format_age_compact,
    format_duration_short,
    get_tier_labels,
)


def _resolve_asset(*candidates: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    for name in candidates:
        p = base / name
        if p.exists():
            return p
    return base / candidates[0]


BX_ICON_PATH = _resolve_asset("bX.png", "bx.png", "bx.ico")
BCC3D_SPLASH_PATH = _resolve_asset("bitconnectSplash.gif", "BCC3D.gif", "BCC3D.webp", "BCC.png")
BCC_LOGO_PATH = _resolve_asset("BCC.png", "BCC3D.gif", "BCC")
BCCX_LOGO_PATH = _resolve_asset("BCCX.webp", "BCCX.png", "BCX1.png")
BCX1_LOGO_PATH = _resolve_asset("BCX1.png", "bcx1.png", "BXC1.png", "bxc1.png", "BCCX.webp")
GLOBE_PATH = _resolve_asset("bitconnectPlanet.webp", "bitconnectplanet.webp", "bitconnectPlanet")
BC1_PATH = _resolve_asset("BC1.png", "bc1.png", "BC1.jpg")
BC2_PATH = _resolve_asset("BC2.webp", "BC2.png", "bc2.png")

APP_TITLE = "ThebCC.info - bitconnectLocal Wire-Stream Console"
GITHUB_HOME_URL = "https://github.com/ThebCC/ThebCC.info"
COMPAT_SETUP_URL = "https://github.com/bitconnectcoin"
COMPAT_HOVER_DESC = f"Compatible With BCC and BCCX Original Software Releases — {COMPAT_SETUP_URL}"

DECADE_SECONDS = 10.0 * 365.2425 * 86400.0
BCC_GENESIS_TS = 1482537600.0   # 2016-12-24 UTC
BCCX_GENESIS_TS = 1518307200.0  # 2018-02-11 UTC

POLL_INTERVAL_MS = 2000

# --- CRT Studio Monitor Palette: Brushed Silver Casing + Deep Black Inner Tube Wells ---
CASING_SILVER = "#b8bdc4"
CASING_HIGHLIGHT = "#eef1f5"
CASING_SHADOW = "#7d848e"

TUBE_BLACK = "#0d0f12"
TUBE_WELL = "#14171c"
TUBE_HEADER = "#181c22"
TUBE_BORDER = "#38414d"

FG_LIGHT = "#ffffff"
FG_SOFT = "#f1f5f9"
FG_MUTED = "#cbd5e1"
INK_DARK = "#0d0f12"

BCC_MAIN = "#f38b1c"
BCC_BRIGHT = "#ffa938"
BCC_FLASH = "#fff3d6"
BCC_ON_WHITE = "#d96b00"

# Exact emblem-matched mint-teal palette (sampled from BCCX.webp #1fc8a9 & BCX1.png #1ff7c6)
BCCX_MAIN = "#1fc8a9"
BCCX_BRIGHT = "#1ff7c6"
BCCX_FLASH = "#d8fff5"
BCCX_ON_WHITE = "#0d8f78"

GREEN_OK = "#22c55e"
AMBER_WARN = "#f59e0b"
RED_NEWS = "#ef4444"
SLATE_IDLE = "#94a3b8"


def _fmt_scale_val(v: float) -> str:
    if v >= 1_000_000:
        return f"{v / 1_000_000:.1f}M"
    if v >= 10_000:
        return f"{v / 1000:.0f}K"
    if v >= 1_000:
        return f"{v / 1000:.1f}K"
    if v >= 10:
        return f"{v:.0f}"
    if v >= 1:
        return f"{v:.1f}"
    return f"{v:.2f}"


def _draw_round_rect(
    canvas: tk.Canvas,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    r: float = 8.0,
    fill: str = "",
    outline: str = "",
    width: float = 1.0,
    dash: tuple[int, ...] | None = None,
    tags: str | tuple[str, ...] = "",
) -> int:
    """Draw a smooth rounded rectangle on a Tkinter Canvas."""
    w = max(2.0, x1 - x0)
    h = max(2.0, y1 - y0)
    rad = max(0.0, min(float(r), w / 2.0, h / 2.0))
    if rad <= 0.5:
        kw: dict = {"fill": fill, "outline": outline, "width": width}
        if dash:
            kw["dash"] = dash
        if tags:
            kw["tags"] = tags
        return canvas.create_rectangle(x0, y0, x1, y1, **kw)

    k = rad * 0.55228475
    pts = [
        x0 + rad, y0,
        x1 - rad, y0,
        x1 - rad + k, y0, x1, y0 + rad - k, x1, y0 + rad,
        x1, y1 - rad,
        x1, y1 - rad + k, x1 - rad + k, y1, x1 - rad, y1,
        x0 + rad, y1,
        x0 + rad - k, y1, x0, y1 - rad + k, x0, y1 - rad,
        x0, y0 + rad,
        x0, y0 + rad - k, x0 + rad - k, y0, x0 + rad, y0,
    ]
    kw = {"smooth": True, "splinesteps": 12, "fill": fill, "outline": outline, "width": width}
    if dash:
        kw["dash"] = dash
    if tags:
        kw["tags"] = tags
    return canvas.create_polygon(pts, **kw)


def _probe_wallet_online(blk_path: Path) -> bool:
    """
    Zero-RPC, zero-write OS handle check (100% immune to multi-week block gaps).
    Returns True if the local wallet daemon/Qt process currently holds an active
    lock on either .lock or blk0001.dat. Never writes or modifies any file.
    """
    blk_file = Path(blk_path)
    lock_file = blk_file.parent / ".lock"

    if lock_file.exists():
        try:
            if os.name == "nt":
                fd = os.open(str(lock_file), os.O_RDWR)
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                except OSError:
                    return True
                finally:
                    os.close(fd)
            else:
                fd = os.open(str(lock_file), os.O_RDONLY)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    return True
                finally:
                    os.close(fd)
        except PermissionError:
            return True
        except OSError:
            pass

    if os.name == "nt" and blk_file.exists():
        try:
            fd = os.open(str(blk_file), os.O_RDWR)
            os.close(fd)
        except PermissionError:
            return True
        except OSError:
            pass

    return False


class ChainColumnPanel:
    """Zero-Bloat CRT Tube Broadcast Column (0% Idle CPU, Zero Staker Fingerprinting)."""

    def __init__(self, app: "BitconnectLocalApp", parent: tk.Widget, chain_id: str) -> None:
        self.app = app
        self.chain_id = chain_id.lower()
        self.is_bccx = self.chain_id == "bccx"
        self.ticker = "BCCX" if self.is_bccx else "BCC"
        self.title_name = "bitconnectX" if self.is_bccx else "bitconnectCoin"
        self.accent_main = BCCX_MAIN if self.is_bccx else BCC_MAIN
        self.accent_bright = BCCX_BRIGHT if self.is_bccx else BCC_BRIGHT
        self.accent_flash = BCCX_FLASH if self.is_bccx else BCC_FLASH
        self.tier_labels = get_tier_labels(self.is_bccx)

        self.reader = LiveLatestChainReader(blk_path=default_blk_path(self.chain_id), profile_id=self.chain_id)

        self.has_error = False
        self.wallet_offline = False
        self.is_synced = False
        self.latest_snap: dict | None = None
        self.last_age_str = ""
        self._scan_count = 0
        self._last_sig_eval_ts = 0.0
        self._sub960_session_hits = 0

        self._tip_mood = f"{self.ticker} Network Activity: summary of staking rhythm across the last 100 blocks"
        self._tip_status = f"{self.ticker} Node Status: local wallet lock state and block arrival pace"
        self._tip_decade = f"{self.ticker} Decadeometer: live progress through the current 10-year cycle"
        self._tip_age = f"{self.ticker} Last Block Age: time elapsed since the newest block timestamp"
        self._tip_combo = f"{self.ticker} Block Rhythm: Proof-of-Stake block share and rapid burst rhythm"
        self._tip_utxos = f"{self.ticker} Window Outputs: total spendable outputs created across the last 100 blocks"

        n_tiers = len(self.tier_labels)
        self.tier_current_pct = [0.0] * n_tiers
        self.tier_target_pct = [0.0] * n_tiers
        self.tier_counts = [0] * n_tiers
        self.tier_flash_level = [0.0] * n_tiers
        self._dropping_orbs: list[dict] = []
        self._anim_running = False

        self._radar_nodes: list[dict] = []
        self._radar_log_min: float = -1.0
        self._radar_log_max: float = 4.3
        self._active_merkle_hex: str = "0" * 64
        self._active_sigil_tag: str = "TIP"
        self._sigil_x0: int = 380

        self._signal_items: list[tuple[str, str, str, bool]] = []
        self._signal_tips: list[str] = []
        self._signal_rects: list[tuple[int, int, int, int, int]] = []

        self.frame = tk.Frame(parent, bg=TUBE_BLACK, padx=5, pady=5)
        self._build_panel_ui()

    def _build_panel_ui(self) -> None:
        # Top Column Header Tube with Rounded Frame
        self.cv_col_hdr = tk.Canvas(self.frame, height=54, bg=TUBE_BLACK, highlightthickness=0)
        self.cv_col_hdr.pack(fill="x", pady=(0, 4))
        self.cv_col_hdr.bind("<Configure>", lambda _e: self._render_col_header())

        logo_img = self.app._load_logo_image(BCCX_LOGO_PATH if self.is_bccx else BCC_LOGO_PATH, size=18, circular=True)
        if logo_img is not None:
            self.lbl_col_icon = tk.Label(self.cv_col_hdr, image=logo_img, bg=TUBE_HEADER, bd=0, highlightthickness=0)
            self.lbl_col_icon.image = logo_img
            self.app._bind_dynamic_hover(
                self.lbl_col_icon, lambda: f"{self.title_name} ({self.ticker}) • Read-only flat-file tail: {self.reader.path}"
            )
        else:
            self.lbl_col_icon = None

        self.lbl_chain_title = tk.Label(
            self.cv_col_hdr,
            text=f"{self.ticker} • {self.title_name}",
            bg=TUBE_HEADER,
            fg=self.accent_bright,
            font=self.app.f_col_title,
            bd=0,
            highlightthickness=0,
        )
        self.app._bind_dynamic_hover(
            self.lbl_chain_title, lambda: f"{self.title_name} ({self.ticker}) • Read-only binary telemetry from {self.reader.path}"
        )

        self.lbl_mood_pill = tk.Label(
            self.cv_col_hdr,
            text="STANDBY",
            bg=TUBE_WELL,
            fg=self.accent_bright,
            font=self.app.f_tiny,
            padx=7,
            pady=1,
        )
        self.app._bind_dynamic_hover(self.lbl_mood_pill, lambda: self._tip_mood)

        self.lbl_sub960_badge = tk.Label(
            self.cv_col_hdr,
            text="",
            bg=RED_NEWS,
            fg=FG_LIGHT,
            font=self.app.f_tiny,
            padx=5,
            pady=1,
        )

        self.lbl_status = tk.Label(
            self.cv_col_hdr,
            text="● LIVE • STAKING",
            bg=TUBE_HEADER,
            fg=GREEN_OK,
            font=self.app.f_tiny,
            bd=0,
            highlightthickness=0,
        )
        self.app._bind_dynamic_hover(self.lbl_status, lambda: self._tip_status)

        self.lbl_decade_title = tk.Label(
            self.cv_col_hdr,
            text=f"{self.ticker} DECADEOMETER • DECADE 0",
            bg=TUBE_HEADER,
            fg=FG_MUTED,
            font=self.app.f_tiny,
            bd=0,
            highlightthickness=0,
        )
        self.lbl_decade_pct = tk.Label(
            self.cv_col_hdr,
            text="0.000%",
            bg=TUBE_HEADER,
            fg=self.accent_flash,
            font=self.app.f_tiny,
            bd=0,
            highlightthickness=0,
        )
        self.cv_decade = tk.Canvas(
            self.cv_col_hdr, height=9, bg=TUBE_HEADER, highlightthickness=0
        )
        self.cv_decade.bind("<Configure>", lambda _e: self.update_decadeometer(time.time()))
        for w_dec in (self.cv_col_hdr, self.lbl_decade_title, self.lbl_decade_pct, self.cv_decade):
            self.app._bind_dynamic_hover(w_dec, lambda: self._tip_decade)

        # --- Rounded CRT Tube Well 1: Silos + Auto-Zoom Plot + Merkle Sigil ---
        self.cv_graph_well = tk.Canvas(self.frame, height=256, bg=TUBE_BLACK, highlightthickness=0)
        self.cv_graph_well.pack(fill="x", pady=(0, 4))
        self.cv_graph_well.bind("<Configure>", lambda _e: self._layout_graph_well())

        self.lbl_stage = tk.Label(
            self.cv_graph_well,
            text=f"{self.ticker} TIERS",
            bg=TUBE_BLACK,
            fg=self.accent_bright,
            font=self.app.f_sec,
            anchor="w",
            bd=0,
            highlightthickness=0,
        )
        self.app._bind_action_hover(
            self.lbl_stage,
            (
                "BCCX Tiers: true pre-split, pre-reward staked inputs (<960 to 1M+) across trailing 100 blocks"
                if self.is_bccx
                else "BCC Tiers: spendable outputs across 8 value tiers and trailing 100-block scatter plot"
            ),
        )

        self.lbl_utxo_badge = tk.Label(
            self.cv_graph_well, text="0 UTXOs", bg=TUBE_WELL, fg=self.accent_bright, font=self.app.f_tiny, padx=6, pady=1
        )
        self.app._bind_dynamic_hover(self.lbl_utxo_badge, lambda: self._tip_utxos)

        self.lbl_combo_badge = tk.Label(
            self.cv_graph_well, text="100% POS", bg=TUBE_WELL, fg=self.accent_flash, font=self.app.f_tiny, padx=6, pady=1
        )
        self.app._bind_dynamic_hover(self.lbl_combo_badge, lambda: self._tip_combo)

        self.lbl_age_pill = tk.Label(
            self.cv_graph_well, text="LAST: —", bg=TUBE_WELL, fg=FG_SOFT, font=self.app.f_tiny, padx=6, pady=1
        )
        self.app._bind_dynamic_hover(self.lbl_age_pill, lambda: self._tip_age)

        self.cv_silos = tk.Canvas(
            self.cv_graph_well, height=110, bg=TUBE_BLACK, highlightthickness=0
        )
        self.cv_silos.bind("<Configure>", lambda _e: self._render_silos_canvas())
        self.app._bind_action_hover(
            self.cv_silos,
            (
                "BCCX Staked Input Silos: true pre-split, pre-reward staked UTXO sizes (<960 baseline up to 1M+)"
                if self.is_bccx
                else "BCC UTXO Size Silos: distribution of spendable outputs across 8 coin-size ranges"
            ),
        )

        self.cv_radar = tk.Canvas(
            self.cv_graph_well, height=114, bg=TUBE_BLACK, highlightthickness=0
        )
        self.cv_radar.bind("<Configure>", lambda _e: self._render_radar_static())
        self.cv_radar.bind("<Motion>", self._on_radar_hover)
        self.cv_radar.bind("<Leave>", lambda _e: self.app._set_hover_hint(None))

        # --- Rounded CRT Tube Well 2: 20-Signal Matrix ---
        self.cv_sig_well = tk.Canvas(self.frame, bg=TUBE_BLACK, highlightthickness=0)
        self.cv_sig_well.pack(fill="both", expand=True)
        self.cv_sig_well.bind("<Configure>", lambda _e: self._layout_signal_well())

        self.lbl_sig_title = tk.Label(
            self.cv_sig_well,
            text=f"{self.ticker} LIVE SIGNALS • 100-BLOCK WINDOW",
            bg=TUBE_BLACK,
            fg=self.accent_bright,
            font=self.app.f_sec,
            anchor="center",
            bd=0,
            highlightthickness=0,
        )
        self.app._bind_action_hover(
            self.lbl_sig_title,
            f"{self.ticker} Live Signals: 20 chain-wide indicators calculated directly from the last 100 blocks on disk",
        )

        self.cv_signals = tk.Canvas(
            self.cv_sig_well, bg=TUBE_BLACK, highlightthickness=0
        )
        self.cv_signals.bind("<Configure>", lambda _e: self._render_signals_canvas())
        self.cv_signals.bind("<Motion>", self._on_signal_hover)
        self.cv_signals.bind("<Leave>", lambda _e: self.app._set_hover_hint(None))

    def _render_col_header(self) -> None:
        cv = self.cv_col_hdr
        cv.delete("bg_tube")
        w = max(240, cv.winfo_width())
        h = max(48, cv.winfo_height())
        _draw_round_rect(cv, 1, 1, w - 2, h - 2, r=10, fill=TUBE_HEADER, outline=TUBE_BORDER, width=1.2, tags="bg_tube")

        x_left = 10
        if self.lbl_col_icon is not None:
            cv.create_window(x_left, 14, window=self.lbl_col_icon, anchor="w", tags="bg_tube")
            x_left += 23
        cv.create_window(x_left, 14, window=self.lbl_chain_title, anchor="w", tags="bg_tube")

        cv.create_window(w // 2, 14, window=self.lbl_mood_pill, anchor="center", tags="bg_tube")
        if self.lbl_sub960_badge.cget("text"):
            self.lbl_mood_pill.update_idletasks()
            x_sub = (w // 2) + (self.lbl_mood_pill.winfo_reqwidth() // 2) + 6
            cv.create_window(x_sub, 14, window=self.lbl_sub960_badge, anchor="w", tags="bg_tube")

        cv.create_window(w - 11, 14, window=self.lbl_status, anchor="e", tags="bg_tube")

        cv.create_window(10, h - 13, window=self.lbl_decade_title, anchor="w", tags="bg_tube")
        cv.create_window(w - 11, h - 13, window=self.lbl_decade_pct, anchor="e", tags="bg_tube")

        self.lbl_decade_title.update_idletasks()
        self.lbl_decade_pct.update_idletasks()
        dec_x0 = 10 + self.lbl_decade_title.winfo_reqwidth() + 8
        dec_x1 = w - 11 - self.lbl_decade_pct.winfo_reqwidth() - 8
        dec_w = max(60, dec_x1 - dec_x0)
        self.cv_decade.configure(width=dec_w, height=9)
        cv.create_window(dec_x0, h - 13, window=self.cv_decade, anchor="w", width=dec_w, height=9, tags="bg_tube")
        self.update_decadeometer(time.time())

    def _layout_graph_well(self) -> None:
        cv = self.cv_graph_well
        cv.delete("bg_tube")
        w = max(240, cv.winfo_width())
        h = max(180, cv.winfo_height())
        _draw_round_rect(cv, 1, 1, w - 2, h - 2, r=10, fill=TUBE_BLACK, outline=TUBE_BORDER, width=1.2, tags="bg_tube")

        cv.create_window(10, 14, window=self.lbl_stage, anchor="w", tags="bg_tube")
        cv.create_window(w - 11, 14, window=self.lbl_utxo_badge, anchor="e", tags="bg_tube")
        self.lbl_utxo_badge.update_idletasks()
        x_combo = w - 11 - self.lbl_utxo_badge.winfo_reqwidth() - 6
        cv.create_window(x_combo, 14, window=self.lbl_combo_badge, anchor="e", tags="bg_tube")
        self.lbl_combo_badge.update_idletasks()
        x_age = x_combo - self.lbl_combo_badge.winfo_reqwidth() - 6
        cv.create_window(x_age, 14, window=self.lbl_age_pill, anchor="e", tags="bg_tube")

        inner_w = max(200, w - 18)
        rem_h = max(140, h - 34)
        silos_h = max(66, int(rem_h * 0.48))
        radar_h = max(68, rem_h - silos_h - 4)

        self.cv_silos.configure(width=inner_w, height=silos_h)
        cv.create_window(8, 26, window=self.cv_silos, anchor="nw", width=inner_w, height=silos_h, tags="bg_tube")

        self.cv_radar.configure(width=inner_w, height=radar_h)
        cv.create_window(8, 30 + silos_h, window=self.cv_radar, anchor="nw", width=inner_w, height=radar_h, tags="bg_tube")

    def _layout_signal_well(self) -> None:
        cv = self.cv_sig_well
        cv.delete("bg_tube")
        w = max(240, cv.winfo_width())
        h = max(120, cv.winfo_height())
        _draw_round_rect(cv, 1, 1, w - 2, h - 2, r=10, fill=TUBE_BLACK, outline=TUBE_BORDER, width=1.2, tags="bg_tube")

        cv.create_window(w // 2, 13, window=self.lbl_sig_title, anchor="center", tags="bg_tube")
        inner_w = max(200, w - 18)
        grid_h = max(90, h - 32)
        self.cv_signals.configure(width=inner_w, height=grid_h)
        cv.create_window(8, 24, window=self.cv_signals, anchor="nw", width=inner_w, height=grid_h, tags="bg_tube")

    def update_decadeometer(self, now_ts: float) -> None:
        gen_ts = BCCX_GENESIS_TS if self.is_bccx else BCC_GENESIS_TS
        elapsed = max(0.0, now_ts - gen_ts)
        decade_num = int(elapsed // DECADE_SECONDS)
        decade_pct = ((elapsed % DECADE_SECONDS) / DECADE_SECONDS) * 100.0
        rem_days = max(0.0, (((decade_num + 1) * DECADE_SECONDS) - elapsed) / 86400.0)

        self.lbl_decade_title.config(text=f"{self.ticker} DECADEOMETER • DECADE {decade_num}")
        self.lbl_decade_pct.config(text=f"{decade_pct:.3f}%")
        self._tip_decade = (
            f"{self.ticker} Decadeometer: {decade_num} completed decade(s) • {decade_pct:.3f}% toward Decade {decade_num + 1} ({rem_days:,.1f} days remaining)"
        )

        cv = self.cv_decade
        cv.delete("all")
        w = max(60, cv.winfo_width())
        h = max(6, cv.winfo_height())
        _draw_round_rect(cv, 1, 1, w - 2, h - 1, r=3.5, fill=TUBE_BLACK, outline=TUBE_BORDER, width=1)
        fill_w = int((decade_pct / 100.0) * max(1, w - 5))
        if fill_w > 3:
            _draw_round_rect(cv, 2, 2, 2 + fill_w, h - 2, r=2.5, fill=self.accent_main, outline="")
            cv.create_line(2 + fill_w, 2, 2 + fill_w, h - 2, fill=self.accent_flash, width=1)
        for yr in range(1, 10):
            tx = int((yr / 10.0) * (w - 2))
            cv.create_line(tx, 2, tx, h - 2, fill=TUBE_HEADER, width=1)

    def _on_signal_hover(self, event: tk.Event) -> None:
        for idx, x0, y0, x1, y1 in self._signal_rects:
            if x0 <= event.x <= x1 and y0 <= event.y <= y1 and idx < len(self._signal_tips):
                self.app._set_hover_hint(self._signal_tips[idx])
                return

    def _render_signals_canvas(self) -> None:
        cv = self.cv_signals
        cv.delete("all")
        self._signal_rects.clear()
        if not self._signal_items:
            return
        w = max(200, cv.winfo_width())
        h = max(100, cv.winfo_height())
        cols, rows = 4, 5
        gap_x, gap_y = 5, 5
        usable_w = w - 2
        usable_h = h - 2
        cell_w = (usable_w - gap_x * (cols - 1)) / cols
        cell_h = (usable_h - gap_y * (rows - 1)) / rows

        for idx, (title, val_txt, col, active) in enumerate(self._signal_items):
            r_i, c_i = divmod(idx, cols)
            x0 = int(1 + c_i * (cell_w + gap_x))
            y0 = int(1 + r_i * (cell_h + gap_y))
            x1 = min(w - 2, int(x0 + cell_w))
            y1 = min(h - 2, int(y0 + cell_h))
            cx = (x0 + x1) // 2
            self._signal_rects.append((idx, x0, y0, x1, y1))

            border_c = col if active else TUBE_BORDER
            val_c = col if active else FG_MUTED

            _draw_round_rect(cv, x0, y0, x1, y1, r=7, fill=TUBE_WELL, outline=border_c, width=1)
            cv.create_text(cx, y0 + 11, text=f"● {title}", fill=FG_MUTED, font=self.app.f_tiny, anchor="center")
            cv.create_text(cx, y1 - 12, text=val_txt, fill=val_c, font=self.app.f_micro, anchor="center")

    def update_visual_signals(self, snap: dict, now_ts: float | None = None) -> None:
        now_t = now_ts if now_ts is not None else time.time()
        self._last_sig_eval_ts = now_t
        win_cnt = max(1, int(snap.get("window_blocks_count", 1) or 1))
        split_pct = float(str(snap.get("coinstake_split_pct", "0%")).replace("%", "") or 0.0)
        consolidations = int(snap.get("total_consolidations", 0) or 0)
        user_txs = int(snap.get("user_txs_total", 0) or 0)
        flurry_cnt = int(snap.get("sub_second_count", 0) or 0)
        max_flurry = int(snap.get("max_flurry_blocks", 1) or 1)
        floor_blks = int(snap.get("min_floor_blocks", 0) or 0)
        uniq_stk = int(snap.get("unique_stakers", 0) or 0)
        cont_pct = float(snap.get("chain_continuity_pct", 100.0) or 100.0)
        stale_cnt = int(snap.get("stale_sibling_blocks", 0) or 0)
        hot_restakes = int(snap.get("hot_restakes_count", 0) or 0)
        med_coin_age = snap.get("median_coin_age_days")
        bph_val = float(snap.get("blocks_per_hour", 0.0) or 0.0)
        last_ts = float(snap.get("last_block_ts") or now_t)
        age_s = max(0.0, now_t - last_ts)
        gini_val = float(str(snap.get("gini_str", "0.00")) or 0.0)
        drift_str = str(snap.get("diff_delta_str") or "Steady")
        scripts = snap.get("script_counts") or {}
        max_z_bits = int(snap.get("max_zero_bits", 0) or 0)
        nonzero_nonces = int(snap.get("nonzero_nonces", 0) or 0)
        max_skew = int(snap.get("max_clock_skew_sec", 0) or 0)
        med_utxo_str = str(snap.get("median_utxo_fmt") or f"0 {self.ticker}").split()[0]
        stake_share_str = str(snap.get("stake_share_pct") or "100")

        tip_hash = str(snap.get("tip_hash_short") or "—")
        tip_h = int(snap.get("tip_height", 0) or 0)
        self._tip_age = f"{self.ticker} Tip #{tip_h:,} ({tip_hash}...) • {snap.get('last_block_local', 'unknown')} ({snap.get('last_block_age', 'live')})"
        self._tip_utxos = (
            f"{self.ticker} Staked Inputs: median true staked input {snap.get('median_utxo_fmt')} across {win_cnt} blocks"
            if self.is_bccx
            else f"{self.ticker} Window Outputs: {snap.get('total_utxos', 0):,} spendable outputs across {win_cnt} blocks (median {snap.get('median_utxo_fmt')})"
        )
        self._tip_combo = f"{self.ticker} Block Rhythm: {stake_share_str}% Proof-of-Stake • max rapid burst {max_flurry}× • ~{bph_val:.1f} blocks/hr"
        self._tip_status = (
            f"{self.ticker} Wallet Status: {'Offline (lock released)' if self.wallet_offline else 'Online (lock active)'} • "
            f"~{bph_val:.1f} blocks/hr • {snap.get('recent_1h_blocks', 0)} block(s) in last hour"
        )

        if stale_cnt >= 3 and bph_val >= 5.0:
            self.lbl_mood_pill.config(text="COMPETING", fg=AMBER_WARN)
            self._tip_mood = f"{self.ticker} Activity — COMPETING: {stale_cnt} competing fork blocks across active nodes"
        elif split_pct >= 80.0 and gini_val >= 0.35:
            self.lbl_mood_pill.config(text="SPLITTING", fg=self.accent_bright)
            self._tip_mood = f"{self.ticker} Activity — SPLITTING: {split_pct:.0f}% of stake rewards split into two outputs"
        elif max_flurry >= 3:
            self.lbl_mood_pill.config(text="FAST BURST", fg=self.accent_flash)
            self._tip_mood = f"{self.ticker} Activity — FAST BURST: {max_flurry} consecutive blocks arrived within 1 second of each other"
        elif age_s >= 7200.0:
            self.lbl_mood_pill.config(text="QUIET GAP", fg=SLATE_IDLE)
            self._tip_mood = f"{self.ticker} Activity — QUIET GAP: {format_duration_short(age_s)} elapsed since the latest block"
        else:
            self.lbl_mood_pill.config(text="ACTIVE", fg=GREEN_OK)
            self._tip_mood = f"{self.ticker} Activity — ACTIVE: steady Proof-of-Stake block production (~{bph_val:.1f} blocks/hr)"

        items: list[tuple[str, str, str, bool]] = []
        tips: list[str] = []

        def add_sig(title: str, val_s: str, col: str, tip: str, active: bool = True) -> None:
            items.append((title, val_s, col, active))
            tips.append(f"{self.ticker} {tip}")

        add_sig("BLOCK PACE", f"~{bph_val:.1f} / HR", self.accent_bright, f"Block Pace: averaging ~{bph_val:.1f} blocks per hour across the last {win_cnt} blocks")

        if stale_cnt >= 3 or (stale_cnt > 0 and flurry_cnt >= 2):
            add_sig("FORKS", f"SPLIT {min(45, round((stale_cnt / win_cnt) * 100))}%", AMBER_WARN, f"Fork Activity: {stale_cnt} competing sibling blocks & {flurry_cnt} rapid 1-second arrivals")
        else:
            add_sig("FORKS", "CLEAN 0%", GREEN_OK, "Fork Activity: clean single-chain progression with zero competing sibling headers")

        floor_pct = (floor_blks / win_cnt) * 100.0
        if floor_pct < 90.0:
            add_sig("DIFFICULTY", f"UP {100 - floor_pct:.0f}%", self.accent_bright, f"Difficulty Level: {win_cnt - floor_blks} of {win_cnt} blocks are above minimum difficulty (~{bph_val:.1f}/hr)")
        elif bph_val >= 8.0:
            add_sig("DIFFICULTY", "BUILDING", self.accent_flash, f"Difficulty Level: currently at minimum floor, but ~{bph_val:.1f}/hr pace is pushing upward")
        else:
            add_sig("DIFFICULTY", "AT FLOOR", GREEN_OK, "Difficulty Level: resting at minimum PoS difficulty floor")

        dbl_days = snap.get("ticket_double_days")
        if dbl_days is not None and dbl_days <= 30.0 and split_pct >= 50.0:
            add_sig("UTXO GROWTH", f"2× IN {dbl_days:.1f}D", self.accent_bright, f"UTXO Count Growth: {split_pct:.0f}% stake splitting doubles active UTXO count in ~{dbl_days:.1f} days")
        else:
            add_sig("UTXO GROWTH", f"{100 - split_pct:.0f}% MERGED", GREEN_OK, f"UTXO Count Growth: {100 - split_pct:.0f}% of stakes compound into a single UTXO without splitting", False)

        if stale_cnt == 0 and split_pct >= 80.0:
            add_sig("NODE STYLE", "STEADY POS", self.accent_bright, f"Node Pattern: 0 forks + {split_pct:.0f}% automated splits indicates steady 24/7 staking")
        elif stale_cnt >= 3 and uniq_stk >= 4:
            add_sig("NODE STYLE", f"RACING ({uniq_stk})", AMBER_WARN, f"Node Pattern: {uniq_stk} active nodes + {stale_cnt} competing forks staking simultaneously")
        else:
            add_sig("NODE STYLE", f"ACTIVE ({uniq_stk})", GREEN_OK, f"Node Pattern: {uniq_stk} active staking signature(s) sharing blocks cleanly", False)

        if drift_str.startswith("-"):
            add_sig("PRESSURE", f"EASING {drift_str}", GREEN_OK, f"Difficulty Drift: difficulty eased {drift_str} across the last 100 blocks")
        elif drift_str.startswith("+"):
            add_sig("PRESSURE", f"RISING {drift_str}", self.accent_bright, f"Difficulty Drift: difficulty rose {drift_str} due to heavier online stake weight")
        else:
            add_sig("PRESSURE", "STEADY", SLATE_IDLE, "Difficulty Drift: difficulty held steady across the last 100 blocks", False)

        if gini_val >= 0.35:
            add_sig("SPREAD", f"VARIED {gini_val:.2f}", self.accent_bright, f"Size Spread: {gini_val:.2f} Gini score — mix of large and medium UTXOs")
        else:
            add_sig("SPREAD", f"EVEN {gini_val:.2f}", self.accent_main, f"Size Spread: balanced {gini_val:.2f} Gini score across observed UTXOs")

        other_panel = self.app.bccx_panel if not self.is_bccx else self.app.bcc_panel
        other_quiet = str((other_panel.latest_snap or {}).get("quiet_window_str") or "24/7 ACTIVE")
        my_quiet = str(snap.get("quiet_window_str") or "24/7 ACTIVE")
        if my_quiet != "24/7 ACTIVE" and my_quiet == other_quiet:
            add_sig("SCHEDULES", "SHARED GAP", AMBER_WARN, f"Schedule Overlap: both BCC & BCCX share the same {my_quiet} quiet period")
        else:
            add_sig("SCHEDULES", "INDEPENDENT", GREEN_OK, f"Schedule Overlap: {self.ticker} ({my_quiet}) and {other_panel.ticker} ({other_quiet}) run independently", False)

        if my_quiet != "24/7 ACTIVE":
            add_sig("QUIET HOURS", f"GAP {my_quiet.replace(':00', '').replace(' UTC', 'U')}", self.accent_flash, f"Quiet Window: lowest block frequency occurs during {my_quiet}")
        else:
            add_sig("QUIET HOURS", "24/7 ACTIVE", SLATE_IDLE, "Quiet Window: continuous 24-hour staking with no daily downtime window", False)

        if consolidations >= 3:
            add_sig("WALLET MODE", f"MERGE ({consolidations})", AMBER_WARN, f"Wallet Behavior: {consolidations} multi-input transactions combining smaller UTXOs")
        elif split_pct >= 60.0:
            add_sig("WALLET MODE", f"SPLIT {split_pct:.0f}%", self.accent_bright, f"Wallet Behavior: {split_pct:.0f}% of coinstake blocks split rewards into two UTXOs")
        else:
            add_sig("WALLET MODE", f"COMPOUND {100 - split_pct:.0f}%", GREEN_OK, f"Wallet Behavior: {100 - split_pct:.0f}% of stake rewards compound directly into one UTXO")

        add_sig("STAKE SHARE", f"{stake_share_str}% POS", GREEN_OK, f"Consensus Mix: {stake_share_str}% Proof-of-Stake blocks across the trailing {win_cnt} blocks")

        med_label = "MED STAKE" if self.is_bccx else "MEDIAN UTXO"
        add_sig(med_label, f"{med_utxo_str} {self.ticker}", self.accent_main, f"Median Size: {snap.get('median_utxo_fmt')} (largest in window: {snap.get('largest_recent_utxo')})")

        if user_txs > 0:
            add_sig("TRANSFERS", f"{user_txs} USER TX", self.accent_flash, f"Transaction Mix: {user_txs} standard user transfer(s) alongside Proof-of-Stake blocks")
        else:
            add_sig("TRANSFERS", "100% STAKING", GREEN_OK, "Transaction Mix: 100% Proof-of-Stake blocks (no separate user transfers in last 100 blocks)", False)

        p2pk, p2pkh = int(scripts.get("P2PK", 0) or 0), int(scripts.get("P2PKH", 0) or 0)
        tot_s = max(1, p2pk + p2pkh + int(scripts.get("P2SH", 0) or 0))
        if p2pk >= p2pkh:
            add_sig("SCRIPTS", f"P2PK {p2pk / tot_s * 100:.0f}%", self.accent_bright, f"Output Scripts: {p2pk} Pay-to-PubKey outputs vs {p2pkh} Pay-to-PubKey-Hash outputs")
        else:
            add_sig("SCRIPTS", f"P2PKH {p2pkh / tot_s * 100:.0f}%", GREEN_OK, f"Output Scripts: {p2pkh} Pay-to-PubKey-Hash outputs vs {p2pk} Pay-to-PubKey outputs")

        if nonzero_nonces > 0:
            add_sig("HEADER HASH", f"POW ({nonzero_nonces})", AMBER_WARN, f"Block Headers: {nonzero_nonces} block(s) have non-zero Proof-of-Work nonces")
        else:
            add_sig("HEADER HASH", f"{max_z_bits} ZERO BITS", self.accent_main, f"Block Headers: up to {max_z_bits} leading zero bits on zero-nonce Proof-of-Stake headers")

        if max_skew >= 15:
            add_sig("CLOCK SYNC", f"OFFSET {max_skew}S", AMBER_WARN, f"Timestamp Check: up to {max_skew}s difference between transaction time and block header time")
        else:
            add_sig("CLOCK SYNC", f"OK ≤{max_skew}S", GREEN_OK, f"Timestamp Check: tight clock alignment across all transactions (max {max_skew}s offset)", False)

        if stale_cnt > 0:
            add_sig("CHAIN LINKS", f"{stale_cnt} FORKS", AMBER_WARN, f"Parent Links: {stale_cnt} competing sibling block header(s) seen in window")
        else:
            add_sig("CHAIN LINKS", f"{cont_pct:.0f}% LINKED", GREEN_OK, f"Parent Links: {cont_pct:.0f}% of blocks link directly to the prior block hash")

        if hot_restakes >= 3 and med_coin_age is not None:
            add_sig("COIN AGE", f"FAST {med_coin_age:.1f}D", self.accent_bright, f"Coin Turnover: {hot_restakes} outputs created in this window already re-staked (median {med_coin_age:.2f} days)")
        else:
            add_sig("COIN AGE", "MATURE", GREEN_OK, f"Coin Turnover: blocks are staked by mature outputs created before this {win_cnt}-block window", False)

        p25_s, p75_s = float(snap.get("p25_gap_sec", 0.0) or 0.0), float(snap.get("p75_gap_sec", 0.0) or 0.0)
        if p75_s > 0:
            if age_s < p25_s:
                add_sig("NEXT BLOCK", f"~{format_duration_short(max(1.0, p25_s - age_s))}", GREEN_OK, f"Expected Window: typical arrival window opens in ~{format_duration_short(max(1.0, p25_s - age_s))}")
            elif age_s <= p75_s:
                add_sig("NEXT BLOCK", "DUE NOW", self.accent_flash, f"Expected Window: current wait ({format_duration_short(age_s)}) is inside the typical P25–P75 block interval")
            else:
                add_sig("NEXT BLOCK", f"+{format_duration_short(age_s - p75_s)}", AMBER_WARN, f"Expected Window: +{format_duration_short(age_s - p75_s)} past typical 75th-percentile interval")
        else:
            add_sig("NEXT BLOCK", "WAIT", SLATE_IDLE, "Expected Window: calculating block interval range", False)

        if drift_str.startswith("+") or bph_val >= 8.0:
            add_sig("PACE TREND", "SPEEDING UP", self.accent_bright, f"Cadence Trend: ~{bph_val:.1f} blocks/hr & {drift_str} difficulty drift")
        elif age_s >= 7200.0 or drift_str.startswith("-"):
            add_sig("PACE TREND", "SLOWING", AMBER_WARN, f"Cadence Trend: slower block spacing ({drift_str} difficulty drift)")
        else:
            add_sig("PACE TREND", "STEADY", GREEN_OK, f"Cadence Trend: steady staking pace ({drift_str} difficulty drift)", False)

        self._signal_items = items
        self._signal_tips = tips
        self._render_signals_canvas()

    def spawn_utxo_orbs(self, blocks: list[dict], max_orbs: int = 20) -> None:
        collected: list[tuple[float, int]] = []
        for b in blocks:
            if self.is_bccx:
                staked_in = b.get("staked_input_coin")
                if staked_in is not None and float(staked_in) > 0.0:
                    fv = float(staked_in)
                    collected.append((fv, classify_tier_index(fv, is_bccx=True)))
            else:
                for v in (b.get("out_values_bcc") or []):
                    fv = float(v)
                    if fv > 0.0:
                        collected.append((fv, classify_tier_index(fv, is_bccx=False)))
        if not collected:
            return
        if len(collected) > max_orbs:
            step = len(collected) / max_orbs
            collected = [collected[int(i * step)] for i in range(max_orbs)]

        for idx, (val, t_idx) in enumerate(collected):
            self._dropping_orbs.append({
                "tier": t_idx,
                "y_norm": -0.08 - (idx * 0.045),
                "vy": 0.055 + random.uniform(0.0, 0.015),
                "heavy": val >= 10_000.0 if self.is_bccx else val >= 1_000.0,
            })
        self._ensure_anim_running()

    def _ensure_anim_running(self) -> None:
        if not self._anim_running:
            self._anim_running = True
            self.app.after(45, self._run_silo_anim_step)

    def _run_silo_anim_step(self) -> None:
        still_moving = False
        for i in range(len(self.tier_current_pct)):
            cur, tgt = self.tier_current_pct[i], self.tier_target_pct[i]
            if abs(tgt - cur) > 0.15:
                self.tier_current_pct[i] = cur + (tgt - cur) * 0.25
                still_moving = True
            else:
                self.tier_current_pct[i] = tgt

            if self.tier_flash_level[i] > 0.04:
                self.tier_flash_level[i] = max(0.0, self.tier_flash_level[i] - 0.08)
                still_moving = True
            else:
                self.tier_flash_level[i] = 0.0

        if self._dropping_orbs:
            still_moving = True
            rem: list[dict] = []
            for orb in self._dropping_orbs:
                orb["vy"] += 0.007
                orb["y_norm"] += orb["vy"]
                t_idx = orb["tier"]
                surface_y = 1.0 - (self.tier_current_pct[t_idx] / 100.0) * 0.78
                if orb["y_norm"] >= surface_y:
                    self.tier_flash_level[t_idx] = 1.0
                else:
                    rem.append(orb)
            self._dropping_orbs = rem

        self._render_silos_canvas()
        if still_moving:
            self.app.after(45, self._run_silo_anim_step)
        else:
            self._anim_running = False

    def _render_silos_canvas(self) -> None:
        cv = self.cv_silos
        cv.delete("all")
        w = max(200, cv.winfo_width())
        h = max(66, cv.winfo_height())

        _draw_round_rect(cv, 1, 1, w - 2, h - 2, r=8, fill=TUBE_WELL, outline=TUBE_BORDER, width=1)

        pad_x, top_y, bot_y = 10, 7, h - 15
        silo_h = max(30, bot_y - top_y)
        n = len(self.tier_labels)
        gap = 7
        usable_w = w - 2
        silo_w = max(22, (usable_w - pad_x * 2 - gap * (n - 1)) // n)

        for idx, label in enumerate(self.tier_labels):
            x0 = 1 + pad_x + idx * (silo_w + gap)
            x1 = min(w - 11, x0 + silo_w)
            cx = (x0 + x1) // 2
            cur_pct, tgt_pct, cnt, flash = self.tier_current_pct[idx], self.tier_target_pct[idx], self.tier_counts[idx], self.tier_flash_level[idx]

            is_sub960_hit = self.is_bccx and idx == 0 and cnt > 0
            outline_col = RED_NEWS if is_sub960_hit else TUBE_BORDER
            _draw_round_rect(cv, x0, top_y, x1, bot_y, r=5, fill=TUBE_BLACK, outline=outline_col, width=1)
            fill_px = int((cur_pct / 100.0) * silo_h)
            if fill_px > 3:
                fy0 = bot_y - fill_px
                if is_sub960_hit:
                    body_col = RED_NEWS
                else:
                    body_col = self.accent_flash if flash > 0.65 else (self.accent_bright if flash > 0.2 else self.accent_main)
                _draw_round_rect(cv, x0 + 1, fy0, x1 - 1, bot_y - 1, r=4, fill=body_col, outline="")
                cv.create_line(x0 + 3, fy0, x1 - 3, fy0, fill=self.accent_flash, width=1)

            lbl_col = RED_NEWS if is_sub960_hit else (self.accent_flash if flash > 0.3 else FG_LIGHT)
            bot_col = RED_NEWS if is_sub960_hit else FG_MUTED
            cv.create_text(cx, top_y + 8, text=f"{tgt_pct:.0f}% ({cnt})", fill=lbl_col, font=self.app.f_tiny)
            cv.create_text(cx, bot_y + 8, text=label, fill=bot_col, font=self.app.f_tiny)

        for orb in self._dropping_orbs:
            if orb["y_norm"] < 0.0:
                continue
            t_idx = orb["tier"]
            cx = 1 + pad_x + t_idx * (silo_w + gap) + silo_w // 2
            oy = int(top_y + orb["y_norm"] * silo_h)
            r = 4 if orb["heavy"] else 3
            cv.create_oval(cx - r, oy - r, cx + r, oy + r, fill=(self.accent_flash if orb["heavy"] else self.accent_bright), outline="")

    def rebuild_radar_nodes(self, window_blocks: list[dict]) -> None:
        if self.is_bccx:
            all_vals = [
                float(b["staked_input_coin"])
                for b in window_blocks
                if b.get("staked_input_coin") is not None and float(b["staked_input_coin"]) > 0.0
            ]
        else:
            all_vals = [float(v) for b in window_blocks for v in (b.get("out_values_bcc") or []) if float(v) > 0.0]

        if all_vals:
            raw_lo, raw_hi = min(all_vals), max(all_vals)
            if self.is_bccx:
                raw_lo = min(raw_lo, 960.0)
            log_lo = math.log10(max(1e-6, raw_lo)) - 0.22
            log_hi = math.log10(max(raw_lo * 1.5, raw_hi)) + 0.18
            if (log_hi - log_lo) < 0.6:
                mid = (log_lo + log_hi) / 2.0
                log_lo, log_hi = mid - 0.3, mid + 0.3
        else:
            log_lo, log_hi = (2.7, 6.1) if self.is_bccx else (-1.0, 4.3)

        self._radar_log_min, self._radar_log_max = log_lo, log_hi
        span = max(0.1, log_hi - log_lo)
        nodes: list[dict] = []
        n_blks = max(1, len(window_blocks))
        for b_idx, b in enumerate(window_blocks):
            x_norm = b_idx / max(1, n_blks - 1) if n_blks > 1 else 0.5
            if self.is_bccx:
                staked_in = b.get("staked_input_coin")
                vals = [float(staked_in)] if (staked_in is not None and float(staked_in) > 0.0) else []
            else:
                vals = [float(v) for v in (b.get("out_values_bcc") or []) if float(v) > 0.0]

            for v_i, val in enumerate(vals):
                y_norm = max(0.05, min(0.95, (math.log10(max(1e-6, val)) - log_lo) / span))
                nodes.append({
                    "x_norm": max(0.02, min(0.98, x_norm + ((v_i % 3) - 1) * 0.006)),
                    "y_norm": y_norm,
                    "val": val,
                    "height": int(b.get("height", b_idx + 1)),
                    "is_heavy": val >= 100_000.0 if self.is_bccx else val >= 1_000.0,
                    "sx": 0,
                    "sy": 0,
                })
        self._radar_nodes = nodes

        flurry_max = int((self.latest_snap or {}).get("max_flurry_blocks", 1) or 1)
        self.lbl_combo_badge.config(text=f"{flurry_max}× BURST" if flurry_max >= 2 else f"{(self.latest_snap or {}).get('stake_share_pct', '100')}% POS")

        if window_blocks:
            last_b = window_blocks[-1]
            self._active_merkle_hex = str(last_b.get("merkle_hex") or ("0" * 64))
            self._active_sigil_tag = f"TIP • {self._active_merkle_hex[:6].upper()}"
        self._render_radar_static()

    def _on_radar_hover(self, event: tk.Event) -> None:
        if event.x >= self._sigil_x0:
            self.app._set_hover_hint(f"{self.ticker} Merkle Sigil: 8×8 visual fingerprint of the tip Merkle root ({self._active_merkle_hex[:16]}...)")
            return
        for nd in self._radar_nodes:
            if (event.x - nd["sx"]) ** 2 + (event.y - nd["sy"]) ** 2 <= 121:
                kind_lbl = "Staked Input" if self.is_bccx else "Output"
                self.app._set_hover_hint(f"{self.ticker} Block #{nd['height']:,} • {kind_lbl} {nd['val']:,.4f} {self.ticker}")
                return
        self.app._set_hover_hint(
            "BCCX Staked Scatter: true pre-split, pre-reward staked UTXOs across trailing 100 blocks (oldest → tip)"
            if self.is_bccx
            else "BCC UTXO Scatter: spendable outputs across trailing 100 blocks (oldest → tip)"
        )

    def _render_radar_static(self) -> None:
        cv = self.cv_radar
        cv.delete("all")
        w = max(240, cv.winfo_width())
        h = max(68, cv.winfo_height())

        _draw_round_rect(cv, 1, 1, w - 2, h - 2, r=8, fill=TUBE_WELL, outline=TUBE_BORDER, width=1)

        sigil_box_w = 102
        radar_x0, radar_x1, radar_y0, radar_y1 = 8, w - sigil_box_w - 9, 6, h - 6
        rw, rh = max(70, radar_x1 - radar_x0), max(42, radar_y1 - radar_y0)

        bg_tint = "#0e1513" if self.is_bccx else "#14110e"
        grid_tint = "#1b2e29" if self.is_bccx else "#2c2219"
        lbl_tint = "#5f9386" if self.is_bccx else "#9c7e65"

        _draw_round_rect(cv, radar_x0, radar_y0, radar_x1, radar_y1, r=6, fill=bg_tint, outline=TUBE_BORDER, width=1)

        span = max(0.1, self._radar_log_max - self._radar_log_min)
        for frac in (0.28, 0.56, 0.84):
            val_at = 10.0 ** (self._radar_log_min + frac * span)
            gy = int(radar_y1 - frac * rh)
            cv.create_line(radar_x0 + 3, gy, radar_x1 - 3, gy, fill=grid_tint, width=1, dash=(2, 4))
            cv.create_text(radar_x0 + 6, gy - 1, text=_fmt_scale_val(val_at), fill=lbl_tint, font=self.app.f_tiny, anchor="sw")

        if self.is_bccx:
            y960_norm = (math.log10(960.0) - self._radar_log_min) / span
            if 0.02 <= y960_norm <= 0.98:
                gy960 = int(radar_y1 - 3 - y960_norm * (rh - 6))
                cv.create_line(radar_x0 + 3, gy960, radar_x1 - 3, gy960, fill=TUBE_BORDER, width=1, dash=(4, 3))

        for nd in self._radar_nodes:
            sx = int(radar_x0 + 6 + nd["x_norm"] * (rw - 12))
            sy = int(radar_y1 - 4 - nd["y_norm"] * (rh - 8))
            r = 3 if nd["is_heavy"] else 2
            nd["sx"], nd["sy"] = sx, sy
            dot_col = RED_NEWS if (self.is_bccx and nd["val"] < 960.0) else self.accent_main
            cv.create_oval(sx - r, sy - r, sx + r, sy + r, fill=dot_col, outline="")

        sx0, sx1 = radar_x1 + 7, w - 9
        self._sigil_x0 = sx0
        scx = (sx0 + sx1) // 2
        _draw_round_rect(cv, sx0, radar_y0, sx1, radar_y1, r=6, fill=bg_tint, outline=TUBE_BORDER, width=1)
        cv.create_text(scx, radar_y0 + 7, text="MERKLE SIGIL", fill=self.accent_bright, font=self.app.f_tiny)

        raw_hex = self._active_merkle_hex if len(self._active_merkle_hex) >= 64 else hashlib.sha256(self.ticker.encode()).hexdigest()
        raw_bytes = bytes.fromhex(raw_hex[:64])
        cell = max(3, min(sx1 - sx0 - 16, rh - 24) // 8)
        gx0, gy0 = scx - (cell * 4), radar_y0 + 14
        for row_i in range(8):
            byte_val = raw_bytes[row_i]
            for col_half in range(4):
                if (byte_val >> col_half) & 1:
                    shade = self.accent_flash if ((byte_val >> (col_half + 4)) & 1) else self.accent_main
                    for mirror_c in (col_half, 7 - col_half):
                        px0, py0 = gx0 + mirror_c * cell, gy0 + row_i * cell
                        _draw_round_rect(cv, px0 + 1, py0 + 1, px0 + cell - 1, py0 + cell - 1, r=1, fill=shade, outline="")

        cv.create_text(scx, radar_y1 - 6, text=self._active_sigil_tag, fill=self.accent_flash, font=self.app.f_tiny)

    def sync_live_ages(self, now_ts: float) -> None:
        self.update_decadeometer(now_ts)
        self.wallet_offline = not _probe_wallet_online(Path(self.reader.path))
        if not self.latest_snap or not self.latest_snap.get("last_block_ts"):
            return
        age_s = max(0.0, now_ts - float(self.latest_snap["last_block_ts"]))
        live_age = format_age_compact(age_s)
        if live_age != self.last_age_str:
            self.last_age_str = live_age
            self.lbl_age_pill.config(text=f"LAST: {live_age}")
        if (now_ts - self._last_sig_eval_ts) >= 15.0:
            self.update_visual_signals(self.latest_snap, now_ts=now_ts)

    def apply_snapshot(self, snap: dict | None, err: str | None) -> None:
        self._scan_count += 1
        wallet_online = _probe_wallet_online(Path(self.reader.path))
        if err or not snap or snap.get("window_blocks_count", 0) == 0:
            self.is_synced = False
            self.wallet_offline = not wallet_online
            self.has_error = bool(err)
            self.lbl_status.config(text="● WALLET OFFLINE • NO DATA", fg=SLATE_IDLE)
            self.lbl_utxo_badge.config(text="0 UTXOs")
            return

        self.is_synced = True
        self.has_error = False
        self.latest_snap = snap
        now_ts = time.time()
        self.wallet_offline = not wallet_online

        tip_h = int(snap.get("tip_height", 0) or 0)
        added = int(snap.get("new_blocks", 0) or 0)
        recent_1h = int(snap.get("recent_1h_blocks", 0) or 0)
        bph_val = float(snap.get("blocks_per_hour", 0.0) or 0.0)
        age_s = max(0.0, now_ts - float(snap.get("last_block_ts") or now_ts))

        if added > 0 and self._scan_count > 1:
            self.lbl_status.config(text="● LIVE • NEW BLOCK", fg=self.accent_flash)
            newest_b = snap.get("newest_block") or {}
            z_bits = int(newest_b.get("zero_bits", 0) or 0)

            if self.is_bccx:
                staked_in = newest_b.get("staked_input_coin")
                if staked_in is not None and 0.0 < float(staked_in) < 960.0:
                    self._sub960_session_hits += 1
                    self.lbl_sub960_badge.config(text=f"<960 HITS: {self._sub960_session_hits}")
                    self._render_col_header()
                    self.app.flash_news_report(
                        f"RARE BCCX SUB-960 STAKE! Block #{tip_h:,} staked with {float(staked_in):,.4f} BCCX (< 960)!"
                    )
                elif z_bits >= 22:
                    self.app.flash_news_report(
                        f"LUCKY HASH CRIT • BCCX #{tip_h:,} hit {z_bits} leading-zero bits!"
                    )
                else:
                    self.app.flash_news_report(
                        f"BCCX BLOCK #{tip_h:,} • +{added} block(s) staked • {newest_b.get('value_out_fmt', '0')} BCCX"
                    )
            else:
                if z_bits >= 22:
                    self.app.flash_news_report(
                        f"LUCKY HASH CRIT • BCC #{tip_h:,} hit {z_bits} leading-zero bits!"
                    )
                else:
                    self.app.flash_news_report(
                        f"BCC BLOCK #{tip_h:,} • +{added} block(s) staked • {newest_b.get('value_out_fmt', '0')} BCC"
                    )
        elif self.wallet_offline:
            self.lbl_status.config(text="● WALLET OFFLINE • CACHED", fg=AMBER_WARN)
        elif recent_1h >= 2 or bph_val >= 2.0 or age_s < 3600.0:
            self.lbl_status.config(text="● LIVE • ACTIVE", fg=GREEN_OK)
        else:
            self.lbl_status.config(text="● LIVE • STAKING", fg=GREEN_OK)

        self.sync_live_ages(now_ts)
        self.update_visual_signals(snap, now_ts=now_ts)
        self.lbl_utxo_badge.config(text=f"{int(snap.get('total_utxos', 0) or 0):,} UTXOs")

        win_blocks = snap.get("window_blocks") or []
        tiers = snap.get("size_tiers", [])
        for i in range(len(self.tier_labels)):
            self.tier_target_pct[i] = float(tiers[i]["pct"]) if i < len(tiers) else 0.0
            self.tier_counts[i] = int(tiers[i]["count"]) if i < len(tiers) else 0
        self._ensure_anim_running()

        if self._scan_count == 1:
            self.spawn_utxo_orbs(win_blocks[-14:], max_orbs=18)
        elif added > 0:
            self.spawn_utxo_orbs(win_blocks[-added:], max_orbs=18)

        self.rebuild_radar_nodes(win_blocks)


class BitconnectLocalApp(tk.Tk):
    """ThebCC.info - bitconnectLocal Wire-Stream Console — Cohesive Rounded Tube Broadcast Monitor."""

    def __init__(self) -> None:
        super().__init__()
        self.withdraw()
        self.configure(bg=CASING_SILVER)
        self.title(APP_TITLE)
        self._apply_bx_icon_ram_only()
        self._lock_broadcast_4x3_geometry()

        self.f_brand = tkfont.Font(family="Ubuntu", size=12, weight="bold", slant="italic", underline=False)
        self.f_col_title = tkfont.Font(family="Ubuntu", size=10, weight="bold", slant="italic", underline=False)
        self.f_height_pill = tkfont.Font(family="Ubuntu", size=9, weight="bold", slant="italic", underline=False)
        self.f_path = tkfont.Font(family="Ubuntu", size=8, weight="bold", slant="italic", underline=False)
        self.f_sec = tkfont.Font(family="Ubuntu", size=8, weight="bold", slant="italic", underline=False)
        self.f_micro = tkfont.Font(family="Ubuntu", size=8, weight="bold", slant="italic", underline=False)
        self.f_tiny = tkfont.Font(family="Ubuntu", size=7, weight="bold", slant="italic", underline=False)

        self.busy = False
        self._hover_fn = None
        self._breaking_until = 0.0
        self._ticker_stories: list[tuple[str, str]] = [
            ("24/7 LIVE TV", f"{APP_TITLE} — Read-only local wire broadcast"),
        ]
        self._ticker_idx = 0

        self.bcc_globe_frames: list[ImageTk.PhotoImage] = []
        self.bccx_globe_frames: list[ImageTk.PhotoImage] = []
        self.globe_idx = 0
        self._load_tinted_globe_frames()

        self._build_ui()
        self._show_2s_circular_splash()

        self.after(100, lambda: self.trigger_dual_poll(force_tail_jump=True))
        self.after(POLL_INTERVAL_MS, self._auto_poll_loop)
        self.after(1000, self._live_tick_loop)
        self.after(4500, self._rotate_broadcast_ticker)
        self.after(220, self._globe_anim_loop)

    def _show_2s_circular_splash(self) -> None:
        """Dead-center 2.0s circular GIF-only splash with transparent outer corners and brushed-silver rim."""
        size = 280
        chroma_bg = "#010203"
        frames = self._load_circular_splash_frames(
            BCC3D_SPLASH_PATH, target_size=size, chroma_rgb=(1, 2, 3)
        )
        if not frames:
            self.deiconify()
            return

        splash = tk.Toplevel(self)
        splash.overrideredirect(True)
        splash.configure(bg=chroma_bg)
        try:
            splash.wm_attributes("-transparentcolor", chroma_bg)
            splash.attributes("-topmost", True)
        except Exception:
            pass

        self.update_idletasks()
        sx = max(0, (self.winfo_screenwidth() - size) // 2)
        sy = max(0, (self.winfo_screenheight() - size) // 2)
        splash.geometry(f"{size}x{size}+{sx}+{sy}")

        lbl_img = tk.Label(splash, image=frames[0], bg=chroma_bg, bd=0, highlightthickness=0)
        lbl_img.image = frames[0]
        lbl_img.pack(fill="both", expand=True)

        start_t = time.monotonic()

        def _animate_splash(f_idx: int = 0) -> None:
            if not splash.winfo_exists():
                self.deiconify()
                return
            if (time.monotonic() - start_t) >= 2.0:
                self.deiconify()
                splash.destroy()
                return
            if len(frames) > 1:
                cur_f = frames[f_idx % len(frames)]
                lbl_img.config(image=cur_f)
                lbl_img.image = cur_f
            self.after(65, lambda: _animate_splash(f_idx + 1))

        _animate_splash(0)

    def _lock_broadcast_4x3_geometry(self) -> None:
        """Viewable, unclipped 1120x840 (exact 4:3) CRT studio broadcast monitor."""
        self.update_idletasks()
        scr_w = self.winfo_screenwidth()
        scr_h = self.winfo_screenheight()

        target_w, target_h = 1120, 840
        if scr_h < 880 or scr_w < 1160:
            target_h = max(720, int(scr_h * 0.90))
            target_w = int(round(target_h * (4.0 / 3.0)))

        win_x = max(0, (scr_w - target_w) // 2)
        win_y = max(0, (scr_h - target_h) // 2 - 14)
        self.geometry(f"{target_w}x{target_h}+{win_x}+{win_y}")
        self.minsize(target_w, target_h)
        self.maxsize(target_w, target_h)
        self.resizable(False, False)

    def _apply_bx_icon_ram_only(self) -> None:
        """Zero-byte disk footprint window icon loaded strictly in volatile RAM."""
        if BX_ICON_PATH.exists():
            try:
                with Image.open(BX_ICON_PATH) as raw_im:
                    im = raw_im.convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(im)
                self.iconphoto(True, photo)
                self._win_icon = photo
            except Exception:
                pass

    def _load_circular_splash_frames(
        self,
        asset_path: Path,
        target_size: int = 280,
        chroma_rgb: tuple[int, int, int] = (1, 2, 3),
    ) -> list[ImageTk.PhotoImage]:
        if not asset_path.exists():
            return []
        try:
            with Image.open(asset_path) as im:
                border_px = 4
                inner_size = target_size - border_px * 2

                outer_mask = Image.new("L", (target_size, target_size), 0)
                ImageDraw.Draw(outer_mask).ellipse((0, 0, target_size - 1, target_size - 1), fill=255)

                inner_mask = Image.new("L", (inner_size, inner_size), 0)
                ImageDraw.Draw(inner_mask).ellipse((0, 0, inner_size - 1, inner_size - 1), fill=255)

                out: list[ImageTk.PhotoImage] = []
                for frame in ImageSequence.Iterator(im):
                    rgba = frame.convert("RGBA")
                    fitted = ImageOps.fit(
                        rgba, (inner_size, inner_size), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5)
                    )

                    disc = Image.new("RGBA", (target_size, target_size), (125, 132, 142, 255))
                    ImageDraw.Draw(disc).ellipse(
                        (1, 1, target_size - 2, target_size - 2), fill=(184, 189, 196, 255)
                    )
                    disc.paste(fitted, (border_px, border_px), inner_mask)

                    final_img = Image.new("RGBA", (target_size, target_size), (*chroma_rgb, 255))
                    final_img.paste(disc, (0, 0), outer_mask)
                    out.append(ImageTk.PhotoImage(final_img))
                return out
        except Exception:
            return []

    def _load_logo_image(self, asset_path: Path, size: int = 20, circular: bool = True) -> ImageTk.PhotoImage | None:
        if not asset_path.exists():
            return None
        try:
            with Image.open(asset_path) as im:
                rgba = im.convert("RGBA")
                if circular:
                    side = min(rgba.width, rgba.height)
                    left, top = (rgba.width - side) // 2, (rgba.height - side) // 2
                    cropped = rgba.crop((left, top, left + side, left + side))
                    hi = size * 4
                    resized = cropped.resize((hi, hi), Image.Resampling.LANCZOS)
                    mask = Image.new("L", (hi, hi), 0)
                    ImageDraw.Draw(mask).ellipse((1, 1, hi - 2, hi - 2), fill=255)
                    masked = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
                    masked.paste(resized, (0, 0), mask)
                    return ImageTk.PhotoImage(masked.resize((size, size), Image.Resampling.LANCZOS))
                return ImageTk.PhotoImage(rgba.resize((size, size), Image.Resampling.LANCZOS))
        except Exception:
            return None

    @staticmethod
    def _tint_globe_frame(rgba: Image.Image, target_hex: str) -> ImageTk.PhotoImage:
        r_a, g_a, b_a = rgba.split()[:3]
        alpha = rgba.getchannel("A")
        gray = ImageOps.grayscale(Image.merge("RGB", (r_a, g_a, b_a)))
        colored = ImageOps.colorize(gray, black="#241202" if target_hex == BCC_MAIN else "#04261e", white=target_hex)
        out = colored.convert("RGBA")
        out.putalpha(alpha)
        return ImageTk.PhotoImage(out)

    def _load_tinted_globe_frames(self) -> None:
        if not GLOBE_PATH.exists():
            return
        try:
            with Image.open(GLOBE_PATH) as im:
                raw_frames = [
                    frame.convert("RGBA").resize((18, 18), Image.Resampling.LANCZOS)
                    for frame in ImageSequence.Iterator(im)
                ]
            if len(raw_frames) == 1:
                base = raw_frames[0]
                raw_frames = [base.rotate(a, resample=Image.Resampling.BICUBIC) for a in range(0, 360, 20)]
            self.bcc_globe_frames = [self._tint_globe_frame(f, BCC_MAIN) for f in raw_frames]
            self.bccx_globe_frames = [self._tint_globe_frame(f, BCCX_MAIN) for f in raw_frames]
        except Exception:
            self.bcc_globe_frames = []
            self.bccx_globe_frames = []

    def flash_news_report(self, headline: str) -> None:
        self._breaking_until = time.time() + 14.0
        if self._hover_fn is None:
            self.lbl_ticker_tag.config(text="📺 NEWS REPORT", bg=RED_NEWS, fg=FG_LIGHT)
            self.lbl_hover_bar.config(text=headline, fg=BCC_FLASH)
            self._layout_chyron()

    def _set_hover_hint(self, hint: str | None) -> None:
        if hint:
            self.lbl_ticker_tag.config(text="INSPECT", bg=BCC_MAIN, fg=TUBE_BLACK)
            self.lbl_hover_bar.config(text=hint, fg=BCC_FLASH)
        elif self._hover_fn is None:
            self._render_current_ticker_story()
        self._layout_chyron()

    def _bind_action_hover(self, widget: tk.Widget, desc: str) -> None:
        self._bind_dynamic_hover(widget, lambda d=desc: d)

    def _bind_dynamic_hover(self, widget: tk.Widget, fn) -> None:
        def _on_enter(_e) -> None:
            self._hover_fn = fn
            self._set_hover_hint(fn())

        def _on_leave(_e) -> None:
            if self._hover_fn is fn:
                self._hover_fn = None
                self._set_hover_hint(None)

        widget.bind("<Enter>", _on_enter, add="+")
        widget.bind("<Leave>", _on_leave, add="+")

    def _rebuild_ticker_stories(self) -> None:
        stories: list[tuple[str, str]] = []
        bcc = self.bcc_panel.latest_snap or {}
        bccx = self.bccx_panel.latest_snap or {}

        sub_cnt_x = int(bccx.get("sub_960_count", 0) or 0)
        tot_u_x = int(bccx.get("window_blocks_count", 0) or 0)
        if sub_cnt_x > 0 and tot_u_x > 0:
            stories.append((
                "📺 NEWS REPORT",
                f"BCCX SUB-960 STAKE WATCH: {sub_cnt_x} of {tot_u_x} blocks staked under 960 BCCX (lowest: {bccx.get('smallest_recent_utxo')})!",
            ))

        if bcc.get("last_block_age"):
            stories.append(("BCC LIVE", f"Block #{int(bcc.get('tip_height', 0)):,} ({bcc.get('last_block_age')}) • ~{bcc.get('blocks_per_hour', '0')}/hr • {bcc.get('stake_share_pct', '100')}% PoS"))
        if bccx.get("last_block_age"):
            stories.append(("BCCX LIVE", f"Block #{int(bccx.get('tip_height', 0)):,} ({bccx.get('last_block_age')}) • ~{bccx.get('blocks_per_hour', '0')}/hr • {bccx.get('stake_share_pct', '100')}% PoS"))
        if bcc.get("largest_recent_utxo"):
            stories.append(("WINDOW RECORD", f"Largest BCC output in last 100 blocks: {bcc['largest_recent_utxo']}"))
        if bccx.get("largest_recent_utxo"):
            stories.append(("WINDOW RECORD", f"Largest BCCX staked input in last 100 blocks: {bccx['largest_recent_utxo']}"))
        if bcc.get("window_issued_bcc") and bccx.get("window_issued_bcc"):
            stories.append(("DUAL-CHAIN TV", f"100-Block Volume: {bcc['window_issued_bcc']} ({bcc.get('total_utxos', 0)} UTXOs) vs {bccx['window_issued_bcc']} ({bccx.get('total_utxos', 0)} UTXOs)"))

        if stories:
            self._ticker_stories = stories

    def _render_current_ticker_story(self) -> None:
        if self._hover_fn is not None or time.time() < self._breaking_until or not self._ticker_stories:
            return
        tag, msg = self._ticker_stories[self._ticker_idx % len(self._ticker_stories)]
        tag_bg, tag_fg = (RED_NEWS, FG_LIGHT) if "NEWS REPORT" in tag else ((BCCX_MAIN, TUBE_BLACK) if "BCCX" in tag else ((BCC_MAIN, TUBE_BLACK) if "BCC" in tag else (TUBE_WELL, BCC_FLASH)))
        self.lbl_ticker_tag.config(text=tag, bg=tag_bg, fg=tag_fg)
        self.lbl_hover_bar.config(text=msg, fg=FG_SOFT)
        self._layout_chyron()

    def _rotate_broadcast_ticker(self) -> None:
        if self._hover_fn is None and time.time() >= self._breaking_until and self._ticker_stories:
            self._ticker_idx = (self._ticker_idx + 1) % len(self._ticker_stories)
            self._render_current_ticker_story()
        self.after(4500, self._rotate_broadcast_ticker)

    def _build_compatible_pill(self, parent: tk.Widget) -> tk.Canvas:
        """Smooth rounded white pill with black 'Compatible With' and 'and' text, centered symmetrically."""
        pill_w, pill_h = 342, 26
        cv = tk.Canvas(parent, width=pill_w, height=pill_h, bg=CASING_SILVER, highlightthickness=0, cursor="hand2")
        _draw_round_rect(cv, 1, 1, pill_w - 2, pill_h - 2, r=12, fill=FG_LIGHT, outline=INK_DARK, width=1.5)

        self._compat_imgs: list[ImageTk.PhotoImage] = []
        bc1_img = self._load_logo_image(BC1_PATH, size=14, circular=True)
        bc2_img = self._load_logo_image(BC2_PATH, size=14, circular=True)
        bcx1_img = self._load_logo_image(BCX1_LOGO_PATH, size=14, circular=True)

        x_pos = 0
        cv.create_text(x_pos, pill_h // 2, text="Compatible With", fill=INK_DARK, font=self.f_path, anchor="w", tags="pill_content")
        x_pos += 98

        if bc1_img is not None:
            self._compat_imgs.append(bc1_img)
            cv.create_image(x_pos, pill_h // 2, image=bc1_img, anchor="w", tags="pill_content")
            x_pos += 17
        cv.create_text(x_pos, pill_h // 2, text="BCC", fill=BCC_ON_WHITE, font=self.f_sec, anchor="w", tags="pill_content")
        x_pos += 33

        if bc2_img is not None:
            self._compat_imgs.append(bc2_img)
            cv.create_image(x_pos, pill_h // 2, image=bc2_img, anchor="w", tags="pill_content")
            x_pos += 17
        cv.create_text(x_pos, pill_h // 2, text="BCC", fill=BCC_ON_WHITE, font=self.f_sec, anchor="w", tags="pill_content")
        x_pos += 32

        cv.create_text(x_pos, pill_h // 2, text="and", fill=INK_DARK, font=self.f_path, anchor="w", tags="pill_content")
        x_pos += 26

        if bcx1_img is not None:
            self._compat_imgs.append(bcx1_img)
            cv.create_image(x_pos, pill_h // 2, image=bcx1_img, anchor="w", tags="pill_content")
            x_pos += 17
        cv.create_text(x_pos, pill_h // 2, text="BCCX", fill=BCCX_ON_WHITE, font=self.f_sec, anchor="w", tags="pill_content")

        bbox = cv.bbox("pill_content")
        if bbox:
            content_w = bbox[2] - bbox[0]
            shift_x = max(8, (pill_w - content_w) / 2.0 - bbox[0])
            cv.move("pill_content", shift_x, 0)

        self._bind_action_hover(cv, COMPAT_HOVER_DESC)
        cv.bind("<Button-1>", lambda _e: webbrowser.open(COMPAT_SETUP_URL))
        return cv

    def _build_rounded_sync_badge(self, parent: tk.Widget, default_text: str, fg: str, dot_color: str, globe_frames: list[ImageTk.PhotoImage]) -> tk.Canvas:
        """Smooth rounded footer sync badge with balanced text + globe/dot indicator."""
        w, h = 156, 26
        cv = tk.Canvas(parent, width=w, height=h, bg=CASING_SILVER, highlightthickness=0)
        _draw_round_rect(cv, 1, 1, w - 2, h - 2, r=11, fill=TUBE_BLACK, outline=TUBE_BORDER, width=1.2)
        if globe_frames:
            txt_id = cv.create_text(w // 2 - 11, h // 2, text=default_text, fill=fg, font=self.f_path, anchor="center")
            img_id = cv.create_image(w - 17, h // 2, image=globe_frames[0], anchor="center")
            cv._dot_id = None  # type: ignore[attr-defined]
            cv._img_id = img_id  # type: ignore[attr-defined]
        else:
            txt_id = cv.create_text(w // 2 - 7, h // 2, text=default_text, fill=fg, font=self.f_path, anchor="center")
            dot_id = cv.create_oval(w - 20, (h // 2) - 4, w - 12, (h // 2) + 4, fill=dot_color, outline="")
            cv._dot_id = dot_id  # type: ignore[attr-defined]
            cv._img_id = None  # type: ignore[attr-defined]
        cv._text_id = txt_id  # type: ignore[attr-defined]
        return cv

    def _layout_top_header(self) -> None:
        cv = self.cv_top_hdr
        cv.delete("bg_tube")
        w = max(400, cv.winfo_width())
        h = max(44, cv.winfo_height())
        _draw_round_rect(cv, 1, 1, w - 2, h - 2, r=11, fill=TUBE_BLACK, outline=TUBE_BORDER, width=1.5, tags="bg_tube")

        cv.create_window(12, h // 2, window=self.cv_bcc_h, anchor="w", tags="bg_tube")
        cv.create_window(w - 13, h // 2, window=self.cv_bccx_h, anchor="e", tags="bg_tube")

        cx = w // 2
        self.lbl_brand.update_idletasks()
        bw = self.lbl_brand.winfo_reqwidth()
        pw = self.cv_twin_pulse.winfo_reqwidth()
        total_w = bw + 9 + pw
        start_x = cx - total_w // 2
        cv.create_window(start_x, 15, window=self.lbl_brand, anchor="w", tags="bg_tube")
        cv.create_window(start_x + bw + 9, 15, window=self.cv_twin_pulse, anchor="w", tags="bg_tube")

        beam_w = min(420, max(200, w - 340))
        self.cv_momentum.configure(width=beam_w, height=7)
        cv.create_window(cx, h - 9, window=self.cv_momentum, anchor="center", width=beam_w, height=7, tags="bg_tube")
        self._render_momentum_beam()

    def _layout_chyron(self) -> None:
        cv = getattr(self, "cv_chyron", None)
        if cv is None:
            return
        cv.delete("bg_tube")
        w = max(300, cv.winfo_width())
        h = max(24, cv.winfo_height())
        _draw_round_rect(cv, 1, 1, w - 2, h - 2, r=9, fill=TUBE_BLACK, outline=TUBE_BORDER, width=1.2, tags="bg_tube")

        self.lbl_ticker_tag.update_idletasks()
        self.lbl_hover_bar.update_idletasks()
        tw = self.lbl_ticker_tag.winfo_reqwidth()
        mw = min(w - tw - 32, self.lbl_hover_bar.winfo_reqwidth())
        total = tw + 8 + max(40, mw)
        sx = (w - total) // 2
        cv.create_window(sx, h // 2, window=self.lbl_ticker_tag, anchor="w", tags="bg_tube")
        cv.create_window(sx + tw + 8, h // 2, window=self.lbl_hover_bar, anchor="w", tags="bg_tube")

    def _build_ui(self) -> None:
        # Outer window frame stays crisp/square as requested; all inner tubes & badges are smoothly rounded
        outer = tk.Frame(self, bg=CASING_SILVER, highlightbackground=CASING_HIGHLIGHT, highlightthickness=2, padx=10, pady=8)
        outer.pack(fill="both", expand=True)

        # Rounded Top Broadcast Header Tube
        self.cv_top_hdr = tk.Canvas(outer, height=50, bg=CASING_SILVER, highlightthickness=0)
        self.cv_top_hdr.pack(fill="x", pady=(0, 5))
        self.cv_top_hdr.bind("<Configure>", lambda _e: self._layout_top_header())

        self.cv_bcc_h, self._tid_bcc_h = self._build_rounded_status_pill(
            self.cv_top_hdr, "BCC #—", fg=BCC_BRIGHT, outline=BCC_MAIN, width=116, height=24
        )
        self._bind_dynamic_hover(
            self.cv_bcc_h,
            lambda: f"bitconnectCoin (BCC) Chain Height: #{int((self.bcc_panel.latest_snap or {}).get('tip_height', 0)):,}",
        )

        self.lbl_brand = tk.Label(self.cv_top_hdr, text=APP_TITLE, bg=TUBE_BLACK, fg=FG_LIGHT, font=self.f_brand, cursor="hand2", bd=0, highlightthickness=0)
        self.lbl_brand.bind("<Button-1>", lambda _e: webbrowser.open(GITHUB_HOME_URL))
        self.lbl_brand.bind("<Enter>", lambda _e: self.lbl_brand.config(fg=BCC_BRIGHT), add="+")
        self.lbl_brand.bind("<Leave>", lambda _e: self.lbl_brand.config(fg=FG_LIGHT), add="+")
        self._bind_action_hover(self.lbl_brand, f"{APP_TITLE} • 24/7 Zero-RPC RAM Broadcast Console — {GITHUB_HOME_URL}")

        self.cv_twin_pulse = tk.Canvas(self.cv_top_hdr, width=228, height=22, bg=TUBE_BLACK, highlightthickness=0)
        _draw_round_rect(self.cv_twin_pulse, 1, 1, 226, 20, r=9, fill=TUBE_WELL, outline=TUBE_BORDER, width=1.2)
        self._tid_twin_pulse = self.cv_twin_pulse.create_text(
            114, 11, text="⚡ LAST HIT • SCANNING", fill=BCCX_BRIGHT, font=self.f_sec, anchor="center"
        )
        self._twin_pulse_tip = "Shows whichever chain minted the most recent block and its exact block height"
        self._bind_dynamic_hover(self.cv_twin_pulse, lambda: self._twin_pulse_tip)

        self.cv_momentum = tk.Canvas(self.cv_top_hdr, height=7, width=400, bg=TUBE_BLACK, highlightthickness=0)
        self.cv_momentum.bind("<Configure>", lambda _e: self._render_momentum_beam())
        self._bind_action_hover(self.cv_momentum, "Dual-Chain Live Momentum Beam: compares real-time block cadence between BCC (orange) and BCCX (mint-teal)")

        self.cv_bccx_h, self._tid_bccx_h = self._build_rounded_status_pill(
            self.cv_top_hdr, "BCCX #—", fg=BCCX_BRIGHT, outline=BCCX_MAIN, width=116, height=24
        )
        self._bind_dynamic_hover(
            self.cv_bccx_h,
            lambda: f"bitconnectX (BCCX) Chain Height: #{int((self.bccx_panel.latest_snap or {}).get('tip_height', 0)):,}",
        )

        # Rounded Centered Lower-Third Chyron Tube
        self.cv_chyron = tk.Canvas(outer, height=28, bg=CASING_SILVER, highlightthickness=0)
        self.cv_chyron.pack(fill="x", pady=(0, 6))
        self.cv_chyron.bind("<Configure>", lambda _e: self._layout_chyron())

        self.lbl_ticker_tag = tk.Label(self.cv_chyron, text="24/7 LIVE TV", bg=TUBE_WELL, fg=BCC_FLASH, font=self.f_tiny, padx=7, pady=1)
        self.lbl_hover_bar = tk.Label(
            self.cv_chyron,
            text=f"{APP_TITLE} — Read-only local wire broadcast",
            bg=TUBE_BLACK,
            fg=FG_SOFT,
            font=self.f_path,
            anchor="center",
            bd=0,
            highlightthickness=0,
        )

        # Footer Bar on Brushed Silver Casing
        footer = tk.Frame(outer, bg=CASING_SILVER)
        footer.pack(side="bottom", fill="x", pady=(6, 0))
        footer.columnconfigure(0, weight=1)
        footer.columnconfigure(1, weight=2)
        footer.columnconfigure(2, weight=1)

        left_foot = tk.Frame(footer, bg=CASING_SILVER)
        left_foot.grid(row=0, column=0, sticky="nsew")
        self.cv_bcc_sync_badge = self._build_rounded_sync_badge(left_foot, "BCC Synced", BCC_FLASH, BCC_MAIN, self.bcc_globe_frames)
        self.cv_bcc_sync_badge.pack(anchor="center")
        self._bind_dynamic_hover(self.cv_bcc_sync_badge, lambda: f"BCC Reader • {self._get_bcc_sync_label()} • {self.bcc_panel.reader.path}")

        mid_foot = tk.Frame(footer, bg=CASING_SILVER)
        mid_foot.grid(row=0, column=1, sticky="nsew")
        self._build_compatible_pill(mid_foot).pack(anchor="center")

        right_foot = tk.Frame(footer, bg=CASING_SILVER)
        right_foot.grid(row=0, column=2, sticky="nsew")
        self.cv_bccx_sync_badge = self._build_rounded_sync_badge(right_foot, "BCCX Synced", BCCX_FLASH, BCCX_MAIN, self.bccx_globe_frames)
        self.cv_bccx_sync_badge.pack(anchor="center")
        self._bind_dynamic_hover(self.cv_bccx_sync_badge, lambda: f"BCCX Reader • {self._get_bccx_sync_label()} • {self.bccx_panel.reader.path}")

        # Seamless CRT Tube Screen with a Single Crisp 2px Silver Center Divider
        screen_shell = tk.Frame(
            outer,
            bg=CASING_SILVER,
            highlightbackground=CASING_SHADOW,
            highlightthickness=2,
            padx=0,
            pady=0,
        )
        screen_shell.pack(fill="both", expand=True)
        screen_shell.columnconfigure(0, weight=1, uniform="chains")
        screen_shell.columnconfigure(1, weight=0)
        screen_shell.columnconfigure(2, weight=1, uniform="chains")
        screen_shell.rowconfigure(0, weight=1)

        self.bcc_panel = ChainColumnPanel(self, screen_shell, "bcc")
        self.bcc_panel.frame.grid(row=0, column=0, sticky="nsew")

        center_divider = tk.Frame(screen_shell, width=2, bg=CASING_SILVER)
        center_divider.grid(row=0, column=1, sticky="ns")

        self.bccx_panel = ChainColumnPanel(self, screen_shell, "bccx")
        self.bccx_panel.frame.grid(row=0, column=2, sticky="nsew")

    def _build_rounded_status_pill(
        self,
        parent: tk.Widget,
        text: str,
        fg: str,
        outline: str,
        width: int = 128,
        height: int = 24,
        font=None,
    ) -> tuple[tk.Canvas, int]:
        """Draw a smooth rounded status/height badge on a Canvas and return (canvas, text_id)."""
        fnt = font or self.f_height_pill
        cv = tk.Canvas(parent, width=width, height=height, bg=TUBE_BLACK, highlightthickness=0)
        _draw_round_rect(cv, 1, 1, width - 2, height - 2, r=10, fill=TUBE_WELL, outline=outline, width=1.2)
        tid = cv.create_text(width // 2, height // 2, text=text, fill=fg, font=fnt, anchor="center")
        return cv, tid

    def _get_bcc_sync_label(self) -> str:
        return str(self.cv_bcc_sync_badge.itemcget(self.cv_bcc_sync_badge._text_id, "text"))  # type: ignore[attr-defined]

    def _get_bccx_sync_label(self) -> str:
        return str(self.cv_bccx_sync_badge.itemcget(self.cv_bccx_sync_badge._text_id, "text"))  # type: ignore[attr-defined]

    def _render_momentum_beam(self) -> None:
        cv = self.cv_momentum
        cv.delete("all")
        w = max(120, cv.winfo_width())
        h = max(5, cv.winfo_height())
        _draw_round_rect(cv, 1, 0, w - 2, h - 1, r=3, fill=TUBE_WELL, outline=TUBE_BORDER, width=1)
        bcc_bph = float((self.bcc_panel.latest_snap or {}).get("blocks_per_hour", 1.0) or 1.0) if hasattr(self, "bcc_panel") else 1.0
        bccx_bph = float((self.bccx_panel.latest_snap or {}).get("blocks_per_hour", 1.0) or 1.0) if hasattr(self, "bccx_panel") else 1.0
        tot = max(0.1, bcc_bph + bccx_bph)
        split_x = max(14, min(w - 15, int(round((bcc_bph / tot) * (w - 6))) + 3))
        if split_x > 5:
            _draw_round_rect(cv, 3, 1, split_x, h - 2, r=2, fill=BCC_MAIN, outline="")
        if (w - 3) > split_x:
            _draw_round_rect(cv, split_x, 1, w - 3, h - 2, r=2, fill=BCCX_MAIN, outline="")
        cv.create_line(split_x, 1, split_x, h - 2, fill=FG_LIGHT, width=2)

    def _update_global_correlations(self) -> None:
        bcc_snap, bccx_snap = self.bcc_panel.latest_snap or {}, self.bccx_panel.latest_snap or {}
        h_bcc = int(bcc_snap.get("tip_height", 0) or 0)
        h_bccx = int(bccx_snap.get("tip_height", 0) or 0)

        self.cv_bcc_h.itemconfigure(self._tid_bcc_h, text=f"BCC #{h_bcc:,}" if h_bcc > 0 else "BCC #—")
        self.cv_bccx_h.itemconfigure(self._tid_bccx_h, text=f"BCCX #{h_bccx:,}" if h_bccx > 0 else "BCCX #—")

        t_bcc, t_bccx = bcc_snap.get("last_block_ts"), bccx_snap.get("last_block_ts")
        if t_bcc and t_bccx:
            tb, tx = float(t_bcc), float(t_bccx)
            delta_s = abs(tb - tx)
            if delta_s <= 90.0:
                self.cv_twin_pulse.itemconfigure(
                    self._tid_twin_pulse, text=f"⚡ TWIN PULSE • BCC #{h_bcc:,} & BCCX #{h_bccx:,}", fill=BCC_FLASH
                )
                self._twin_pulse_tip = f"Twin Pulse: BCC (#{h_bcc:,}) and BCCX (#{h_bccx:,}) minted blocks within {int(round(delta_s))} seconds"
            elif tb >= tx:
                self.cv_twin_pulse.itemconfigure(self._tid_twin_pulse, text=f"⚡ LAST HIT: BCC #{h_bcc:,}", fill=BCC_BRIGHT)
                self._twin_pulse_tip = f"Last Hit: bitconnectCoin minted block #{h_bcc:,} most recently ({format_duration_short(delta_s)} ahead of BCCX #{h_bccx:,})"
            else:
                self.cv_twin_pulse.itemconfigure(self._tid_twin_pulse, text=f"⚡ LAST HIT: BCCX #{h_bccx:,}", fill=BCCX_BRIGHT)
                self._twin_pulse_tip = f"Last Hit: bitconnectX minted block #{h_bccx:,} most recently ({format_duration_short(delta_s)} ahead of BCC #{h_bcc:,})"
        elif t_bcc:
            self.cv_twin_pulse.itemconfigure(self._tid_twin_pulse, text=f"⚡ LAST HIT: BCC #{h_bcc:,}", fill=BCC_BRIGHT)
            self._twin_pulse_tip = f"Last Hit: bitconnectCoin block #{h_bcc:,}"
        elif t_bccx:
            self.cv_twin_pulse.itemconfigure(self._tid_twin_pulse, text=f"⚡ LAST HIT: BCCX #{h_bccx:,}", fill=BCCX_BRIGHT)
            self._twin_pulse_tip = f"Last Hit: bitconnectX block #{h_bccx:,}"

        self._render_momentum_beam()

    def _update_footer_wallet_states(self) -> None:
        if not self.bcc_panel.is_synced:
            self.cv_bcc_sync_badge.itemconfigure(self.cv_bcc_sync_badge._text_id, text="BCC No Data", fill=SLATE_IDLE)  # type: ignore[attr-defined]
            if self.cv_bcc_sync_badge._dot_id is not None:  # type: ignore[attr-defined]
                self.cv_bcc_sync_badge.itemconfigure(self.cv_bcc_sync_badge._dot_id, fill=SLATE_IDLE)  # type: ignore[attr-defined]
        elif self.bcc_panel.wallet_offline:
            self.cv_bcc_sync_badge.itemconfigure(self.cv_bcc_sync_badge._text_id, text="BCC Wallet Offline", fill=AMBER_WARN)  # type: ignore[attr-defined]
            if self.cv_bcc_sync_badge._dot_id is not None:  # type: ignore[attr-defined]
                self.cv_bcc_sync_badge.itemconfigure(self.cv_bcc_sync_badge._dot_id, fill=AMBER_WARN)  # type: ignore[attr-defined]
        else:
            self.cv_bcc_sync_badge.itemconfigure(self.cv_bcc_sync_badge._text_id, text="BCC Synced", fill=BCC_FLASH)  # type: ignore[attr-defined]
            if self.cv_bcc_sync_badge._dot_id is not None:  # type: ignore[attr-defined]
                self.cv_bcc_sync_badge.itemconfigure(self.cv_bcc_sync_badge._dot_id, fill=BCC_MAIN)  # type: ignore[attr-defined]

        if not self.bccx_panel.is_synced:
            self.cv_bccx_sync_badge.itemconfigure(self.cv_bccx_sync_badge._text_id, text="BCCX No Data", fill=SLATE_IDLE)  # type: ignore[attr-defined]
            if self.cv_bccx_sync_badge._dot_id is not None:  # type: ignore[attr-defined]
                self.cv_bccx_sync_badge.itemconfigure(self.cv_bccx_sync_badge._dot_id, fill=SLATE_IDLE)  # type: ignore[attr-defined]
        elif self.bccx_panel.wallet_offline:
            self.cv_bccx_sync_badge.itemconfigure(self.cv_bccx_sync_badge._text_id, text="BCCX Wallet Offline", fill=AMBER_WARN)  # type: ignore[attr-defined]
            if self.cv_bccx_sync_badge._dot_id is not None:  # type: ignore[attr-defined]
                self.cv_bccx_sync_badge.itemconfigure(self.cv_bccx_sync_badge._dot_id, fill=AMBER_WARN)  # type: ignore[attr-defined]
        else:
            self.cv_bccx_sync_badge.itemconfigure(self.cv_bccx_sync_badge._text_id, text="BCCX Synced", fill=BCCX_FLASH)  # type: ignore[attr-defined]
            if self.cv_bccx_sync_badge._dot_id is not None:  # type: ignore[attr-defined]
                self.cv_bccx_sync_badge.itemconfigure(self.cv_bccx_sync_badge._dot_id, fill=BCCX_MAIN)  # type: ignore[attr-defined]

    def trigger_dual_poll(self, force_tail_jump: bool = False) -> None:
        if self.busy:
            return
        self.busy = True

        def _poll_one(panel: ChainColumnPanel) -> tuple[dict | None, str | None]:
            try:
                return panel.reader.poll_latest(force_tail_jump=force_tail_jump), None
            except Exception as exc:
                return None, str(exc)

        def _worker() -> None:
            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(_poll_one, self.bcc_panel)
                f2 = pool.submit(_poll_one, self.bccx_panel)
                r1, r2 = f1.result(), f2.result()
            self.after(0, lambda: self._finish_dual_poll(r1, r2))

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_dual_poll(self, res_bcc: tuple[dict | None, str | None], res_bccx: tuple[dict | None, str | None]) -> None:
        self.busy = False
        self.bcc_panel.apply_snapshot(*res_bcc)
        self.bccx_panel.apply_snapshot(*res_bccx)
        self._update_footer_wallet_states()
        self._update_global_correlations()
        self._rebuild_ticker_stories()
        if self._hover_fn is not None:
            self._set_hover_hint(self._hover_fn())
        elif time.time() >= self._breaking_until:
            self._render_current_ticker_story()

    def _auto_poll_loop(self) -> None:
        self.trigger_dual_poll(force_tail_jump=False)
        self.after(POLL_INTERVAL_MS, self._auto_poll_loop)

    def _live_tick_loop(self) -> None:
        now_ts = time.time()
        self._update_global_correlations()
        self.bcc_panel.sync_live_ages(now_ts)
        self.bccx_panel.sync_live_ages(now_ts)
        self._update_footer_wallet_states()
        if self._hover_fn is not None:
            self._set_hover_hint(self._hover_fn())
        self.after(1000, self._live_tick_loop)

    def _globe_anim_loop(self) -> None:
        if (
            self.bcc_globe_frames
            and self.cv_bcc_sync_badge._img_id is not None  # type: ignore[attr-defined]
            and self.bcc_panel.is_synced
            and not self.bcc_panel.wallet_offline
        ):
            self.cv_bcc_sync_badge.itemconfigure(
                self.cv_bcc_sync_badge._img_id,  # type: ignore[attr-defined]
                image=self.bcc_globe_frames[self.globe_idx % len(self.bcc_globe_frames)],
            )
        if (
            self.bccx_globe_frames
            and self.cv_bccx_sync_badge._img_id is not None  # type: ignore[attr-defined]
            and self.bccx_panel.is_synced
            and not self.bccx_panel.wallet_offline
        ):
            self.cv_bccx_sync_badge.itemconfigure(
                self.cv_bccx_sync_badge._img_id,  # type: ignore[attr-defined]
                image=self.bccx_globe_frames[(self.globe_idx + 4) % len(self.bccx_globe_frames)],
            )
        self.globe_idx += 1
        self.after(220, self._globe_anim_loop)


def main() -> None:
    app = BitconnectLocalApp()
    app.mainloop()


if __name__ == "__main__":
    main()