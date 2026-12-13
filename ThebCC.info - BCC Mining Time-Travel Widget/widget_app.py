import os
import re
import statistics
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from collections import Counter
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

from PIL import Image, ImageDraw, ImageSequence, ImageTk

from chain_reader import (
    DEFAULT_DESYNC_AGE_SEC,
    DISPLAY_TIER_LABELS,
    STREAM_TAPE_BLOCKS,
    LiveLatestChainReader,
    _bits_to_diff,
    _classify_tier_index,
    _gini_coefficient,
    default_blk_path,
    format_age,
    format_difficulty_from_bits,
    format_duration_short,
)

LAYOUT_MODE = "landscape"


def _resolve_asset(*candidates: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    for name in candidates:
        p = base / name
        if p.exists():
            return p
    return base / candidates[0]


ICON_PATH = _resolve_asset("thebcc.ico", "thebcc")
COIN_PNG_PATH = _resolve_asset("BCC.png", "BCC")
GLOBE_PATH = _resolve_asset("bitconnectPlanet.webp", "bitconnectPlanet")
SPLASH_GIF_PATH = _resolve_asset("bitconnectSplash.gif", "bitconnectSplash.webp", "bitconnectSplash")
BC1_PATH = _resolve_asset("BC1.png", "bc1.png", "BC1.jpg", "bc1.jpg")
BC2_PATH = _resolve_asset("BC2.png", "BC2.webp", "bc2.png", "BC2.jpg", "bc2.jpg")

COMPAT_SETUP_URL = "https://github.com/bitconnectcoin/bitconnectcoin/tree/master/setup"
COMPAT_HOVER_DESC = "Compatible with bitconnectCoin official releases"

SPLASH_PREVIEW_W = 510
SPLASH_PREVIEW_H = 287
SPLASH_CORNER_RADIUS = 18
SPLASH_KEY_COLOR = "#010203"
SPLASH_DURATION_MS = 10000
DESYNC_AGE_SEC = DEFAULT_DESYNC_AGE_SEC
QUIET_STRETCH_SEC = 48 * 3600
POLL_INTERVAL_MS = 1000
REPLAY_BASE_STEP_MS = 260
FORECAST_STEPS = 100

# Matte dark grey colorway matched to the splash screen and @thebcc
BG_MATTE_GREY = "#3f3f3f"
SURFACE_DARK = "#2d2d2d"
SURFACE_ELEVATED = "#363636"
SURFACE_INSET = "#232323"
BORDER_SUBTLE = "#525252"
BORDER_ETCH = "#454545"
FG_LIGHT = "#ffffff"
FG_SOFT = "#f5f6f8"
FG_MUTED = "#d4d4d8"
ORANGE_MAIN = "#f38b1c"
ORANGE_BRIGHT = "#ffa938"
FLASH_GOLD = "#fff3d6"
GREEN_OK = "#22c55e"
RED_ERR = "#ef4444"
AMBER_WARN = "#f59e0b"
SLATE_IDLE = "#94a3b8"


def _fade_amber_hex(t: float, multi_tx: bool = False) -> str:
    """Fade from bright amber/orange on the left (t=0.0) to deep dark amber on the right (t=1.0)."""
    clamped = max(0.0, min(1.0, t))
    if multi_tx:
        start_rgb = (255, 194, 92)
        end_rgb = (102, 42, 8)
    else:
        start_rgb = (255, 169, 56)
        end_rgb = (77, 30, 5)
    r = int(round(start_rgb[0] + (end_rgb[0] - start_rgb[0]) * clamped))
    g = int(round(start_rgb[1] + (end_rgb[1] - start_rgb[1]) * clamped))
    b = int(round(start_rgb[2] + (end_rgb[2] - start_rgb[2]) * clamped))
    return f"#{r:02x}{g:02x}{b:02x}"


def _clean_no_digit_run(text: str) -> str:
    """Remove slash-joined numeric chains, long raw digit runs, or huge v-prefixed numbers."""
    cleaned = re.sub(r"(?:\b\d+\s*/\s*)+(?:\b\d+\b)?", "", text)
    cleaned = re.sub(r"\bv\d{5,}\b", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b\d{6,}\b", "", cleaned)
    cleaned = re.sub(r"\s*,\s*,+", ", ", cleaned)
    cleaned = re.sub(r"\s*•\s*•\s*", " • ", cleaned)
    return cleaned.strip(" •,")


def _format_projected_difficulty(diff_val: float | None, fallback_bits: int) -> str:
    if diff_val is None or diff_val <= 0:
        return format_difficulty_from_bits(fallback_bits)
    if diff_val >= 1_000_000:
        return f"~{diff_val / 1_000_000:,.2f} million (projected)"
    if diff_val >= 1_000:
        return f"~{diff_val:,.2f} (projected)"
    if diff_val >= 0.0001:
        return f"~{diff_val:.6f} (projected)"
    return f"~{diff_val:.4e} (projected)"


class BCCMiningWidget(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.withdraw()
        self.configure(bg=BG_MATTE_GREY)
        self._is_landscape = (LAYOUT_MODE == "landscape")
        self.title("ThebCC.info - BCC Mining Time-Travel Widget")
        self._apply_icon()

        screen_w = max(760, self.winfo_screenwidth())
        screen_h = max(520, self.winfo_screenheight())
        if self._is_landscape:
            self._win_w = min(1216, screen_w - 24)
            self._compact_mode = screen_h < 720
            self._win_h = 616 if self._compact_mode else 662
            self._feed_lines = 14
        else:
            self._win_w = min(760, screen_w - 24)
            self._compact_mode = screen_h < 920
            self._win_h = 826 if self._compact_mode else 882
            self._feed_lines = 5

        self._wrap_w = max(500, self._win_w - 64)
        win_x = max(0, (screen_w - self._win_w) // 2)
        win_y = max(0, (screen_h - self._win_h) // 2)
        self.geometry(f"{self._win_w}x{self._win_h}+{win_x}+{win_y}")
        self.resizable(False, False)

        # Decode only frame 0 synchronously (< 15ms) so splash appears instantaneously
        self.motion_frames: list[ImageTk.PhotoImage] = []
        self.motion_delays_ms: list[int] = []
        self.motion_idx = 0
        self.cv_splash: tk.Canvas | None = None
        self._splash_img_id: int | None = None
        self.splash_win: tk.Toplevel | None = None
        self._splash_dismissed = False
        self._splash_mask_cache: Image.Image | None = None
        self._load_splash_first_frame()
        self._show_splash()

        # Kick off remaining splash GIF frames in background immediately while frame 0 is already displayed
        threading.Thread(target=self._load_splash_remaining_async, daemon=True).start()

        self.f_brand = tkfont.Font(family="Ubuntu", size=14, weight="bold", slant="italic", underline=False)
        self.f_badge = tkfont.Font(family="Ubuntu", size=12, weight="bold", slant="italic", underline=False)
        self.f_splash_word = tkfont.Font(family="Ubuntu", size=18, weight="bold", slant="italic", underline=False)
        self.f_sub_bi = tkfont.Font(family="Ubuntu", size=10, weight="bold", slant="italic", underline=False)
        self.f_link_bi = tkfont.Font(family="Ubuntu", size=8, weight="bold", slant="italic", underline=False)
        self.f_path = tkfont.Font(family="Ubuntu", size=8, weight="bold", slant="italic", underline=False)
        self.f_gw = tkfont.Font(family="Ubuntu", size=9, weight="bold", slant="italic", underline=False)
        self.f_key = tkfont.Font(family="Ubuntu", size=9, weight="bold", slant="italic", underline=False)
        self.f_val = tkfont.Font(family="Ubuntu", size=9, weight="bold", slant="italic", underline=False)
        self.f_sec = tkfont.Font(family="Ubuntu", size=8, weight="bold", slant="italic", underline=False)
        self.f_mono = tkfont.Font(family="Ubuntu", size=9, weight="bold", slant="italic", underline=False)

        self.reader = LiveLatestChainReader(
            blk_path=default_blk_path("bcc"),
            profile_id="bcc",
            window_size=100,
            initial_tail_kb=512,
        )
        self.busy = False
        self.has_error = False
        self.wallet_offline = False
        self.is_live_active = True
        self.is_desynced = False
        self.desync_reason = ""
        self.latest_snap: dict | None = None
        self.last_age_str = ""
        self.last_status_label = "STAKING • STEADY"
        self._top_tier_mode = "steady"
        self._top_core_on = GREEN_OK
        self._top_core_off = GREEN_OK
        self._top_halo_col = BORDER_SUBTLE
        self.last_blocks_text = ""
        self.last_proof_line_1 = ""
        self.last_proof_line_2 = ""
        self.last_proof_line_3 = ""
        self.last_proof_line_4 = ""
        self.last_proof_line_5 = ""
        self.last_proof_line_6 = ""
        self.last_proof_line_7 = ""
        self.pulse_on = True
        self._surge_flash_ticks = 0
        self._celebration_step = 0
        self._celebration_job: str | None = None
        self._card_frames: list[tk.Frame] = []
        self._card_accents: list[tk.Frame] = []
        self._highlighted_metric_keys: set[str] = set()
        self._active_event_badge: str = "MONITORING"
        self._sync_state: str = "ok"
        self._default_hover_msg = "Hover any button, badge, lamp, or block tile for details"
        self._wallet_check_cache: tuple[float, bool] = (0.0, True)

        self._initial_file_bytes: int | None = None
        self._last_file_bytes: int | None = None
        self._last_scan_clock: str = "Starting"
        self._last_active_scan_stats: dict = {}
        self._scan_count: int = 0
        self._last_event_note: str = "Waiting for initial disk check"
        self._snapshot_history: list[Path] = []
        self._history_idx: int = 0
        self._pinned_block_index: int | None = None

        n_tiers = len(DISPLAY_TIER_LABELS)
        self.tier_current_pct = [0.0] * n_tiers
        self.tier_target_pct = [0.0] * n_tiers
        self.tier_peak_pct = [0.0] * n_tiers
        self.tier_flash_level = [0.0] * n_tiers
        self.tier_velocity_pct = [0.0] * n_tiers
        self._tier_anim_job: str | None = None
        self._tier_bar_ids: list[int] = []
        self._tier_peak_ids: list[int] = []

        # Interactive 100-block replay + 10-block forward forecast state
        self._replay_active: bool = False
        self._replay_paused: bool = False
        self._replay_speed_mult: int = 1
        self._replay_include_forecast: bool = True
        self._replay_forecast_step: int = 0
        self._replay_job: str | None = None
        self._replay_blocks: list[dict] = []
        self._replay_idx: int = 0

        self._tape_blocks: list[dict] = []
        self._tape_rects: list[tuple[int, int, int, int, int, dict]] = []
        self._tape_flash_count = 0

        self.globe_frames: list[ImageTk.PhotoImage] = []
        self.globe_idx = 0
        self._load_globe_frames()

        self._register_snapshot_path(self.reader.path)
        self._build_ui()
        self._bind_shortcuts()
        self.update_idletasks()
        self.after(60, lambda: self.trigger_poll(force_tail_jump=True, allow_when_offline=True))
        self.after(70, self._splash_anim_loop)
        self.after(SPLASH_DURATION_MS, self._finish_splash)
        self.after(POLL_INTERVAL_MS, self._auto_poll_loop)
        self.after(1000, self._live_tick_loop)
        self.after(110, self._globe_anim_loop)

    def _bind_shortcuts(self) -> None:
        self.bind("<r>", lambda _e: self._toggle_replay())
        self.bind("<R>", lambda _e: self._toggle_replay())
        self.bind("<space>", lambda _e: self._toggle_replay())
        self.bind("<p>", lambda _e: self._toggle_replay_pause())
        self.bind("<P>", lambda _e: self._toggle_replay_pause())
        self.bind("<f>", lambda _e: self._jump_to_forecast())
        self.bind("<F>", lambda _e: self._jump_to_forecast())
        self.bind("<Key-1>", lambda _e: self._set_replay_speed(1))
        self.bind("<Key-2>", lambda _e: self._set_replay_speed(2))
        self.bind("<Key-4>", lambda _e: self._set_replay_speed(4))
        self.bind("<Left>", lambda _e: self._step_replay_delta(-1))
        self.bind("<Right>", lambda _e: self._step_replay_delta(1))
        self.bind("<F5>", lambda _e: self.trigger_poll(force_tail_jump=True, allow_when_offline=True))
        self.bind("<u>", lambda _e: self.trigger_poll(force_tail_jump=False, allow_when_offline=True))
        self.bind("<U>", lambda _e: self.trigger_poll(force_tail_jump=False, allow_when_offline=True))
        self.bind("<Escape>", self._on_escape_key)

    def _on_escape_key(self, _event: tk.Event) -> None:
        if self._replay_active:
            self._stop_replay(restore_live=True)
            return
        if self._pinned_block_index is not None:
            self._pinned_block_index = None
            self._render_block_tape()
            self.tape_info_var.set(
                "Hover or click a blockstream tile to inspect transactions, staker ID, and hash bits"
            )

    def _is_bcc_wallet_running(self) -> bool:
        """Detect if bitconnect-qt / bitconnectd is running (cached 5s, runs on worker thread)."""
        now = time.monotonic()
        cached_ts, cached_val = self._wallet_check_cache
        if (now - cached_ts) < 5.0:
            return cached_val

        running = False
        try:
            data_dir = Path(self.reader.path).parent
            lock_file = data_dir / ".lock"
            if os.name == "nt":
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                out = subprocess.check_output(
                    ["tasklist", "/NH"],
                    startupinfo=startupinfo,
                    stderr=subprocess.DEVNULL,
                    timeout=1.5,
                ).decode("utf-8", errors="ignore").lower()
                if "bitconnect" in out:
                    running = True
            else:
                out = subprocess.check_output(
                    ["ps", "-A", "-o", "comm="],
                    stderr=subprocess.DEVNULL,
                    timeout=1.5,
                ).decode("utf-8", errors="ignore").lower()
                if "bitconnect" in out:
                    running = True

            if not running and lock_file.exists():
                try:
                    with lock_file.open("a"):
                        pass
                except OSError:
                    running = True
        except Exception:
            running = Path(self.reader.path).exists()

        self._wallet_check_cache = (now, running)
        return running

    def _set_hover_hint(self, hint_text: str | None) -> None:
        if hint_text:
            self.lbl_hover_bar.config(text=hint_text, fg=FLASH_GOLD)
        else:
            self.lbl_hover_bar.config(text=self._default_hover_msg, fg=FG_MUTED)

    def _set_link_hover(self, target_url: str | None, custom_label: str | None = None) -> None:
        if target_url:
            if custom_label:
                self._set_hover_hint(f"{custom_label} — {target_url}")
            else:
                self._set_hover_hint(f"Opens: {target_url}")
        else:
            self._set_hover_hint(None)

    def _bind_action_hover(self, widget: tk.Widget, description: str) -> None:
        widget.bind("<Enter>", lambda _e, desc=description: self._set_hover_hint(desc))
        widget.bind("<Leave>", lambda _e: self._set_hover_hint(None))

    def _bind_link_hover(self, widget: tk.Widget, url: str, custom_label: str | None = None) -> None:
        widget.bind("<Enter>", lambda _e, target=url, lbl=custom_label: self._set_link_hover(target, lbl))
        widget.bind("<Leave>", lambda _e: self._set_hover_hint(None))
        widget.bind("<Button-1>", lambda _e, target=url: webbrowser.open(target))

    def _register_snapshot_path(self, p: Path) -> None:
        resolved = Path(p)
        if resolved not in self._snapshot_history:
            self._snapshot_history.append(resolved)
        self._history_idx = self._snapshot_history.index(resolved)

    def _cycle_snapshot_history(self) -> None:
        self._stop_replay(restore_live=False)
        if len(self._snapshot_history) <= 1:
            self._choose_file()
            return
        self._history_idx = (self._history_idx + 1) % len(self._snapshot_history)
        target = self._snapshot_history[self._history_idx]
        self._initial_file_bytes = None
        self._last_file_bytes = None
        self._last_active_scan_stats = {}
        self._pinned_block_index = None
        self.reader.set_path(target, persist=False)
        self._set_event_note(f"Switched snapshot to {target.name}")
        self.trigger_poll(force_tail_jump=True, allow_when_offline=True)

    def _set_event_note(self, entry: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self._last_event_note = f"{stamp} {entry}"

    def _format_tape_summary(self, b: dict, pinned: bool = False) -> str:
        prefix = "Pinned • " if pinned else ""
        if b.get("is_forecast"):
            kind = "FORECAST PoS"
        else:
            kind = "STAKED" if b.get("stake_block") else "MINED"
        txs = b.get("tx_count", 1)
        utxos = b.get("utxo_count", 0)
        val_out = b.get("value_out_fmt", "0.0000")
        if b.get("is_forecast"):
            live_age = b.get("age", "projected")
        else:
            live_age = format_age(time.time() - float(b["ts"])) if b.get("ts") else b.get("age", "just now")
        after_txt = b.get("interval_fmt", "Steady")
        staker_id = str(b.get("staker_id") or "").strip()
        z_bits = int(b.get("zero_bits", 0) or 0)
        flurry_tag = str(b.get("flurry_tag", "")).strip()

        extras: list[str] = []
        if staker_id:
            extras.append(f"staker #{staker_id}")
        if z_bits >= 24:
            extras.append(f"{z_bits} zero bits")
        if flurry_tag:
            extras.append(flurry_tag)
        extra_str = f" • {' • '.join(extras)}" if extras else ""

        return (
            f"{prefix}{kind} • {live_age} • {txs} transactions • {utxos} outputs • "
            f"{val_out} BCC • after {after_txt}{extra_str}"
        )

    def _format_feed_row(self, b: dict) -> str:
        if b.get("is_forecast"):
            kind = "FORECAST"
        else:
            kind = "STAKED  " if b.get("stake_block") else "MINED   "
        if self._is_landscape:
            val_out = b.get("value_out_fmt", "0.0000")
            p_bytes = int(b.get("payload_bytes", 0) or 0)
            z_bits = int(b.get("zero_bits", 0) or 0)
            staker_id = str(b.get("staker_id") or "").strip()
            tag = f"#{staker_id}" if staker_id else f"{int(b.get('tx_count', 1) or 1)}tx"
            return (
                f"{kind} {b['age']:<18} after {b['interval_fmt']:<15} "
                f"{val_out:>9} BCC {p_bytes:>3}B {z_bits}z {tag}"
            )
        return f"{kind}  {b['age']:<30}  after {b['interval_fmt']}"

    def _format_block_bounds_line(self, blocks: list[dict]) -> str:
        sizes = [int(b.get("payload_bytes", 0) or 0) for b in blocks if int(b.get("payload_bytes", 0) or 0) > 0]
        if not sizes:
            return "Block size range ready"
        tot_kb = sum(sizes) / 1024.0
        return f"Block size range: {min(sizes):,} to {max(sizes):,} bytes ({tot_kb:,.1f} kilobytes total)"

    def _format_latest_block_proof_line(self, b: dict | None) -> str:
        if not b:
            return "Latest block wire telemetry ready"
        if b.get("is_forecast"):
            kind = "PROJECTED PoS"
        else:
            kind = "STAKED" if b.get("stake_block") else "MINED"
        txs = int(b.get("tx_count", 1) or 1)
        utxos = int(b.get("utxo_count", 0) or 0)
        val_out = b.get("value_out_fmt", "0.0000")
        p_bytes = int(b.get("payload_bytes", 0) or 0)
        staker_id = str(b.get("staker_id") or "").strip()
        z_bits = int(b.get("zero_bits", 0) or 0)
        tx_word = "transaction" if txs == 1 else "transactions"
        out_word = "output" if utxos == 1 else "outputs"
        z_word = "zero bit" if z_bits == 1 else "zero bits"
        staker_part = f" • staker #{staker_id}" if staker_id else ""
        z_part = f" • {z_bits} {z_word}" if z_bits > 0 else ""
        return f"Latest: {kind} • {p_bytes:,} bytes • {txs} {tx_word} • {utxos} {out_word} • {val_out} BCC{staker_part}{z_part}"

    def _compute_pace_outlook_str(self, snap: dict, age_s: float) -> str:
        win_bcc = float(str(snap.get("window_issued_bcc") or "0").replace(" BCC", "").replace(",", "") or 0.0)
        tot_u = int(snap.get("total_utxos", 0) or 0)
        avg_u_bcc = (win_bcc / tot_u) if tot_u > 0 else 0.0

        intervals = [
            float(b["interval_sec"])
            for b in (snap.get("window_blocks") or [])[1:]
            if b.get("interval_sec") is not None and 0 <= float(b["interval_sec"]) < 365 * 24 * 3600
        ]
        med_s = statistics.median(intervals) if intervals else float(snap.get("avg_interval_sec", 0.0) or 0.0)
        if med_s > 0:
            rem_s = med_s - age_s
            if rem_s >= 5.0:
                eta_part = f"next est. in ~{format_duration_short(rem_s)}"
            elif rem_s >= -15.0:
                eta_part = "next block due now (median pace)"
            else:
                eta_part = f"+{format_duration_short(abs(rem_s))} over median"
        else:
            eta_part = "awaiting cadence baseline"
        return f"~{avg_u_bcc:,.2f} BCC per output • {eta_part}"

    def _sync_live_ages_and_pace(self, now_ts: float) -> None:
        """Keep Newest Block, the STAKED/MINED feed, pinned tape tooltip, and pace aligned to the exact second."""
        if not self.latest_snap or not self.latest_snap.get("last_block_ts") or self._replay_active:
            return
        last_ts = float(self.latest_snap["last_block_ts"])
        age_s = max(0.0, now_ts - last_ts)
        live_age = format_age(age_s)
        updated = f"{live_age} • {self.latest_snap['last_block_local']}"
        if updated != self.last_age_str:
            self.last_age_str = updated
            self.metric_vars["age"].set(updated)

            for b in self.latest_snap.get("latest_blocks", []):
                if b.get("ts"):
                    b["age"] = format_age(now_ts - float(b["ts"]))
            blocks_text = "\n".join(
                self._format_feed_row(b)
                for b in self.latest_snap.get("latest_blocks", [])[: self._feed_lines]
            )
            if blocks_text != self.last_blocks_text:
                self.last_blocks_text = blocks_text
                self.txt_blocks.config(state="normal")
                self.txt_blocks.delete("1.0", "end")
                self.txt_blocks.insert("1.0", blocks_text)
                self.txt_blocks.config(state="disabled")

            if self._pinned_block_index is not None and 0 <= self._pinned_block_index < len(self._tape_blocks):
                self.tape_info_var.set(
                    self._format_tape_summary(self._tape_blocks[self._pinned_block_index], pinned=True)
                )

            if self._is_landscape and "outlook" in self.metric_vars:
                self.metric_vars["outlook"].set(self._compute_pace_outlook_str(self.latest_snap, age_s))

        avg_after = self.latest_snap.get("avg_interval_fmt") or "Steady"
        if age_s >= QUIET_STRETCH_SEC:
            self.metric_vars["continuity"].set(
                f"Quiet stretch {format_duration_short(age_s)} • history intact • average after {avg_after}"
            )
        else:
            win_cnt = int(self.latest_snap.get("window_blocks_count", 0) or 0)
            first_ts = self.latest_snap.get("first_block_ts")
            if win_cnt > 1 and first_ts is not None:
                eff_span = max(last_ts - float(first_ts), now_ts - float(first_ts))
                if eff_span >= 60.0:
                    eff_bph = (win_cnt / eff_span) * 3600.0
                    self.metric_vars["continuity"].set(
                        f"~{eff_bph:.1f} per hour • average after {avg_after}"
                    )

    def _apply_icon(self) -> None:
        if COIN_PNG_PATH.exists():
            try:
                im = Image.open(COIN_PNG_PATH).convert("RGBA").resize((48, 48), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(im)
                self.iconphoto(True, photo)
                self._win_icon = photo
            except Exception:
                pass
        if ICON_PATH.exists():
            try:
                self.iconbitmap(str(ICON_PATH))
            except Exception:
                pass

    def _load_coin_logo(self, size: int = 42, asset_path: Path | None = None) -> ImageTk.PhotoImage | None:
        target = asset_path if asset_path is not None else COIN_PNG_PATH
        if not target.exists():
            return None
        try:
            with Image.open(target) as im:
                rgba = im.convert("RGBA")
                ratio = min(size / max(1, rgba.width), size / max(1, rgba.height))
                tw = max(1, int(round(rgba.width * ratio)))
                th = max(1, int(round(rgba.height * ratio)))
                resized = rgba.resize((tw, th), Image.Resampling.LANCZOS)
                canvas_im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                canvas_im.alpha_composite(resized, ((size - tw) // 2, (size - th) // 2))
                return ImageTk.PhotoImage(canvas_im)
        except Exception:
            return None

    def _load_circular_badge(self, asset_path: Path, size: int = 16) -> ImageTk.PhotoImage | None:
        """Load BC1/BC2 emblem and apply a clean circular alpha mask so JPEG corners never show."""
        target = asset_path if asset_path.exists() else COIN_PNG_PATH
        if not target.exists():
            return None
        try:
            with Image.open(target) as im:
                rgba = im.convert("RGBA")
                side = min(rgba.width, rgba.height)
                left = (rgba.width - side) // 2
                top = (rgba.height - side) // 2
                cropped = rgba.crop((left, top, left + side, top + side))
                hi = size * 4
                resized = cropped.resize((hi, hi), Image.Resampling.LANCZOS)
                mask = Image.new("L", (hi, hi), 0)
                draw = ImageDraw.Draw(mask)
                draw.ellipse((1, 1, hi - 2, hi - 2), fill=255)
                masked = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
                masked.paste(resized, (0, 0), mask)
                final_im = masked.resize((size, size), Image.Resampling.LANCZOS)
                return ImageTk.PhotoImage(final_im)
        except Exception:
            return None

    def _fit_square_icon(self, im: Image.Image, box_size: int = 22) -> ImageTk.PhotoImage:
        rgba = im.convert("RGBA")
        ratio = min(box_size / max(1, rgba.width), box_size / max(1, rgba.height))
        tw = max(1, int(round(rgba.width * ratio)))
        th = max(1, int(round(rgba.height * ratio)))
        resized = rgba.resize((tw, th), Image.Resampling.LANCZOS)
        canvas_im = Image.new("RGBA", (box_size, box_size), (0, 0, 0, 0))
        canvas_im.alpha_composite(resized, ((box_size - tw) // 2, (box_size - th) // 2))
        return ImageTk.PhotoImage(canvas_im)

    def _load_globe_frames(self) -> None:
        if not GLOBE_PATH.exists():
            return
        try:
            with Image.open(GLOBE_PATH) as im:
                raw_frames = [frame.convert("RGBA") for frame in ImageSequence.Iterator(im)]
            if len(raw_frames) > 1:
                self.globe_frames = [self._fit_square_icon(f, 22) for f in raw_frames]
            elif len(raw_frames) == 1:
                base = raw_frames[0]
                self.globe_frames = [
                    self._fit_square_icon(base.rotate(angle, resample=Image.Resampling.BICUBIC), 22)
                    for angle in range(0, 360, 15)
                ]
        except Exception:
            self.globe_frames = []

    def _prepare_splash_pil_image(self, im: Image.Image) -> Image.Image:
        """Render a single splash frame to a rounded-corner orange-framed PIL image with zero edge bleed."""
        rgba = im.convert("RGBA")
        ratio = max(
            SPLASH_PREVIEW_W / max(1, rgba.width),
            SPLASH_PREVIEW_H / max(1, rgba.height),
        )
        target_w = max(1, int(round(rgba.width * ratio)))
        target_h = max(1, int(round(rgba.height * ratio)))
        resized = rgba.resize((target_w, target_h), Image.Resampling.BILINEAR)
        left = max(0, (target_w - SPLASH_PREVIEW_W) // 2)
        top = max(0, (target_h - SPLASH_PREVIEW_H) // 2)
        cropped = resized.crop((left, top, left + SPLASH_PREVIEW_W, top + SPLASH_PREVIEW_H))

        if self._splash_mask_cache is None:
            mask = Image.new("L", (SPLASH_PREVIEW_W, SPLASH_PREVIEW_H), 0)
            ImageDraw.Draw(mask).rounded_rectangle(
                (2, 2, SPLASH_PREVIEW_W - 3, SPLASH_PREVIEW_H - 3),
                radius=SPLASH_CORNER_RADIUS,
                fill=255,
            )
            self._splash_mask_cache = mask

        base_bg = Image.new("RGBA", (SPLASH_PREVIEW_W, SPLASH_PREVIEW_H), SPLASH_KEY_COLOR)
        base_bg.paste(cropped, (0, 0), self._splash_mask_cache)
        ImageDraw.Draw(base_bg).rounded_rectangle(
            (2, 2, SPLASH_PREVIEW_W - 3, SPLASH_PREVIEW_H - 3),
            radius=SPLASH_CORNER_RADIUS,
            outline=ORANGE_MAIN,
            width=3,
        )
        return base_bg

    def _load_splash_first_frame(self) -> None:
        if not SPLASH_GIF_PATH.exists():
            return
        try:
            with Image.open(SPLASH_GIF_PATH) as im:
                dur = int(im.info.get("duration", 70) or 70)
                dur = max(30, min(300, dur))
                pil_first = self._prepare_splash_pil_image(im)
                self.motion_frames.append(ImageTk.PhotoImage(pil_first))
                self.motion_delays_ms.append(dur)
        except Exception:
            self.motion_frames = []
            self.motion_delays_ms = []

    def _load_splash_remaining_async(self) -> None:
        """Decode frames 1..N on a background thread and upload PhotoImages on the main thread."""
        if self._splash_dismissed or not SPLASH_GIF_PATH.exists():
            return
        try:
            with Image.open(SPLASH_GIF_PATH) as im:
                if not getattr(im, "is_animated", False) or getattr(im, "n_frames", 1) <= 1:
                    return
                for idx, frame in enumerate(ImageSequence.Iterator(im)):
                    if idx == 0:
                        continue
                    if self._splash_dismissed:
                        return
                    dur = int(frame.info.get("duration", 70) or 70)
                    dur = max(30, min(300, dur))
                    pil_frame = self._prepare_splash_pil_image(frame)
                    self.after(0, lambda pf=pil_frame, d=dur: self._append_splash_frame(pf, d))
        except Exception:
            pass

    def _append_splash_frame(self, pil_frame: Image.Image, delay_ms: int) -> None:
        if self._splash_dismissed:
            return
        try:
            self.motion_frames.append(ImageTk.PhotoImage(pil_frame))
            self.motion_delays_ms.append(delay_ms)
        except Exception:
            pass

    def _make_bitconnectcoin_lockup(
        self,
        parent: tk.Widget,
        font: tkfont.Font,
        bg: str = BG_MATTE_GREY,
        prefix: str = "",
        suffix: str = "",
        prefix_fg: str = FG_LIGHT,
        suffix_fg: str = FG_LIGHT,
        bitconnect_fg: str = FG_LIGHT,
        coin_fg: str = ORANGE_BRIGHT,
        url: str | None = None,
    ) -> tk.Frame:
        """Render 'bitconnectCoin' as a flush two-tone wordmark: white 'bitconnect' + orange-amber 'Coin'."""
        holder = tk.Frame(parent, bg=bg)
        if url:
            holder.configure(cursor="hand2")

        seg_labels: list[tk.Label] = []

        def _add_seg(
            text: str,
            fg: str,
            inner_padx: int = 0,
            outer_padx: tuple[int, int] = (0, 0),
        ) -> None:
            if not text:
                return
            lbl = tk.Label(
                holder,
                text=text,
                bg=bg,
                fg=fg,
                font=font,
                padx=inner_padx,
                pady=0,
                borderwidth=0,
                highlightthickness=0,
            )
            lbl.pack(side="left", padx=outer_padx, pady=0)
            seg_labels.append(lbl)

        _add_seg(prefix, prefix_fg, inner_padx=0, outer_padx=(0, 3 if prefix else 0))
        _add_seg("bitconnect", bitconnect_fg, inner_padx=0, outer_padx=(0, 0))
        _add_seg("Coin", coin_fg, inner_padx=0, outer_padx=(0, 3 if suffix else 0))
        _add_seg(suffix, suffix_fg, inner_padx=0, outer_padx=(0, 0))

        if url:
            for item in seg_labels:
                item.configure(cursor="hand2")
                self._bind_link_hover(item, url)

        return holder

    def _show_splash(self) -> None:
        if self._splash_dismissed or self.splash_win is not None:
            return
        splash = tk.Toplevel(self)
        splash.withdraw()
        splash.overrideredirect(True)
        splash.configure(bg=SPLASH_KEY_COLOR)
        splash.attributes("-topmost", True)
        try:
            splash.wm_attributes("-transparentcolor", SPLASH_KEY_COLOR)
        except Exception:
            splash.configure(bg=BG_MATTE_GREY)

        screen_w = max(760, splash.winfo_screenwidth())
        screen_h = max(520, splash.winfo_screenheight())
        w = SPLASH_PREVIEW_W
        h = SPLASH_PREVIEW_H
        sx = max(0, (screen_w - w) // 2)
        sy = max(0, (screen_h - h) // 2)
        splash.geometry(f"{w}x{h}+{sx}+{sy}")

        cv = tk.Canvas(
            splash,
            width=w,
            height=h,
            bg=SPLASH_KEY_COLOR,
            highlightthickness=0,
            borderwidth=0,
        )
        cv.pack(fill="both", expand=True)
        first_frame = self.motion_frames[0] if self.motion_frames else None
        if first_frame is not None:
            self._splash_img_id = cv.create_image(0, 0, image=first_frame, anchor="nw")
        self.cv_splash = cv

        self.splash_win = splash
        splash.update_idletasks()
        splash.deiconify()
        splash.lift()
        splash.update()

    def _splash_anim_loop(self) -> None:
        if self._splash_dismissed:
            return
        if self.motion_frames and self.cv_splash is not None and self._splash_img_id is not None:
            try:
                if self.motion_idx >= len(self.motion_frames):
                    self.motion_idx = 0
                frame_img = self.motion_frames[self.motion_idx]
                self.cv_splash.itemconfigure(self._splash_img_id, image=frame_img)
                delay = (
                    self.motion_delays_ms[self.motion_idx]
                    if self.motion_idx < len(self.motion_delays_ms)
                    else 70
                )
                if len(self.motion_frames) > 1:
                    self.motion_idx = (self.motion_idx + 1) % len(self.motion_frames)
                self.after(delay, self._splash_anim_loop)
                return
            except Exception:
                self.cv_splash = None
        self.after(80, self._splash_anim_loop)

    def _finish_splash(self) -> None:
        if self._splash_dismissed:
            return
        self._splash_dismissed = True
        self.cv_splash = None
        self._splash_img_id = None
        screen_w = max(760, self.winfo_screenwidth())
        screen_h = max(520, self.winfo_screenheight())
        win_x = max(0, (screen_w - self._win_w) // 2)
        win_y = max(0, (screen_h - self._win_h) // 2)
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass
        self.geometry(f"{self._win_w}x{self._win_h}+{win_x}+{win_y}")
        self.deiconify()
        self.update_idletasks()
        self.update()
        self.after(45, self._reveal_after_dwm_paint)

    def _reveal_after_dwm_paint(self) -> None:
        try:
            self.attributes("-alpha", 1.0)
        except Exception:
            pass
        self.lift()
        self.focus_force()
        if self.splash_win is not None:
            try:
                self.splash_win.destroy()
            except Exception:
                pass
            self.splash_win = None
        self.motion_frames.clear()
        self.motion_delays_ms.clear()
        self._splash_mask_cache = None

    def _make_textured_card(self, parent: tk.Widget, pady_inner: int) -> tk.Frame:
        card = tk.Frame(
            parent,
            bg=SURFACE_DARK,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            padx=14 if self._is_landscape else 12,
            pady=pady_inner,
        )
        accent_strip = tk.Frame(card, bg=BORDER_ETCH, height=1)
        accent_strip.pack(fill="x", pady=(0, 3))
        self._card_frames.append(card)
        self._card_accents.append(accent_strip)
        return card

    def _build_rounded_compat_pill(self, parent: tk.Widget) -> tk.Canvas:
        """Draw a smooth rounded-corner orange-bordered Compatible With pill with BC1 & BC2 icons."""
        pill_w = 212
        pill_h = 26
        r = 9
        cv = tk.Canvas(
            parent,
            width=pill_w,
            height=pill_h,
            bg=BG_MATTE_GREY,
            highlightthickness=0,
            cursor="hand2",
        )

        pts = [
            r, 1,
            pill_w - r, 1,
            pill_w - 1, 1,
            pill_w - 1, r,
            pill_w - 1, pill_h - r,
            pill_w - 1, pill_h - 1,
            pill_w - r, pill_h - 1,
            r, pill_h - 1,
            1, pill_h - 1,
            1, pill_h - r,
            1, r,
            1, 1,
        ]
        border_id = cv.create_polygon(
            pts,
            smooth=True,
            fill=SURFACE_ELEVATED,
            outline=ORANGE_MAIN,
            width=1.6,
        )

        cv.create_text(
            11,
            pill_h // 2,
            text="Compatible With",
            fill=FG_MUTED,
            font=self.f_path,
            anchor="w",
        )

        self._compat_icons: list[ImageTk.PhotoImage] = []
        x_pos = 109
        for badge_path in (BC1_PATH, BC2_PATH):
            badge_img = self._load_circular_badge(badge_path, size=15)
            if badge_img is not None:
                self._compat_icons.append(badge_img)
                cv.create_image(x_pos, pill_h // 2, image=badge_img, anchor="w")
                x_pos += 18
            cv.create_text(
                x_pos,
                pill_h // 2,
                text="BCC",
                fill=ORANGE_BRIGHT,
                font=self.f_sec,
                anchor="w",
            )
            x_pos += 30

        def _on_enter(_e: tk.Event) -> None:
            cv.itemconfigure(border_id, outline=ORANGE_BRIGHT, fill="#3d3d3d")
            self._set_link_hover(COMPAT_SETUP_URL, custom_label=COMPAT_HOVER_DESC)

        def _on_leave(_e: tk.Event) -> None:
            cv.itemconfigure(border_id, outline=ORANGE_MAIN, fill=SURFACE_ELEVATED)
            self._set_hover_hint(None)

        cv.bind("<Enter>", _on_enter)
        cv.bind("<Leave>", _on_leave)
        cv.bind("<Button-1>", lambda _e: webbrowser.open(COMPAT_SETUP_URL))
        return cv

    def _build_ui(self) -> None:
        pad_y_outer = 8 if self._is_landscape else (4 if self._compact_mode else 6)
        pad_x_outer = 20 if self._is_landscape else 14
        pad_y_card = 4 if self._is_landscape else (3 if self._compact_mode else 4)
        outer = tk.Frame(
            self,
            bg=BG_MATTE_GREY,
            highlightbackground=ORANGE_MAIN,
            highlightthickness=2,
            padx=pad_x_outer,
            pady=pad_y_outer,
        )
        outer.pack(fill="both", expand=True)

        # Pack bottom control bar first so all 6 controls distribute evenly across the full width.
        ctrl = tk.Frame(outer, bg=BG_MATTE_GREY)
        ctrl.pack(side="bottom", fill="x", pady=(6 if self._is_landscape else 4, 0))

        btn_style = {
            "relief": "flat",
            "font": self.f_sec,
            "padx": 11,
            "pady": 4,
            "cursor": "hand2",
            "borderwidth": 0,
            "highlightthickness": 1,
        }
        btn_update = tk.Button(
            ctrl,
            text="Update Now",
            bg=ORANGE_MAIN,
            fg=SURFACE_DARK,
            activebackground=ORANGE_BRIGHT,
            highlightbackground=ORANGE_BRIGHT,
            command=lambda: self.trigger_poll(force_tail_jump=False, allow_when_offline=True),
            **btn_style,
        )
        btn_update.pack(side="left", expand=True, fill="x", padx=(0, 8))
        self._bind_action_hover(btn_update, "Read any new blocks appended since the last scan (Shortcut: U)")

        btn_recheck = tk.Button(
            ctrl,
            text="Recheck Now",
            bg=SURFACE_ELEVATED,
            fg=FG_SOFT,
            activebackground=BORDER_SUBTLE,
            highlightbackground=BORDER_SUBTLE,
            command=lambda: self.trigger_poll(force_tail_jump=True, allow_when_offline=True),
            **btn_style,
        )
        btn_recheck.pack(side="left", expand=True, fill="x", padx=(0, 8))
        self._bind_action_hover(btn_recheck, "Re-read the latest 100 blocks fresh from disk (Shortcut: F5)")

        btn_choose = tk.Button(
            ctrl,
            text="Choose Data File",
            bg=SURFACE_ELEVATED,
            fg=FG_SOFT,
            activebackground=BORDER_SUBTLE,
            highlightbackground=BORDER_SUBTLE,
            command=self._choose_file,
            **btn_style,
        )
        btn_choose.pack(side="left", expand=True, fill="x", padx=(0, 8))
        self._bind_action_hover(btn_choose, "Browse for a local blk0001.dat blockchain data file")

        self.btn_snapshots = tk.Button(
            ctrl,
            text="Snapshots",
            bg=SURFACE_ELEVATED,
            fg=FG_MUTED,
            activebackground=BORDER_SUBTLE,
            highlightbackground=BORDER_SUBTLE,
            command=self._cycle_snapshot_history,
            **btn_style,
        )
        self.btn_snapshots.pack(side="left", expand=True, fill="x", padx=(0, 10))
        self._bind_action_hover(self.btn_snapshots, "Switch between loaded blockchain snapshot files")

        compat_pill = self._build_rounded_compat_pill(ctrl)
        compat_pill.pack(side="left", padx=(0, 10))

        sync_box = tk.Frame(ctrl, bg=BG_MATTE_GREY, cursor="hand2")
        sync_box.pack(side="left")
        sync_box.bind("<Enter>", self._on_sync_group_hover)
        sync_box.bind("<Leave>", lambda _e: self._set_hover_hint(None))

        self.lbl_status = tk.Label(
            sync_box, text="Synced", bg=BG_MATTE_GREY, fg=FG_MUTED, font=self.f_path, cursor="hand2"
        )
        self.lbl_status.pack(side="left", padx=(0, 5))
        self.lbl_status.bind("<Enter>", self._on_sync_group_hover)
        self.lbl_status.bind("<Leave>", lambda _e: self._set_hover_hint(None))

        self.lbl_globe = tk.Label(
            sync_box,
            text="🌍",
            bg=BG_MATTE_GREY,
            fg=GREEN_OK,
            font=self.f_badge,
            width=22,
            height=22,
            cursor="hand2",
        )
        self.lbl_globe.pack(side="left")
        if self.globe_frames:
            self.lbl_globe.config(image=self.globe_frames[0], text="")
        self.lbl_globe.bind("<Enter>", self._on_sync_group_hover)
        self.lbl_globe.bind("<Leave>", lambda _e: self._set_hover_hint(None))

        header = tk.Frame(outer, bg=BG_MATTE_GREY, pady=1 if self._is_landscape else 2)
        header.pack(fill="x", pady=(0, 2))

        coin_img = self._load_coin_logo(32 if self._is_landscape else 34)
        if coin_img is not None:
            lbl_logo = tk.Label(header, image=coin_img, bg=BG_MATTE_GREY)
            lbl_logo.image = coin_img
            lbl_logo.pack(side="left", padx=(0, 10))

        lbl_site = tk.Label(
            header,
            text="ThebCC.info - BCC Mining Time-Travel Widget",
            bg=BG_MATTE_GREY,
            fg=ORANGE_BRIGHT,
            font=self.f_brand,
            cursor="hand2",
        )
        lbl_site.pack(side="left")
        self._bind_link_hover(lbl_site, "https://github.com/ThebCC/ThebCC.info")

        if self._is_landscape:
            self._make_bitconnectcoin_lockup(
                header,
                font=self.f_link_bi,
                bg=BG_MATTE_GREY,
                prefix="Click Here To Join The",
                suffix="Community At ThebCC.app",
                prefix_fg=FG_MUTED,
                suffix_fg=FG_LIGHT,
                url="https://thebcc.app",
            ).pack(side="right")

        gw_row = tk.Frame(outer, bg=BG_MATTE_GREY)
        gw_row.pack(fill="x", pady=(1, 2 if self._is_landscape else 1))

        self._make_bitconnectcoin_lockup(
            gw_row,
            font=self.f_gw,
            bg=BG_MATTE_GREY,
            prefix="BCC Staking On The",
            suffix="Blockchain Is:",
        ).pack(side="left")

        status_group = tk.Frame(gw_row, bg=BG_MATTE_GREY)
        status_group.pack(side="left", padx=(8, 0))

        self.lbl_top_left = tk.Label(
            status_group, text="STAKING", bg=BG_MATTE_GREY, fg=GREEN_OK, font=self.f_gw
        )
        self.lbl_top_left.pack(side="left")

        self.cv_top_lamp = tk.Canvas(
            status_group,
            width=20,
            height=20,
            bg=BG_MATTE_GREY,
            highlightthickness=0,
            cursor="hand2",
        )
        self.cv_top_lamp.pack(side="left", padx=(6, 6))
        self._top_lamp_halo = self.cv_top_lamp.create_oval(2, 2, 18, 18, outline=GREEN_OK, width=1)
        self._top_lamp_core = self.cv_top_lamp.create_oval(5, 5, 15, 15, fill=GREEN_OK, outline="")
        self.cv_top_lamp.bind("<Enter>", self._on_top_lamp_hover)
        self.cv_top_lamp.bind("<Leave>", lambda _e: self._set_hover_hint(None))

        self.lbl_top_right = tk.Label(
            status_group, text="STEADY", bg=BG_MATTE_GREY, fg=GREEN_OK, font=self.f_gw
        )
        self.lbl_top_right.pack(side="left")

        if self._is_landscape:
            self.lbl_hover_bar = tk.Label(
                gw_row,
                text=self._default_hover_msg,
                bg=BG_MATTE_GREY,
                fg=FG_MUTED,
                font=self.f_path,
                anchor="e",
            )
            self.lbl_hover_bar.pack(side="right", fill="x", expand=True, padx=(16, 0))
        else:
            join_row = tk.Frame(outer, bg=BG_MATTE_GREY)
            join_row.pack(fill="x", pady=(0, 2))
            self._make_bitconnectcoin_lockup(
                join_row,
                font=self.f_link_bi,
                bg=BG_MATTE_GREY,
                prefix="Click Here To Join The",
                suffix="Community At ThebCC.app",
                prefix_fg=FG_MUTED,
                suffix_fg=FG_LIGHT,
                url="https://thebcc.app",
            ).pack(side="left")

            self.lbl_hover_bar = tk.Label(
                outer,
                text=self._default_hover_msg,
                bg=BG_MATTE_GREY,
                fg=FG_MUTED,
                font=self.f_path,
                anchor="w",
            )
            self.lbl_hover_bar.pack(fill="x", pady=(0, pad_y_card))

        self._card_frames = []
        self._card_accents = []

        if self._is_landscape:
            body = tk.Frame(outer, bg=BG_MATTE_GREY)
            body.pack(fill="both", expand=True, pady=(4, 0))
            body.columnconfigure(0, weight=1, uniform="cols")
            body.columnconfigure(1, weight=1, uniform="cols")
            body.rowconfigure(0, weight=1)

            left_col = tk.Frame(body, bg=BG_MATTE_GREY)
            left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 9))

            right_col = tk.Frame(body, bg=BG_MATTE_GREY)
            right_col.grid(row=0, column=1, sticky="nsew", padx=(9, 0))

            metrics_parent = left_col
            proof_parent = left_col
            tiers_parent = right_col
            feed_parent = right_col
        else:
            metrics_parent = outer
            tiers_parent = outer
            feed_parent = outer
            proof_parent = outer

        # --- Card 1: Core Chain Telemetry (14 non-duplicated rows on Widescreen, 10 on Portrait) ---
        card = self._make_textured_card(metrics_parent, pad_y_card)
        card.pack(fill="x", pady=(0, 8 if self._is_landscape else pad_y_card))

        self.metric_vars: dict[str, tk.StringVar] = {}
        self.metric_val_labels: dict[str, tk.Label] = {}
        rows = [
            ("age", "Newest Block"),
            ("continuity", "Chain Continuity and Pace"),
            ("gaps", "Block Gap Range"),
            ("density", "Output Density" if self._is_landscape else "Transaction and Output Density"),
            ("issuance", "Windowed Output Volume"),
            ("diff", "Network Target Difficulty"),
            ("avg_txs", "Transactions per Block"),
            ("pos_share", "Proof of Stake Share"),
            ("largest_out", "Largest Transaction Output"),
            ("smallest_out", "Smallest Transaction Output"),
        ]
        if self._is_landscape:
            rows.extend([
                ("reward_split", "Proof-of-Stake vs Proof-of-Work"),
                ("outlook", "Average Output & Next Block"),
                ("payload", "Block Payload & Footprint"),
                ("protocol", "Protocol & Nonce Stamp"),
            ])
        row_pad = 0.2 if self._compact_mode else 0.4
        for key, label_txt in rows:
            r = tk.Frame(card, bg=SURFACE_DARK)
            r.pack(fill="x", pady=row_pad)
            tk.Label(r, text=label_txt, bg=SURFACE_DARK, fg=FG_MUTED, font=self.f_key).pack(side="left")
            var = tk.StringVar(value="Reading local blockchain data")
            self.metric_vars[key] = var
            val_lbl = tk.Label(r, textvariable=var, bg=SURFACE_DARK, fg=FG_LIGHT, font=self.f_val)
            val_lbl.pack(side="right")
            self.metric_val_labels[key] = val_lbl

        # --- Card 2: 8-Tier Stake Output Mix + Interactive Replay & Forecast Controls ---
        tiers_card = self._make_textured_card(tiers_parent, pad_y_card)
        tiers_card.pack(fill="x", pady=(0, 8 if self._is_landscape else pad_y_card))

        tiers_hdr = tk.Frame(tiers_card, bg=SURFACE_DARK)
        tiers_hdr.pack(fill="x", pady=(0, 2))
        tk.Label(
            tiers_hdr,
            text="BLOCKCHAIN STAKE OUTPUT MIX",
            bg=SURFACE_DARK,
            fg=ORANGE_BRIGHT,
            font=self.f_sec,
            anchor="w",
        ).pack(side="left")

        self.lbl_replay_btn = tk.Label(
            tiers_hdr,
            text="Replay 100 Mined Blocks",
            bg=SURFACE_ELEVATED,
            fg=ORANGE_BRIGHT,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            font=self.f_sec,
            padx=7,
            pady=0,
            cursor="hand2",
        )
        self.lbl_replay_btn.pack(side="right")
        self.lbl_replay_btn.bind("<Enter>", self._on_replay_btn_hover)
        self.lbl_replay_btn.bind("<Leave>", lambda _e: self._set_hover_hint(None))
        self.lbl_replay_btn.bind("<Button-1>", lambda _e: self._toggle_replay())

        self.lbl_speed_btn = tk.Label(
            tiers_hdr,
            text="1×",
            bg=SURFACE_ELEVATED,
            fg=FG_MUTED,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            font=self.f_sec,
            padx=6,
            pady=0,
            cursor="hand2",
        )
        self.lbl_speed_btn.pack(side="right", padx=(0, 5))
        self._bind_action_hover(
            self.lbl_speed_btn,
            "Cycle replay speed (1×, 2×, 4×) — Shortcuts: 1 / 2 / 4, P to pause, Left/Right arrows to scrub",
        )
        self.lbl_speed_btn.bind("<Button-1>", lambda _e: self._cycle_replay_speed())

        self.lbl_forecast_btn = tk.Label(
            tiers_hdr,
            text="Forecast 100",
            bg=SURFACE_ELEVATED,
            fg=FG_MUTED,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            font=self.f_sec,
            padx=6,
            pady=0,
            cursor="hand2",
        )
        self.lbl_forecast_btn.pack(side="right", padx=(0, 5))
        self._bind_action_hover(
            self.lbl_forecast_btn,
            "Project 100 blocks into the future using observed difficulty drift and median cadence (Shortcut: F)",
        )
        self.lbl_forecast_btn.bind("<Button-1>", lambda _e: self._jump_to_forecast())

        self.tier_widgets: list[tuple[tk.Canvas, tk.StringVar]] = []
        self._tier_bar_ids = []
        self._tier_peak_ids = []
        for idx, tier_name in enumerate(DISPLAY_TIER_LABELS):
            tr = tk.Frame(tiers_card, bg=SURFACE_DARK)
            tr.pack(fill="x", pady=0.2 if self._compact_mode else 0.3)
            tk.Label(
                tr, text=tier_name, width=13, anchor="w", bg=SURFACE_DARK, fg=FG_MUTED, font=self.f_mono
            ).pack(side="left")
            bar_h = 6 if self._compact_mode else 7
            cv = tk.Canvas(tr, height=bar_h, bg=SURFACE_ELEVATED, highlightthickness=0)
            cv.pack(side="left", fill="x", expand=True, padx=8)
            bar_id = cv.create_rectangle(0, 0, 0, bar_h, fill=ORANGE_MAIN, width=0)
            peak_id = cv.create_line(0, 0, 0, bar_h, fill=ORANGE_BRIGHT, width=3, state="hidden")
            pvar = tk.StringVar(value="0%")
            tk.Label(tr, textvariable=pvar, width=5, anchor="e", bg=SURFACE_DARK, fg=FG_MUTED, font=self.f_mono).pack(
                side="right"
            )
            cv.bind("<Configure>", lambda _e, i=idx: self._redraw_single_tier(i))
            self.tier_widgets.append((cv, pvar))
            self._tier_bar_ids.append(bar_id)
            self._tier_peak_ids.append(peak_id)

        # --- Card 3: Latest Timechain Blockstream Tape & Feed ---
        feed_card = self._make_textured_card(feed_parent, pad_y_card)
        if self._is_landscape:
            feed_card.pack(fill="both", expand=True, pady=(0, 2))
        else:
            feed_card.pack(fill="x", pady=(0, pad_y_card))
        tk.Label(
            feed_card,
            text="LATEST TIMECHAIN BLOCKSTREAM TAPE",
            bg=SURFACE_DARK,
            fg=ORANGE_BRIGHT,
            font=self.f_sec,
            anchor="w",
        ).pack(fill="x", pady=(0, 2))

        self.cv_tape = tk.Canvas(
            feed_card,
            height=30 if (self._compact_mode or self._is_landscape) else 40,
            bg=SURFACE_INSET,
            highlightbackground=BORDER_ETCH,
            highlightthickness=1,
            cursor="hand2",
        )
        self.cv_tape.pack(fill="x", pady=(0, 3))
        self.cv_tape.bind("<Configure>", lambda _e: self._render_block_tape())
        self.cv_tape.bind("<Motion>", self._on_tape_hover)
        self.cv_tape.bind("<Button-1>", self._on_tape_click)
        self.cv_tape.bind("<Leave>", self._on_tape_leave)

        self.tape_info_var = tk.StringVar(
            value="Hover or click a blockstream tile to inspect transactions, staker ID, and hash bits"
        )
        tk.Label(
            feed_card,
            textvariable=self.tape_info_var,
            bg=SURFACE_DARK,
            fg=FG_MUTED,
            font=self.f_path,
            anchor="w",
        ).pack(fill="x", pady=(0, 2))

        self.txt_blocks = tk.Text(
            feed_card,
            height=self._feed_lines,
            wrap="none",
            bg=SURFACE_INSET,
            fg=FG_LIGHT,
            relief="flat",
            highlightbackground=BORDER_ETCH,
            highlightthickness=1,
            font=self.f_mono,
            padx=8,
            pady=3 if self._is_landscape else (2 if self._compact_mode else 3),
            state="disabled",
        )
        self.txt_blocks.pack(fill="both" if self._is_landscape else "x", expand=self._is_landscape)

        # --- Card 4: Local File Proof (7 plain-English non-duplicated lines on Widescreen) ---
        self.raw_card = self._make_textured_card(proof_parent, 5)
        if self._is_landscape:
            self.raw_card.pack(fill="both", expand=True, pady=(0, 2))
        else:
            self.raw_card.configure(height=106 if self._compact_mode else 114)
            self.raw_card.pack(fill="x", pady=(0, 2))
            self.raw_card.pack_propagate(False)

        proof_hdr = tk.Frame(self.raw_card, bg=SURFACE_DARK)
        proof_hdr.pack(fill="x", pady=(0, 2))

        self.cv_beacon = tk.Canvas(
            proof_hdr,
            width=22,
            height=22,
            bg=SURFACE_DARK,
            highlightthickness=0,
            cursor="hand2",
        )
        self.cv_beacon.pack(side="left", padx=(0, 8))
        self._beacon_halo = self.cv_beacon.create_oval(2, 2, 20, 20, outline=ORANGE_MAIN, width=1)
        self._beacon_core = self.cv_beacon.create_oval(5, 5, 17, 17, fill=ORANGE_BRIGHT, outline="")
        self.cv_beacon.bind("<Enter>", self._on_raw_beacon_hover)
        self.cv_beacon.bind("<Leave>", lambda _e: self._set_hover_hint(None))

        proof_title = (
            "LOCAL FILE PROOF • READ-ONLY • ZERO RPC"
            if self._is_landscape
            else "LOCAL FILE PROOF • READ-ONLY FILE ACCESS • NO REMOTE PROCEDURE CALL"
        )
        tk.Label(
            proof_hdr,
            text=proof_title,
            bg=SURFACE_DARK,
            fg=ORANGE_BRIGHT,
            font=self.f_sec,
            anchor="w",
        ).pack(side="left")

        self.lbl_event_pill = tk.Label(
            proof_hdr,
            text="MONITORING",
            bg=SURFACE_ELEVATED,
            fg=FG_MUTED,
            font=self.f_sec,
            padx=7,
            pady=1,
            cursor="hand2",
        )
        self.lbl_event_pill.pack(side="right")
        self.lbl_event_pill.bind("<Enter>", self._on_event_pill_hover)
        self.lbl_event_pill.bind("<Leave>", lambda _e: self._set_hover_hint(None))

        line_pady = (1.5, 1.5) if self._is_landscape else (1, 1)
        self.raw_line_1_var = tk.StringVar(value="Reading recent blocks in read-only mode")
        tk.Label(
            self.raw_card,
            textvariable=self.raw_line_1_var,
            bg=SURFACE_DARK,
            fg=FG_LIGHT,
            font=self.f_path,
            anchor="w",
            justify="left",
        ).pack(fill="x", pady=line_pady)

        self.raw_line_2_var = tk.StringVar(value="Awaiting initial local file scan")
        tk.Label(
            self.raw_card,
            textvariable=self.raw_line_2_var,
            bg=SURFACE_DARK,
            fg=FG_MUTED,
            font=self.f_path,
            anchor="w",
            justify="left",
        ).pack(fill="x", pady=line_pady)

        self.raw_line_3_var = tk.StringVar(value="Cadence spread telemetry ready")
        tk.Label(
            self.raw_card,
            textvariable=self.raw_line_3_var,
            bg=SURFACE_DARK,
            fg=FG_MUTED,
            font=self.f_path,
            anchor="w",
            justify="left",
        ).pack(fill="x", pady=line_pady)

        if self._is_landscape:
            self.raw_line_4_var = tk.StringVar(value="Output dispersion telemetry ready")
            tk.Label(
                self.raw_card,
                textvariable=self.raw_line_4_var,
                bg=SURFACE_DARK,
                fg=FG_MUTED,
                font=self.f_path,
                anchor="w",
                justify="left",
            ).pack(fill="x", pady=line_pady)

            self.raw_line_5_var = tk.StringVar(value="Window input/output flow telemetry ready")
            tk.Label(
                self.raw_card,
                textvariable=self.raw_line_5_var,
                bg=SURFACE_DARK,
                fg=FG_MUTED,
                font=self.f_path,
                anchor="w",
                justify="left",
            ).pack(fill="x", pady=line_pady)

            self.raw_line_6_var = tk.StringVar(value="Block size range telemetry ready")
            tk.Label(
                self.raw_card,
                textvariable=self.raw_line_6_var,
                bg=SURFACE_DARK,
                fg=FG_MUTED,
                font=self.f_path,
                anchor="w",
                justify="left",
            ).pack(fill="x", pady=line_pady)

            self.raw_line_7_var = tk.StringVar(value="Latest block wire telemetry ready")
            tk.Label(
                self.raw_card,
                textvariable=self.raw_line_7_var,
                bg=SURFACE_DARK,
                fg=ORANGE_BRIGHT,
                font=self.f_path,
                anchor="w",
                justify="left",
            ).pack(fill="x", pady=line_pady)

    def _on_replay_btn_hover(self, _event: tk.Event) -> None:
        if self._replay_active:
            self._set_hover_hint(
                "Stop replay and snap back to live view (Keys: Esc/R stop • P pause • Left/Right scrub • 1/2/4 speed)"
            )
        else:
            self._set_hover_hint(
                "Replay the last 100 mined blocks chronologically + 10-block future forecast (Shortcut: R or Space)"
            )

    def _cycle_replay_speed(self) -> None:
        order = [1, 2, 4]
        next_idx = (order.index(self._replay_speed_mult) + 1) % len(order) if self._replay_speed_mult in order else 0
        self._set_replay_speed(order[next_idx])

    def _set_replay_speed(self, mult: int) -> None:
        if mult not in {1, 2, 4}:
            return
        self._replay_speed_mult = mult
        self.lbl_speed_btn.config(
            text=f"{mult}×",
            fg=ORANGE_BRIGHT if mult > 1 else FG_MUTED,
            highlightbackground=ORANGE_MAIN if mult > 1 else BORDER_SUBTLE,
        )
        if self._replay_active and not self._replay_paused:
            if self._replay_job is not None:
                try:
                    self.after_cancel(self._replay_job)
                except Exception:
                    pass
                self._replay_job = None
            self._schedule_next_replay_tick()

    def _toggle_replay_pause(self) -> None:
        if not self._replay_active:
            return
        self._replay_paused = not self._replay_paused
        if self._replay_paused:
            if self._replay_job is not None:
                try:
                    self.after_cancel(self._replay_job)
                except Exception:
                    pass
                self._replay_job = None
            self.lbl_event_pill.config(text="REPLAY PAUSED", bg=AMBER_WARN, fg=SURFACE_DARK)
            self._set_hover_hint("Replay paused — press P to resume or Left/Right arrow keys to scrub block by block")
        else:
            self.lbl_speed_btn.config(text=f"{self._replay_speed_mult}×")
            self._render_replay_frame()
            self._schedule_next_replay_tick()

    def _step_replay_delta(self, delta: int) -> None:
        if not self._replay_active:
            return
        if not self._replay_paused:
            self._replay_paused = True
            if self._replay_job is not None:
                try:
                    self.after_cancel(self._replay_job)
                except Exception:
                    pass
                self._replay_job = None

        total_hist = len(self._replay_blocks)
        max_pos = total_hist + (FORECAST_STEPS if self._replay_include_forecast else 0)
        cur_pos = self._replay_idx if self._replay_forecast_step == 0 else (total_hist + self._replay_forecast_step)
        new_pos = max(1, min(max_pos, cur_pos + delta))
        if new_pos <= total_hist:
            self._replay_idx = new_pos
            self._replay_forecast_step = 0
        else:
            self._replay_idx = total_hist
            self._replay_forecast_step = new_pos - total_hist
        self._render_replay_frame()

    def _jump_to_forecast(self) -> None:
        snap = self.latest_snap or {}
        seq = list(snap.get("window_blocks") or [])
        if not seq:
            seq = list(reversed(snap.get("latest_blocks") or []))
        if not seq:
            return
        if not self._replay_active:
            self._start_replay_session(include_forecast=True, start_at_forecast=True)
        else:
            self._replay_include_forecast = True
            self._replay_idx = len(self._replay_blocks)
            self._replay_forecast_step = 1
            if self._replay_job is not None:
                try:
                    self.after_cancel(self._replay_job)
                except Exception:
                    pass
                self._replay_job = None
            self._render_replay_frame()
            if not self._replay_paused:
                self._schedule_next_replay_tick()

    def _toggle_replay(self) -> None:
        if self._replay_active:
            self._stop_replay(restore_live=True)
            return
        self._start_replay_session(include_forecast=True, start_at_forecast=False)

    def _start_replay_session(self, include_forecast: bool = True, start_at_forecast: bool = False) -> None:
        snap = self.latest_snap or {}
        seq = list(snap.get("window_blocks") or [])
        if not seq:
            seq = list(reversed(snap.get("latest_blocks") or []))
        if not seq:
            return

        self._replay_active = True
        self._replay_paused = False
        self._replay_include_forecast = include_forecast
        self._replay_blocks = seq
        self._replay_idx = len(seq) if start_at_forecast else 1
        self._replay_forecast_step = 1 if start_at_forecast else 0
        self._pinned_block_index = None

        n_tiers = len(self.tier_widgets)
        self.tier_current_pct = [0.0] * n_tiers
        self.tier_target_pct = [0.0] * n_tiers
        self.tier_peak_pct = [0.0] * n_tiers
        self.tier_flash_level = [0.0] * n_tiers
        self.tier_velocity_pct = [0.0] * n_tiers
        for idx in range(n_tiers):
            self._redraw_single_tier(idx)

        self.lbl_replay_btn.config(
            text=f"Stop 1/{len(seq)}",
            bg=ORANGE_MAIN,
            fg=SURFACE_DARK,
            highlightbackground=ORANGE_BRIGHT,
        )
        self.lbl_forecast_btn.config(
            fg=ORANGE_BRIGHT,
            highlightbackground=ORANGE_MAIN,
        )
        self._render_replay_frame()
        self._schedule_next_replay_tick()

    def _schedule_next_replay_tick(self) -> None:
        if self._replay_paused or not self._replay_active:
            return
        delay = max(65, int(round(REPLAY_BASE_STEP_MS / max(1, self._replay_speed_mult))))
        self._replay_job = self.after(delay, self._advance_replay_tick)

    def _advance_replay_tick(self) -> None:
        self._replay_job = None
        if not self._replay_active or self._replay_paused:
            return
        total = len(self._replay_blocks)
        if self._replay_idx < total:
            self._replay_idx += 1
            self._render_replay_frame()
            self._schedule_next_replay_tick()
            return
        if self._replay_include_forecast and self._replay_forecast_step < FORECAST_STEPS:
            self._replay_forecast_step += 1
            self._render_replay_frame()
            self._schedule_next_replay_tick()
            return
        self._stop_replay(restore_live=True)

    def _stop_replay(self, restore_live: bool = True) -> None:
        if self._replay_job is not None:
            try:
                self.after_cancel(self._replay_job)
            except Exception:
                pass
            self._replay_job = None
        was_active = self._replay_active
        self._replay_active = False
        self._replay_paused = False
        self._replay_forecast_step = 0
        self.lbl_replay_btn.config(
            text="Replay 100 Mined Blocks",
            bg=SURFACE_ELEVATED,
            fg=ORANGE_BRIGHT,
            highlightbackground=BORDER_SUBTLE,
        )
        self.lbl_forecast_btn.config(
            fg=FG_MUTED,
            highlightbackground=BORDER_SUBTLE,
        )
        if was_active and restore_live and self.latest_snap is not None:
            for cf in self._card_frames:
                cf.config(highlightbackground=BORDER_SUBTLE, highlightthickness=1)
            for strip in self._card_accents:
                strip.config(bg=BORDER_ETCH)
            for lbl in self.metric_val_labels.values():
                lbl.config(fg=FG_LIGHT)

            snap = self.latest_snap
            now_ts = time.time()
            tiers = snap.get("size_tiers", [])
            n_tiers = len(self.tier_widgets)
            pcts = [float(tiers[i]["pct"]) if i < len(tiers) else 0.0 for i in range(n_tiers)]
            self.tier_peak_pct = list(pcts)
            self.tier_flash_level = [0.0] * n_tiers
            self.tier_velocity_pct = [0.0] * n_tiers
            self._set_tier_targets(pcts, hit_blocks=0, celebrate_all=False)
            for idx in range(n_tiers):
                self._redraw_single_tier(idx)

            for b in snap.get("latest_blocks", []):
                if b.get("ts"):
                    b["age"] = format_age(now_ts - float(b["ts"]))
            self._tape_blocks = list(snap.get("block_strip") or snap.get("latest_blocks") or [])[:STREAM_TAPE_BLOCKS]
            self._tape_flash_count = 0
            self._render_block_tape()
            self.tape_info_var.set(
                "Hover or click a blockstream tile to inspect transactions, staker ID, and hash bits"
            )
            blocks_text = "\n".join(
                self._format_feed_row(b)
                for b in snap.get("latest_blocks", [])[: self._feed_lines]
            )
            self.last_blocks_text = blocks_text
            self.txt_blocks.config(state="normal")
            self.txt_blocks.delete("1.0", "end")
            self.txt_blocks.insert("1.0", blocks_text)
            self.txt_blocks.config(state="disabled")

            pill_txt = "WALLET PAUSED" if self.wallet_offline else "MONITORING"
            self._active_event_badge = pill_txt
            self.lbl_event_pill.config(
                text=pill_txt,
                bg=SURFACE_ELEVATED,
                fg=SLATE_IDLE if self.wallet_offline else FG_MUTED,
            )
            self._apply_snapshot(snap, None, wallet_running=(not self.wallet_offline))

    def _build_forecast_blocks(self, hist_blocks: list[dict], f_step: int) -> tuple[list[dict], float | None, float]:
        """Synthesize f_step extrapolated future PoS blocks from the 100-block window statistics."""
        if not hist_blocks or f_step <= 0:
            return [], None, 0.0
        intervals = [
            float(b["interval_sec"])
            for b in hist_blocks[1:]
            if b.get("interval_sec") is not None and 0 <= float(b["interval_sec"]) < 365 * 24 * 3600
        ]
        med_gap = statistics.median(intervals) if intervals else 360.0
        med_gap = max(30.0, med_gap)

        last_hist = hist_blocks[-1]
        base_ts = float(last_hist.get("ts", time.time()) or time.time())
        avg_out = sum(float(b.get("value_out", 0.0) or 0.0) for b in hist_blocks) / len(hist_blocks)
        avg_bytes = int(round(sum(int(b.get("payload_bytes", 420) or 420) for b in hist_blocks) / len(hist_blocks)))
        avg_utxos = max(1, int(round(sum(int(b.get("utxo_count", 1) or 1) for b in hist_blocks) / len(hist_blocks))))
        staker_ctr = Counter(str(b.get("staker_id")) for b in hist_blocks if b.get("staker_id"))
        likely_staker = staker_ctr.most_common(1)[0][0] if staker_ctr else ""
        last_bits = int(last_hist.get("bits", 0) or 0)
        first_bits = int(hist_blocks[0].get("bits", 0) or 0)
        diff_now = _bits_to_diff(last_bits)
        diff_start = _bits_to_diff(first_bits)
        if diff_now and diff_start and diff_start > 0 and len(hist_blocks) > 1:
            per_block_factor = (diff_now / diff_start) ** (1.0 / (len(hist_blocks) - 1))
            per_block_factor = max(0.95, min(1.05, per_block_factor))
        else:
            per_block_factor = 1.0

        projected_diff = (diff_now * (per_block_factor ** f_step)) if diff_now else None
        projected_list: list[dict] = []
        for s in range(1, f_step + 1):
            ahead_sec = s * med_gap
            p_ts = base_ts + ahead_sec
            projected_list.append({
                "stake_block": True,
                "coinstake_split": False,
                "is_forecast": True,
                "ts": p_ts,
                "bits": last_bits,
                "payload_bytes": avg_bytes,
                "age": f"in ~{format_duration_short(ahead_sec)}",
                "tx_count": 2,
                "utxo_count": avg_utxos,
                "value_out": avg_out,
                "value_out_fmt": f"{avg_out:,.4f}",
                "out_values_bcc": [avg_out / avg_utxos] * avg_utxos if avg_out > 0 else [],
                "interval_sec": med_gap,
                "interval_fmt": format_duration_short(med_gap),
                "flurry_tag": "",
                "staker_id": likely_staker,
                "zero_bits": 0,
                "golden_hash": False,
            })
        return projected_list, projected_diff, med_gap

    def _render_replay_frame(self) -> None:
        if not self._replay_active:
            return
        now_ts = time.time()
        total = len(self._replay_blocks)
        step_num = max(1, min(total, self._replay_idx))
        f_step = max(0, min(FORECAST_STEPS, self._replay_forecast_step))
        hist_slice = self._replay_blocks[:step_num]
        forecast_slice, proj_diff, proj_med_gap = self._build_forecast_blocks(hist_slice, f_step)
        sub_slice = hist_slice + forecast_slice
        blk = sub_slice[-1]
        eff_count = len(sub_slice)

        if f_step > 0:
            self.lbl_replay_btn.config(text=f"Stop +{f_step}/{FORECAST_STEPS}")
            badge_txt = "PAUSED • FORECAST" if self._replay_paused else f"FORECAST +{f_step} BLOCKS"
            self.lbl_event_pill.config(text=badge_txt, bg=AMBER_WARN, fg=SURFACE_DARK)
        else:
            self.lbl_replay_btn.config(text=f"Stop {step_num}/{total}")
            if self._replay_paused:
                badge_txt = f"PAUSED {step_num}/{total}"
            elif blk.get("flurry_tag"):
                badge_txt = f"FLURRY • {blk['flurry_tag'].upper()}"
            elif blk.get("golden_hash"):
                badge_txt = f"GOLDEN HASH • {blk.get('zero_bits', 0)} BITS"
            elif float(blk.get("value_out", 0.0) or 0.0) >= 1000.0:
                badge_txt = "WHALE STAKE EVENT"
            else:
                badge_txt = f"REPLAY {step_num}/{total}"
            self.lbl_event_pill.config(text=badge_txt, bg=ORANGE_BRIGHT, fg=SURFACE_DARK)

        # Recompute UTXO tiers & values deterministically for sub_slice (supports backward scrubbing!)
        tier_counts = [0] * len(self.tier_widgets)
        utxo_vals: list[float] = []
        for item in sub_slice:
            for val in (item.get("out_values_bcc") or []):
                fv = float(val)
                if fv > 0.0:
                    utxo_vals.append(fv)
                    t_idx = _classify_tier_index(fv)
                    if 0 <= t_idx < len(tier_counts):
                        tier_counts[t_idx] += 1

        hit_tiers: set[int] = set()
        for val in (blk.get("out_values_bcc") or []):
            fv = float(val)
            if fv > 0.0:
                t_idx = _classify_tier_index(fv)
                if 0 <= t_idx < len(tier_counts):
                    hit_tiers.add(t_idx)

        tot_utxos = sum(tier_counts)
        pcts = [(c / tot_utxos * 100.0) if tot_utxos > 0 else 0.0 for c in tier_counts]
        for idx in range(len(self.tier_widgets)):
            self.tier_target_pct[idx] = pcts[idx]
            if idx in hit_tiers:
                self.tier_flash_level[idx] = 1.0
                self.tier_velocity_pct[idx] += 2.4
        if self._tier_anim_job is None:
            self._animate_tiers_step()

        blk_ts = float(blk.get("ts", now_ts) or now_ts)
        blk_local = datetime.fromtimestamp(blk_ts).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
        if f_step > 0:
            self.metric_vars["age"].set(
                f"Forecast +{f_step} of {FORECAST_STEPS} • {blk['age']} ({blk_local})"
            )
        else:
            live_blk_age = format_age(now_ts - blk_ts)
            self.metric_vars["age"].set(f"Block {step_num} of {total} • {live_blk_age} ({blk_local})")

        intervals = [
            float(b["interval_sec"])
            for b in sub_slice[1:]
            if b.get("interval_sec") is not None and 0 <= float(b["interval_sec"]) < 365 * 24 * 3600
        ]
        span_s = (float(sub_slice[-1]["ts"]) - float(sub_slice[0]["ts"])) if eff_count > 1 else 0.0
        if eff_count > 1 and span_s >= 60.0:
            bph = (eff_count / span_s) * 3600.0
            avg_gap = format_duration_short(sum(intervals) / len(intervals)) if intervals else "Steady"
            self.metric_vars["continuity"].set(f"~{bph:.1f} per hour • average after {avg_gap}")
        else:
            self.metric_vars["continuity"].set(f"Replaying block {step_num} of {total} • building pace")

        if intervals:
            fast_g = format_duration_short(min(intervals))
            slow_g = format_duration_short(max(intervals))
            self.metric_vars["gaps"].set(f"fastest {fast_g} • slowest {slow_g}")
        else:
            self.metric_vars["gaps"].set("Initial block in replay stream")

        tot_txs = sum(int(b.get("tx_count", 1) or 1) for b in sub_slice)
        active_txs = sum(max(0, int(b.get("tx_count", 1) or 1) - (1 if b.get("stake_block") else 0)) for b in sub_slice)
        user_txs = sum(max(0, int(b.get("tx_count", 1) or 1) - (2 if b.get("stake_block") else 1)) for b in sub_slice)
        peak_txs = max((int(b.get("tx_count", 1) or 1) for b in sub_slice), default=1)
        multi_blks = sum(1 for b in sub_slice if int(b.get("tx_count", 1) or 1) > (2 if b.get("stake_block") else 1))
        multi_pct = (multi_blks / eff_count) * 100.0
        u_per_tx = (tot_utxos / active_txs) if active_txs > 0 else 0.0
        if self._is_landscape:
            self.metric_vars["density"].set(
                f"{u_per_tx:.2f} outputs per transaction • peak {peak_txs} per block • {multi_pct:.0f}% multi-tx"
            )
        else:
            self.metric_vars["density"].set(
                f"{u_per_tx:.2f} outputs per active transaction • peak {peak_txs} per block • {multi_pct:.0f}% multi-transaction"
            )

        cum_bcc = sum(float(b.get("value_out", 0.0) or 0.0) for b in sub_slice)
        self.metric_vars["issuance"].set(f"{cum_bcc:,.2f} BCC • ~{cum_bcc / eff_count:,.4f} BCC per block")

        bits_now = int(blk.get("bits", 0) or 0)
        if f_step > 0:
            self.metric_vars["diff"].set(_format_projected_difficulty(proj_diff, bits_now))
        else:
            diff_str = format_difficulty_from_bits(bits_now)
            best_z = max((int(b.get("zero_bits", 0) or 0) for b in sub_slice), default=0)
            z_suffix = f" • best hash {best_z} zero bits" if best_z > 0 else ""
            self.metric_vars["diff"].set(f"{diff_str}{z_suffix}")

        self.metric_vars["avg_txs"].set(
            f"{tot_txs / eff_count:.1f} total per block ({user_txs / eff_count:.1f} user transfers)"
        )

        stk_cnt = sum(1 for b in sub_slice if b.get("stake_block"))
        split_cnt = sum(1 for b in sub_slice if b.get("coinstake_split"))
        split_pct = (split_cnt / stk_cnt * 100.0) if stk_cnt > 0 else 0.0
        staker_ctr = Counter(str(b.get("staker_id")) for b in sub_slice if b.get("stake_block") and b.get("staker_id"))
        uniq_stk = len(staker_ctr)
        stk_share = (stk_cnt / eff_count) * 100.0
        self.metric_vars["pos_share"].set(
            f"{stk_share:.1f}% Proof of Stake ({stk_cnt} of {eff_count}) • {split_pct:.0f}% splits • {uniq_stk} active stakers"
        )

        if utxo_vals:
            self.metric_vars["largest_out"].set(f"{max(utxo_vals):,.4f} BCC")
            self.metric_vars["smallest_out"].set(f"{min(utxo_vals):,.8f} BCC")

        cum_bytes = sum(int(b.get("payload_bytes", 0) or 0) for b in sub_slice)
        if self._is_landscape:
            stk_bcc = sum(float(b.get("value_out", 0.0) or 0.0) for b in sub_slice if b.get("stake_block"))
            min_bcc = sum(float(b.get("value_out", 0.0) or 0.0) for b in sub_slice if not b.get("stake_block"))
            self.metric_vars["reward_split"].set(f"{stk_bcc:,.2f} BCC PoS • {min_bcc:,.2f} BCC PoW")
            avg_u_out = (cum_bcc / tot_utxos) if tot_utxos > 0 else 0.0
            if f_step > 0:
                self.metric_vars["outlook"].set(
                    f"~{avg_u_out:,.2f} BCC/output • +{f_step * proj_med_gap / 60.0:.1f} min horizon"
                )
            else:
                self.metric_vars["outlook"].set(
                    f"~{avg_u_out:,.2f} BCC/output • step {step_num} of {total}"
                )
            avg_b = cum_bytes / eff_count
            b_per_u = (cum_bytes / tot_utxos) if tot_utxos > 0 else 0.0
            self.metric_vars["payload"].set(f"~{avg_b:,.0f} bytes per block • ~{b_per_u:,.0f} bytes per output")
            snap_ref = self.latest_snap or {}
            self.metric_vars["protocol"].set(
                f"{snap_ref.get('version_summary', 'version 3')} • {snap_ref.get('last_nonce_hex', '0x00000000')}"
            )

        accent = AMBER_WARN if f_step > 0 else FLASH_GOLD
        for cf in self._card_frames:
            cf.config(highlightbackground=AMBER_WARN if f_step > 0 else ORANGE_MAIN, highlightthickness=1)
        for strip in self._card_accents:
            strip.config(bg=AMBER_WARN if f_step > 0 else ORANGE_MAIN)

        for key, lbl in self.metric_val_labels.items():
            lbl.config(fg=accent if key in {"age", "issuance", "diff", "outlook", "largest_out"} else FG_LIGHT)

        seen_slice = list(reversed(sub_slice))[:STREAM_TAPE_BLOCKS]
        for sb in seen_slice:
            if sb.get("ts") and not sb.get("is_forecast"):
                sb["age"] = format_age(now_ts - float(sb["ts"]))
        self._tape_blocks = seen_slice
        self._tape_flash_count = 1
        self._render_block_tape()
        prefix_lbl = f"Forecast +{f_step}/{FORECAST_STEPS}" if f_step > 0 else f"Replay {step_num}/{total}"
        self.tape_info_var.set(f"{prefix_lbl} • {self._format_tape_summary(blk, pinned=False)}")

        blocks_text = "\n".join(
            self._format_feed_row(b)
            for b in seen_slice[: self._feed_lines]
        )
        self.txt_blocks.config(state="normal")
        self.txt_blocks.delete("1.0", "end")
        self.txt_blocks.insert("1.0", blocks_text)
        self.txt_blocks.config(state="disabled")

        gini_now = _gini_coefficient(utxo_vals)
        top_share = (staker_ctr.most_common(1)[0][1] / stk_cnt * 100.0) if (staker_ctr and stk_cnt > 0) else 0.0
        med_gap = format_duration_short(statistics.median(intervals)) if intervals else "Steady"
        if self._is_landscape:
            if f_step > 0:
                self.raw_line_1_var.set(
                    f"Extrapolated +{f_step} of {FORECAST_STEPS} future blocks • ~{cum_bytes:,} projected bytes • {tot_utxos} outputs"
                )
            else:
                self.raw_line_1_var.set(
                    f"Replaying {step_num} of {total} blocks • {cum_bytes:,} bytes replayed • {tot_utxos} outputs"
                )
            self.raw_line_3_var.set(f"Median gap {med_gap}")
            med_u = statistics.median(utxo_vals) if utxo_vals else 0.0
            ratio_u = (max(utxo_vals) / med_u) if med_u > 0 else 0.0
            self.raw_line_4_var.set(f"Gini {gini_now:.2f} • Largest output {ratio_u:.1f}× median")
            self.raw_line_5_var.set(
                f"Window wire flow: {tot_txs} transactions → {tot_utxos} outputs • Top staker mined {top_share:.0f}%"
            )
            self.raw_line_6_var.set(self._format_block_bounds_line(sub_slice))
            self.raw_line_7_var.set(self._format_latest_block_proof_line(blk))
        else:
            self.raw_line_1_var.set(
                f"Replaying block {step_num} of {total} • {cum_bytes:,} serialized bytes replayed • {tot_utxos} outputs"
            )
            self.raw_line_3_var.set(
                f"Median block interval {med_gap} • Gini Coefficient {gini_now:.2f} • "
                f"Largest single staker mined {top_share:.0f}% of staked blocks"
            )
        self._draw_beacon(accent, ORANGE_MAIN, surge=True)
        self._draw_top_lamp(accent, ORANGE_MAIN, intense=True)

    def _on_top_lamp_hover(self, _event: tk.Event) -> None:
        self._set_hover_hint(
            f"Staking activity lamp: {self.last_status_label} — tracks live block arrival pace"
        )

    def _on_raw_beacon_hover(self, _event: tk.Event) -> None:
        self._set_hover_hint(
            f"Local file proof beacon ({self._active_event_badge}): pulses live and flashes on new blocks"
        )

    def _on_event_pill_hover(self, _event: tk.Event) -> None:
        if self._active_event_badge == "MONITORING":
            self._set_hover_hint(
                "Event monitor: watching blk0001.dat for whale stakes, rapid bursts, and transfer waves"
            )
        elif self._active_event_badge == "WALLET PAUSED":
            self._set_hover_hint(
                "Data stream paused: open your bitconnectCoin desktop wallet to resume live streaming"
            )
        else:
            self._set_hover_hint(
                f"Active blockchain event ({self._active_event_badge}): {self._last_event_note}"
            )

    def _on_sync_group_hover(self, _event: tk.Event) -> None:
        if self._sync_state == "ok":
            self._set_hover_hint(
                "Synced with running bitconnectCoin wallet: live data stream active every second"
            )
        elif self._sync_state == "offline":
            self._set_hover_hint(
                "bitconnectCoin wallet is closed: live data stream paused until wallet starts"
            )
        elif self._sync_state == "warn":
            self._set_hover_hint(
                "Catching up with local blockchain file: scanning newly appended blocks"
            )
        else:
            self._set_hover_hint(
                "Blockchain data file not found: click Choose Data File to select blk0001.dat"
            )

    def _draw_top_lamp(self, core_color: str, halo_color: str, intense: bool = False) -> None:
        try:
            if intense:
                self.cv_top_lamp.coords(self._top_lamp_halo, 1, 1, 19, 19)
                self.cv_top_lamp.coords(self._top_lamp_core, 4, 4, 16, 16)
                self.cv_top_lamp.itemconfigure(self._top_lamp_halo, outline=halo_color, width=2)
                self.cv_top_lamp.itemconfigure(self._top_lamp_core, fill=core_color)
            else:
                self.cv_top_lamp.coords(self._top_lamp_halo, 3, 3, 17, 17)
                self.cv_top_lamp.coords(self._top_lamp_core, 6, 6, 14, 14)
                self.cv_top_lamp.itemconfigure(self._top_lamp_halo, outline=halo_color, width=1)
                self.cv_top_lamp.itemconfigure(self._top_lamp_core, fill=core_color)
        except Exception:
            pass

    def _draw_beacon(self, core_color: str, halo_color: str, surge: bool = False) -> None:
        try:
            if surge:
                self.cv_beacon.coords(self._beacon_halo, 1, 1, 21, 21)
                self.cv_beacon.coords(self._beacon_core, 4, 4, 18, 18)
                self.cv_beacon.itemconfigure(self._beacon_halo, outline=halo_color, width=2)
                self.cv_beacon.itemconfigure(self._beacon_core, fill=core_color)
            else:
                self.cv_beacon.coords(self._beacon_halo, 3, 3, 19, 19)
                self.cv_beacon.coords(self._beacon_core, 6, 6, 16, 16)
                self.cv_beacon.itemconfigure(self._beacon_halo, outline=halo_color, width=1)
                self.cv_beacon.itemconfigure(self._beacon_core, fill=core_color)
        except Exception:
            pass

    def _start_surge_celebration(
        self,
        cycles: int = 12,
        event_badge: str = "LIVE • SURGE",
        highlight_keys: set[str] | None = None,
    ) -> None:
        """Light up card borders, accent strips, beacon, tape, and updated rows in warm BCC orange & gold."""
        if self._celebration_job is not None:
            try:
                self.after_cancel(self._celebration_job)
            except Exception:
                pass
            self._celebration_job = None

        self._celebration_step = max(self._celebration_step, min(12, cycles))
        self._active_event_badge = event_badge
        self._highlighted_metric_keys = set(highlight_keys or {"age", "largest_out", "pos_share"})
        self.lbl_event_pill.config(text=event_badge, bg=ORANGE_MAIN, fg=SURFACE_DARK)
        self._run_surge_celebration_step()

    def _run_surge_celebration_step(self) -> None:
        self._celebration_job = None
        if self._celebration_step <= 0:
            self._clear_surge_highlight()
            return

        orange_tones = [FLASH_GOLD, ORANGE_BRIGHT, ORANGE_MAIN, ORANGE_BRIGHT]
        accent = orange_tones[self._celebration_step % len(orange_tones)]
        halo = orange_tones[(self._celebration_step + 1) % len(orange_tones)]

        for idx, cf in enumerate(self._card_frames):
            c_col = orange_tones[(self._celebration_step + idx) % len(orange_tones)]
            cf.config(highlightbackground=c_col, highlightthickness=1)
            if idx < len(self._card_accents):
                self._card_accents[idx].config(bg=c_col)

        for key, lbl in self.metric_val_labels.items():
            lbl.config(fg=accent if key in self._highlighted_metric_keys else FG_LIGHT)

        self.lbl_top_left.config(fg=accent)
        self.lbl_top_right.config(fg=halo)
        self._draw_top_lamp(accent, ORANGE_MAIN, intense=True)
        self.lbl_event_pill.config(bg=accent, fg=SURFACE_DARK)
        self._draw_beacon(accent, ORANGE_MAIN, surge=True)
        self._render_block_tape()

        self._celebration_step -= 1
        self._celebration_job = self.after(320, self._run_surge_celebration_step)

    def _clear_surge_highlight(self) -> None:
        self._celebration_job = None
        self._celebration_step = 0
        for cf in self._card_frames:
            cf.config(highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        for strip in self._card_accents:
            strip.config(bg=BORDER_ETCH)
        for lbl in self.metric_val_labels.values():
            lbl.config(fg=FG_LIGHT)
        self._highlighted_metric_keys.clear()
        self._active_event_badge = "WALLET PAUSED" if self.wallet_offline else "MONITORING"
        self._tape_flash_count = 0
        self._render_block_tape()
        self.lbl_event_pill.config(
            text=self._active_event_badge,
            bg=SURFACE_ELEVATED,
            fg=SLATE_IDLE if self.wallet_offline else FG_MUTED,
        )
        self._draw_beacon(
            SLATE_IDLE if self.wallet_offline else ORANGE_BRIGHT,
            BORDER_SUBTLE if self.wallet_offline else ORANGE_MAIN,
            surge=False,
        )
        self._draw_top_lamp(self._top_core_on, self._top_halo_col, intense=False)

    def _update_sync_badge(self, state: str) -> None:
        self._sync_state = state
        if state == "ok":
            self.lbl_status.config(text="Synced", fg=FG_MUTED)
            if not self.lbl_globe.winfo_ismapped():
                self.lbl_globe.pack(side="left")
            if self.globe_frames:
                self.lbl_globe.config(
                    image=self.globe_frames[self.globe_idx % len(self.globe_frames)],
                    text="",
                    fg=GREEN_OK,
                    font=self.f_badge,
                )
            else:
                self.lbl_globe.config(image="", text="🌍", fg=GREEN_OK, font=self.f_badge)
        elif state == "offline":
            self.lbl_status.config(text="Wallet Offline", fg=SLATE_IDLE)
            if self.lbl_globe.winfo_ismapped():
                self.lbl_globe.pack_forget()
        elif state == "warn":
            self.lbl_status.config(text="Catching Up", fg=AMBER_WARN)
            if self.lbl_globe.winfo_ismapped():
                self.lbl_globe.pack_forget()
        else:
            self.lbl_status.config(text="Check File", fg="#f87171")
            if self.lbl_globe.winfo_ismapped():
                self.lbl_globe.pack_forget()

    def _render_block_tape(self) -> None:
        cv = self.cv_tape
        cv.delete("all")
        self._tape_rects = []

        blocks = list(self._tape_blocks[:STREAM_TAPE_BLOCKS])
        if not blocks:
            return

        w = max(1, cv.winfo_width())
        h = max(1, cv.winfo_height())
        n = len(blocks)
        gap = 2
        pad_x = 3
        usable_w = max(n, w - (pad_x * 2) - gap * (n - 1))
        base_w, rem_w = divmod(usable_w, n)

        extra_txs = [
            max(0, int(b.get("tx_count", 1) or 1) - (2 if b.get("stake_block") else 1))
            for b in blocks
        ]
        max_extra = max(extra_txs, default=1)
        max_extra = max(1, max_extra)

        x_cursor = pad_x
        denom = max(1, n - 1)
        celebrate_palette = [FLASH_GOLD, ORANGE_BRIGHT, ORANGE_MAIN]
        for i, b in enumerate(blocks):
            extra = extra_txs[i]
            boost = (extra / max_extra) ** 0.5 if extra > 0 else 0.0
            ratio = 0.44 + 0.56 * boost
            tile_h = max(14, int((h - 4) * ratio))
            tile_w = max(6, base_w + (1 if i < rem_w else 0))
            x0 = x_cursor
            y1 = h - 2
            y0 = y1 - tile_h
            x1 = x0 + tile_w

            is_pinned = self._pinned_block_index == i
            is_new_hit = i < self._tape_flash_count and self._tape_flash_count > 0
            is_flurry = bool(b.get("flurry_tag"))
            is_golden = bool(b.get("golden_hash"))
            is_forecast = bool(b.get("is_forecast"))
            if is_pinned:
                fill = FLASH_GOLD
            elif is_forecast:
                fill = SURFACE_ELEVATED
            elif is_new_hit and self._celebration_step > 0:
                fill = celebrate_palette[(self._celebration_step + i) % len(celebrate_palette)]
            elif is_new_hit or is_golden:
                fill = FLASH_GOLD
            elif extra > 0:
                fill = FLASH_GOLD if extra >= 3 else ORANGE_BRIGHT
            else:
                fade_pos = i / denom
                fill = _fade_amber_hex(fade_pos, multi_tx=False)

            outline = (
                "#ffffff"
                if is_pinned
                else (
                    AMBER_WARN
                    if is_forecast
                    else (FLASH_GOLD if is_golden else (ORANGE_BRIGHT if is_flurry else ""))
                )
            )
            outline_w = 1 if (is_pinned or is_forecast or is_golden or is_flurry) else 0
            cv.create_rectangle(x0, y0, x1, y1, fill=fill, outline=outline, width=outline_w)
            self._tape_rects.append((x0, y0, x1, y1, i, b))
            x_cursor = x1 + gap

    def _find_tape_hit(self, event: tk.Event) -> tuple[int, dict] | None:
        for x0, y0, x1, y1, idx, b in self._tape_rects:
            if (x0 - 1) <= event.x <= (x1 + 1) and (y0 - 6) <= event.y <= (y1 + 2):
                return idx, b
        return None

    def _on_tape_hover(self, event: tk.Event) -> None:
        self._set_hover_hint(
            "Latest 50 blocks tape: taller spikes show user transfers, bright tiles highlight flurries & golden hashes"
        )
        if self._pinned_block_index is not None:
            return
        hit = self._find_tape_hit(event)
        if hit is not None:
            _idx, b = hit
            self.tape_info_var.set(self._format_tape_summary(b, pinned=False))

    def _on_tape_click(self, event: tk.Event) -> None:
        hit = self._find_tape_hit(event)
        if hit is None:
            self._pinned_block_index = None
            self._render_block_tape()
            self.tape_info_var.set(
                "Hover or click a blockstream tile to inspect transactions, staker ID, and hash bits"
            )
            return
        idx, b = hit
        if self._pinned_block_index == idx:
            self._pinned_block_index = None
            self._render_block_tape()
            self.tape_info_var.set(self._format_tape_summary(b, pinned=False))
        else:
            self._pinned_block_index = idx
            self._render_block_tape()
            self.tape_info_var.set(self._format_tape_summary(b, pinned=True))

    def _on_tape_leave(self, _event: tk.Event) -> None:
        self._set_hover_hint(None)
        if self._pinned_block_index is not None and 0 <= self._pinned_block_index < len(self._tape_blocks):
            self.tape_info_var.set(self._format_tape_summary(self._tape_blocks[self._pinned_block_index], pinned=True))
        else:
            self.tape_info_var.set(
                "Hover or click a blockstream tile to inspect transactions, staker ID, and hash bits"
            )

    def _redraw_single_tier(self, idx: int) -> None:
        if idx < 0 or idx >= len(self.tier_widgets):
            return
        cv, pvar = self.tier_widgets[idx]
        cur = self.tier_current_pct[idx]
        tgt = self.tier_target_pct[idx]
        flash = self.tier_flash_level[idx]
        pvar.set(f"{tgt:.0f}%")

        w = max(1, cv.winfo_width())
        h = max(1, cv.winfo_height())
        bar_id = self._tier_bar_ids[idx]
        peak_id = self._tier_peak_ids[idx]

        fill_w = int((cur / 100.0) * w)
        if fill_w > 0:
            bar_color = FLASH_GOLD if flash > 0.65 else (ORANGE_BRIGHT if flash > 0.15 else ORANGE_MAIN)
            cv.itemconfigure(bar_id, fill=bar_color, state="normal")
            cv.coords(bar_id, 0, 0, fill_w, h)
        else:
            cv.itemconfigure(bar_id, state="hidden")

        peak_pct = self.tier_peak_pct[idx] if idx < len(self.tier_peak_pct) else cur
        paddle_x = int((max(cur, peak_pct) / 100.0) * w)
        if paddle_x > 1:
            px = min(w - 2, max(1, paddle_x))
            paddle_col = FLASH_GOLD if flash > 0.35 else ORANGE_BRIGHT
            cv.itemconfigure(peak_id, fill=paddle_col, state="normal")
            cv.coords(peak_id, px, 0, px, h)
        else:
            cv.itemconfigure(peak_id, state="hidden")

    def _set_tier_targets(self, new_pcts: list[float], hit_blocks: int = 0, celebrate_all: bool = False) -> None:
        n = len(self.tier_widgets)
        if len(self.tier_current_pct) != n:
            self.tier_current_pct = [0.0] * n
            self.tier_target_pct = [0.0] * n
            self.tier_peak_pct = [0.0] * n
            self.tier_flash_level = [0.0] * n
        if len(self.tier_velocity_pct) != n:
            self.tier_velocity_pct = [0.0] * n

        for idx in range(n):
            pct = max(0.0, min(100.0, float(new_pcts[idx]) if idx < len(new_pcts) else 0.0))
            prev_target = self.tier_target_pct[idx]
            self.tier_target_pct[idx] = pct
            if celebrate_all and pct > 0.0:
                self.tier_flash_level[idx] = 1.0
                self.tier_velocity_pct[idx] = max(self.tier_velocity_pct[idx], 3.2)
            elif hit_blocks > 0 and abs(pct - prev_target) > 0.01:
                self.tier_flash_level[idx] = 1.0
                self.tier_velocity_pct[idx] += 2.2 if pct >= prev_target else -1.4

        if self._tier_anim_job is None:
            self._animate_tiers_step()

    def _animate_tiers_step(self) -> None:
        self._tier_anim_job = None
        still_moving = False

        for idx in range(len(self.tier_widgets)):
            cur = self.tier_current_pct[idx]
            tgt = self.tier_target_pct[idx]
            vel = self.tier_velocity_pct[idx]
            diff = tgt - cur

            vel = (vel * 0.64) + (diff * 0.22)
            next_cur = max(0.0, min(100.0, cur + vel))
            if next_cur <= 0.0 and vel < 0.0:
                vel = -vel * 0.35
                next_cur = 0.0
            elif next_cur >= 100.0 and vel > 0.0:
                vel = -vel * 0.35
                next_cur = 100.0

            if abs(diff) > 0.05 or abs(vel) > 0.05:
                cur = next_cur
                still_moving = True
            else:
                cur = tgt
                vel = 0.0

            self.tier_current_pct[idx] = cur
            self.tier_velocity_pct[idx] = vel

            peak = self.tier_peak_pct[idx]
            if cur >= peak:
                self.tier_peak_pct[idx] = cur
            else:
                self.tier_peak_pct[idx] = max(cur, peak - max(0.15, (peak - cur) * 0.26))
                if abs(self.tier_peak_pct[idx] - cur) > 0.05:
                    still_moving = True

            flash = self.tier_flash_level[idx]
            if flash > 0.02:
                flash = max(0.0, flash - 0.06)
                self.tier_flash_level[idx] = flash
                still_moving = True
            else:
                self.tier_flash_level[idx] = 0.0

            self._redraw_single_tier(idx)

        if still_moving:
            self._tier_anim_job = self.after(28, self._animate_tiers_step)

    def _refresh_raw_proof(self) -> None:
        if self._replay_active:
            return
        path_obj = Path(self.reader.path)
        try:
            cur_bytes = path_obj.stat().st_size if path_obj.exists() else 0
        except Exception:
            cur_bytes = 0

        if self._initial_file_bytes is None and path_obj.exists():
            self._initial_file_bytes = cur_bytes
        self._last_file_bytes = cur_bytes

        size_mb = cur_bytes / (1024 * 1024)
        delta_mb = (cur_bytes - self._initial_file_bytes) / (1024 * 1024) if self._initial_file_bytes is not None else 0.0
        if abs(delta_mb) >= 0.01:
            sign = "+" if delta_mb > 0 else ""
            delta_txt = f"{sign}{delta_mb:.2f} megabytes" if self._is_landscape else f"{sign}{delta_mb:.2f} megabytes since launch"
        else:
            delta_txt = "No size change" if self._is_landscape else "No size change since launch"

        offset = int(getattr(self.reader, "offset", 0) or 0)
        snap = self.latest_snap or {}
        raw_stats = snap.get("scan_stats") or getattr(self.reader, "last_scan_stats", {}) or {}
        reader_stats = getattr(self.reader, "last_scan_stats", {}) or {}
        for candidate_stats in (raw_stats, reader_stats):
            if int(candidate_stats.get("bytes_read", 0) or 0) > 0 or int(candidate_stats.get("magic_matches", 0) or 0) > 0:
                self._last_active_scan_stats = dict(candidate_stats)
                break
        stats = self._last_active_scan_stats if self._last_active_scan_stats else raw_stats
        b_read = int(stats.get("bytes_read", 0) or 0)
        b_parsed = int(stats.get("bytes_parsed", 0) or 0)
        m_hits = int(stats.get("magic_matches", 0) or 0)
        scan_ms = float(raw_stats.get("scan_ms", stats.get("scan_ms", 0.0)) or 0.0)

        added = int(snap.get("new_blocks", 0) or 0)
        win_cnt = int(snap.get("window_blocks_count", 0) or 0)

        if self.has_error:
            mode_txt = f"Waiting for {path_obj.name}"
        elif self.wallet_offline:
            mode_txt = f"Stream paused ({path_obj.name} • wallet closed)"
        elif added > 0 and self._scan_count > 1:
            mode_txt = f"+{added} new blocks in {path_obj.name}"
        elif win_cnt > 0:
            mode_txt = f"{win_cnt} window blocks in {path_obj.name}"
        else:
            mode_txt = f"Reading {path_obj.name}"

        top_staker_share = str(snap.get("top_staker_share_pct") or "0%")
        magic_hex = str(snap.get("magic_hex") or f"0x{self.reader.magic_bytes.hex()}")

        if self._is_landscape:
            hdr_word = "header matched" if m_hits == 1 else "headers matched"
            line_1 = (
                f"{mode_txt} • {self._last_scan_clock} ({scan_ms:.1f} ms) • "
                f"Read {b_read:,} bytes • {m_hits:,} {hdr_word}"
            )
            line_2 = (
                f"File {size_mb:.2f} megabytes ({delta_txt}) • Offset {offset:,} bytes • Magic {magic_hex}"
            )
            line_3 = (
                f"Median gap {snap.get('median_interval_fmt', 'Steady')} • "
                f"Interval spread ±{snap.get('jitter_sd_fmt', 'Steady')}"
            )
            line_4 = (
                f"Gini {snap.get('gini_str', '0.00')} • "
                f"Largest output {snap.get('max_to_median_str', 'Steady').replace(' times', '×')} median • "
                f"{snap.get('utxos_per_hour_str', 'Steady')}"
            )
            tot_in = int(snap.get("total_inputs", 0) or 0)
            tot_out = int(snap.get("total_utxos", 0) or 0)
            line_5 = (
                f"Window wire flow: {tot_in:,} inputs → {tot_out:,} outputs • "
                f"Top staker mined {top_staker_share}"
            )
            line_6 = self._format_block_bounds_line(snap.get("window_blocks") or [])
            newest_blk = (snap.get("latest_blocks") or [None])[0]
            line_7 = self._format_latest_block_proof_line(newest_blk)
        else:
            line_1 = (
                f"{mode_txt} • Checked {self._last_scan_clock} in {scan_ms:.1f} ms • "
                f"Read {b_read:,} bytes • Parsed {b_parsed:,} bytes • {m_hits} headers matched"
            )
            line_2 = (
                f"File size {size_mb:.2f} megabytes ({delta_txt}) • Read position {offset:,} bytes • "
                f"Wire magic {magic_hex}"
            )
            line_3 = (
                f"Median block interval {snap.get('median_interval_fmt', 'Steady')} • "
                f"Gini Coefficient {snap.get('gini_str', '0.00')} • "
                f"Largest single staker mined {top_staker_share} of staked blocks"
            )
            line_4 = ""
            line_5 = ""
            line_6 = ""
            line_7 = ""

        formatted_1 = _clean_no_digit_run(line_1)
        formatted_2 = _clean_no_digit_run(line_2)
        formatted_3 = _clean_no_digit_run(line_3)
        formatted_4 = _clean_no_digit_run(line_4)
        formatted_5 = _clean_no_digit_run(line_5)
        formatted_6 = _clean_no_digit_run(line_6)
        formatted_7 = _clean_no_digit_run(line_7)

        if formatted_1 != self.last_proof_line_1:
            self.last_proof_line_1 = formatted_1
            self.raw_line_1_var.set(formatted_1)
        if formatted_2 != self.last_proof_line_2:
            self.last_proof_line_2 = formatted_2
            self.raw_line_2_var.set(formatted_2)
        if formatted_3 != self.last_proof_line_3:
            self.last_proof_line_3 = formatted_3
            self.raw_line_3_var.set(formatted_3)
        if self._is_landscape and formatted_4 != self.last_proof_line_4:
            self.last_proof_line_4 = formatted_4
            self.raw_line_4_var.set(formatted_4)
        if self._is_landscape and formatted_5 != self.last_proof_line_5:
            self.last_proof_line_5 = formatted_5
            self.raw_line_5_var.set(formatted_5)
        if self._is_landscape and formatted_6 != self.last_proof_line_6:
            self.last_proof_line_6 = formatted_6
            self.raw_line_6_var.set(formatted_6)
        if self._is_landscape and formatted_7 != self.last_proof_line_7:
            self.last_proof_line_7 = formatted_7
            self.raw_line_7_var.set(formatted_7)

    def _compute_top_activity_tier(
        self, age_sec: float | None, recent_1h: int, blocks_per_hour: float, added: int
    ) -> tuple[str, str, str]:
        """Classify top status left word, right activity/inactivity tier, and lamp palette."""
        if self._surge_flash_ticks > 0 or (added > 0 and self._scan_count > 1):
            return "LIVE", "SURGE", "surge"
        if recent_1h >= 6 or blocks_per_hour >= 6.0:
            return "LIVE", "HIGH VELOCITY", "active"
        if recent_1h >= 2 or blocks_per_hour >= 2.0:
            return "LIVE", "ACTIVE", "active"
        if age_sec is not None and age_sec < 3600.0:
            return "LIVE", "FRESH BLOCK", "active"
        if age_sec is None or age_sec < 3 * 3600.0:
            return "STAKING", "STEADY", "steady"
        if age_sec < 12 * 3600.0:
            return "STAKING", "QUIET", "quiet"
        if age_sec < 48 * 3600.0:
            return "STAKING", "DORMANT", "dormant"
        return "STAKING", "DEEP SLEEP", "sleep"

    def _set_health_indicator(
        self, state: str, left_word: str, right_tier: str, tier_mode: str = "steady"
    ) -> None:
        self.has_error = state not in {"ok", "warn"}
        self.is_live_active = not self.has_error and not self.wallet_offline
        self._top_tier_mode = tier_mode

        palettes: dict[str, tuple[str, str, str]] = {
            "error": ("#f87171", "#ef4444", "#7f1d1d"),
            "surge": (FLASH_GOLD, ORANGE_BRIGHT, ORANGE_MAIN),
            "active": (GREEN_OK, GREEN_OK, GREEN_OK),
            "steady": (GREEN_OK, GREEN_OK, GREEN_OK),
            "quiet": (ORANGE_BRIGHT, ORANGE_MAIN, ORANGE_MAIN),
            "dormant": (AMBER_WARN, "#b45309", "#92400e"),
            "sleep": (SLATE_IDLE, "#64748b", BORDER_SUBTLE),
        }
        c_on, c_off, halo = palettes.get(tier_mode if not self.has_error else "error", palettes["steady"])
        self._top_core_on = c_on
        self._top_core_off = c_off
        self._top_halo_col = halo

        combined = f"{left_word} • {right_tier}"
        if combined != self.last_status_label:
            self.last_status_label = combined
            self.lbl_top_left.config(text=left_word)
            self.lbl_top_right.config(text=right_tier)

        active_col = c_on if self.pulse_on else c_off
        self.lbl_top_left.config(fg=active_col)
        self.lbl_top_right.config(fg=active_col)
        self._draw_top_lamp(active_col, halo, intense=(tier_mode in {"surge", "active"}))

    def _set_wallet_offline_mode(self) -> None:
        """Pause live block streaming cleanly when the bitconnectCoin desktop wallet closes."""
        was_offline = self.wallet_offline
        self.wallet_offline = True
        self._last_scan_clock = datetime.now().strftime("%H:%M:%S")
        self._update_sync_badge("offline")
        self._set_health_indicator("ok", "WALLET", "OFFLINE", "sleep")
        if self._celebration_step <= 0 and not self._replay_active:
            self._active_event_badge = "WALLET PAUSED"
            self.lbl_event_pill.config(text="WALLET PAUSED", bg=SURFACE_ELEVATED, fg=SLATE_IDLE)
            self._draw_beacon(SLATE_IDLE, BORDER_SUBTLE, surge=False)
        if not was_offline:
            self._set_event_note("bitconnectCoin wallet closed • live stream paused")
        self._refresh_raw_proof()

    def _choose_file(self) -> None:
        self._stop_replay(restore_live=False)
        chosen = filedialog.askopenfilename(
            title="Choose bitconnectCoin blk*.dat file",
            filetypes=[("bitconnectCoin Blockchain Data", "blk*.dat"), ("All Files", "*.*")],
        )
        if not chosen:
            return
        try:
            chosen_path = Path(chosen)
            self._initial_file_bytes = None
            self._last_file_bytes = None
            self._pinned_block_index = None
            self.reader.set_path(chosen_path, persist=False)
            self._register_snapshot_path(chosen_path)
            self._set_event_note(f"Loaded {chosen_path.name}")
            self.trigger_poll(force_tail_jump=True, allow_when_offline=True)
        except Exception as exc:
            self._set_health_indicator("error", "STAKING", "SELECT DATA FILE", "error")
            messagebox.showinfo("Data File Notice", str(exc))

    def trigger_poll(self, force_tail_jump: bool = False, allow_when_offline: bool = False) -> None:
        if self.busy:
            return

        self.busy = True
        self._scan_count += 1
        if force_tail_jump:
            self._stop_replay(restore_live=False)
            self.lbl_status.config(text="Reading...", fg=FG_MUTED)

        def _worker() -> None:
            try:
                file_grew = False
                try:
                    p = Path(self.reader.path)
                    if p.exists() and p.stat().st_size != self.reader.offset:
                        file_grew = True
                except Exception:
                    pass

                wallet_running = True if file_grew else self._is_bcc_wallet_running()
                if not wallet_running and not allow_when_offline:
                    self.after(0, self._finish_offline_poll)
                    return
                snap = self.reader.poll_latest(force_tail_jump=force_tail_jump)
                self.after(0, lambda: self._apply_snapshot(snap, None, wallet_running=wallet_running))
            except Exception as exc:
                self.after(0, lambda: self._apply_snapshot(None, str(exc), wallet_running=True))

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_offline_poll(self) -> None:
        self.busy = False
        self._set_wallet_offline_mode()

    def _apply_snapshot(
        self, snap: dict | None, err: str | None, wallet_running: bool = True
    ) -> None:
        self.busy = False
        self.wallet_offline = not wallet_running
        self._last_scan_clock = datetime.now().strftime("%H:%M:%S")

        if err:
            self.is_desynced = False
            self.desync_reason = f"WAITING FOR DATA FILE • {err}"
            self._set_health_indicator("error", "STAKING", "SELECT DATA FILE", "error")
            self._update_sync_badge("err")
            self._set_event_note("Data file not found yet")
            self.metric_vars["age"].set("Waiting for local data file")
            self.metric_vars["continuity"].set("Local reader active • waiting for data file")
            self.metric_vars["gaps"].set("Steady")
            self.metric_vars["density"].set("Ready to read blocks")
            self.metric_vars["issuance"].set("0.00 BCC • ~0.0000 BCC per block")
            self.metric_vars["diff"].set("Standard Proof of Stake")
            self.metric_vars["avg_txs"].set("0.0 total per block (0.0 user transfers)")
            self.metric_vars["pos_share"].set("Proof of Stake ready")
            self.metric_vars["largest_out"].set("0.0000 BCC")
            self.metric_vars["smallest_out"].set("0.00000000 BCC")
            if self._is_landscape:
                self.metric_vars["reward_split"].set("0.00 BCC PoS • 0.00 BCC PoW")
                self.metric_vars["outlook"].set("~0.00 BCC per output • awaiting blocks")
                self.metric_vars["payload"].set("0 bytes per block")
                self.metric_vars["protocol"].set("version 3 • standard")
            self._refresh_raw_proof()
            return

        if not snap or snap.get("window_blocks_count", 0) == 0:
            self.is_desynced = False
            self.desync_reason = "STAKING • STEADY"
            if self.wallet_offline:
                self._set_health_indicator("ok", "WALLET", "OFFLINE", "sleep")
                self._update_sync_badge("offline")
            else:
                self._set_health_indicator("ok", "STAKING", "STEADY", "steady")
                self._update_sync_badge("ok")
            self._set_event_note("Checked file • awaiting blocks")
            self.metric_vars["age"].set("Reading local blockchain history...")
            self.metric_vars["continuity"].set("Local history intact • Proof of Stake cadence normal")
            self.metric_vars["gaps"].set("Steady")
            self.metric_vars["density"].set("Ready to read blocks")
            self.metric_vars["issuance"].set("0.00 BCC • ~0.0000 BCC per block")
            self.metric_vars["diff"].set("Standard Proof of Stake")
            self.metric_vars["avg_txs"].set("0.0 total per block (0.0 user transfers)")
            self.metric_vars["pos_share"].set("Proof of Stake ready")
            self.metric_vars["largest_out"].set("0.0000 BCC")
            self.metric_vars["smallest_out"].set("0.00000000 BCC")
            if self._is_landscape:
                self.metric_vars["reward_split"].set("0.00 BCC PoS • 0.00 BCC PoW")
                self.metric_vars["outlook"].set("~0.00 BCC per output • awaiting blocks")
                self.metric_vars["payload"].set("0 bytes per block")
                self.metric_vars["protocol"].set("version 3 • standard")
            self._refresh_raw_proof()
            return

        prev_age_sec = (
            (time.time() - float(self.latest_snap["last_block_ts"]))
            if self.latest_snap and self.latest_snap.get("last_block_ts")
            else None
        )
        prev_diff_txt = self.latest_snap.get("last_difficulty_fmt") if self.latest_snap else None
        self.latest_snap = snap

        added = int(snap.get("new_blocks", 0) or 0)
        recent_1h = int(snap.get("recent_1h_blocks", 0) or 0)
        win_cnt = int(snap.get("window_blocks_count", 0) or 0)
        comp_cnt = int(snap.get("complete_blocks_count", win_cnt) or win_cnt)
        try:
            bph_val = float(snap.get("blocks_per_hour", 0.0) or 0.0)
        except ValueError:
            bph_val = 0.0

        newest_slice = snap.get("latest_blocks") or []
        new_slice = newest_slice[:added] if added > 0 else []
        newest_block_out = float(new_slice[0].get("value_out", 0.0) or 0.0) if new_slice else 0.0
        has_whale_in_new = any(float(b.get("value_out", 0.0) or 0.0) >= 1000.0 for b in new_slice)
        has_golden_in_new = any(bool(b.get("golden_hash")) for b in new_slice)
        has_user_tx_in_new = any(
            int(b.get("tx_count", 1) or 1) > (2 if b.get("stake_block") else 1) for b in new_slice
        )
        has_sub_second_flurry = added >= 2 and any(
            "under 1 second" in str(b.get("interval_fmt", "")) for b in new_slice
        )
        has_rapid_burst = added >= 2 and any(
            "second" in str(b.get("interval_fmt", "")) for b in new_slice
        )
        diff_shifted = bool(prev_diff_txt and prev_diff_txt != snap.get("last_difficulty_fmt"))

        largest_raw = str(snap.get("largest_recent_utxo") or "0").replace(" BCC", "").replace(",", "")
        try:
            largest_val = float(largest_raw)
        except ValueError:
            largest_val = 0.0

        major_surge = (
            added > 0
            and self._scan_count > 1
            and (
                (prev_age_sec is not None and prev_age_sec >= 1800.0)
                or has_whale_in_new
                or has_golden_in_new
                or newest_block_out >= 1000.0
                or largest_val >= 1000.0
                or has_sub_second_flurry
                or added >= 3
            )
        )

        if added > 0 and self._scan_count > 1:
            if self._replay_active:
                self._stop_replay(restore_live=False)
            hl_keys: set[str] = {"age", "issuance", "pos_share"}
            if has_sub_second_flurry:
                event_label = f"SUB-SECOND FLURRY (+{added})"
                hl_keys.update({"continuity", "gaps", "density"})
            elif has_golden_in_new:
                event_label = "GOLDEN KERNEL HASH"
                hl_keys.update({"diff", "pos_share"})
            elif has_whale_in_new or newest_block_out >= 1000.0:
                event_label = "WHALE STAKE"
                hl_keys.add("largest_out")
            elif prev_age_sec is not None and prev_age_sec >= 3600.0:
                event_label = "CHAIN AWAKENED"
                hl_keys.update({"continuity", "gaps"})
            elif has_rapid_burst:
                event_label = "RAPID BURST"
                hl_keys.update({"continuity", "gaps"})
            elif has_user_tx_in_new:
                event_label = "TRANSFER WAVE"
                hl_keys.update({"avg_txs", "density"})
            elif diff_shifted:
                event_label = "DIFFICULTY SHIFT"
                hl_keys.add("diff")
            else:
                event_label = "LIVE • SURGE"

            self._surge_flash_ticks = 10 if major_surge else 6
            self._set_event_note(f"{event_label} • +{added} new blocks")
            self._start_surge_celebration(
                cycles=12 if major_surge else 8,
                event_badge=event_label,
                highlight_keys=hl_keys,
            )
        elif self._scan_count == 1:
            self._set_event_note(f"Loaded {win_cnt} window blocks")

        last_ts = snap.get("last_block_ts")
        age_sec = (time.time() - last_ts) if last_ts else None
        old_block = age_sec is not None and age_sec >= DESYNC_AGE_SEC

        if self.wallet_offline:
            self._set_health_indicator("ok", "WALLET", "OFFLINE", "sleep")
            self._update_sync_badge("offline")
            if self._celebration_step <= 0 and not self._replay_active:
                self._active_event_badge = "WALLET PAUSED"
                self.lbl_event_pill.config(text="WALLET PAUSED", bg=SURFACE_ELEVATED, fg=SLATE_IDLE)
        else:
            left_word, right_tier, tier_mode = self._compute_top_activity_tier(
                age_sec, recent_1h, bph_val, added
            )
            self._set_health_indicator("ok", left_word, right_tier, tier_mode)
            self._update_sync_badge("ok")
            if self._celebration_step <= 0 and not self._replay_active:
                self._active_event_badge = "MONITORING"
                self.lbl_event_pill.config(text="MONITORING", bg=SURFACE_ELEVATED, fg=FG_MUTED)

        self.is_desynced = False
        self.desync_reason = f"BEYOND THREE-WEEK WINDOW • {format_age(age_sec)}" if old_block else "CURRENT"

        if not self._replay_active:
            self._sync_live_ages_and_pace(time.time())

            fast_gap = snap.get("min_interval_fmt") or "Steady"
            slow_gap = snap.get("max_interval_fmt") or "Steady"
            max_flurry = int(snap.get("max_flurry_blocks", 1) or 1)
            flurry_note = f" ({max_flurry}-block flurry)" if max_flurry >= 2 else ""
            self.metric_vars["gaps"].set(f"fastest {fast_gap}{flurry_note} • slowest {slow_gap}")

            utxo_per_tx = snap.get("utxos_per_tx")
            peak_txs = snap.get("max_txs_in_block")
            multi_pct = snap.get("multi_tx_share_pct")
            if utxo_per_tx is not None and peak_txs is not None:
                if self._is_landscape:
                    multi_str = f" • {multi_pct:.0f}% multi-tx" if multi_pct is not None else ""
                    self.metric_vars["density"].set(
                        f"{utxo_per_tx} outputs per transaction • peak {peak_txs} per block{multi_str}"
                    )
                else:
                    multi_str = f" • {multi_pct:.0f}% multi-transaction" if multi_pct is not None else ""
                    self.metric_vars["density"].set(
                        f"{utxo_per_tx} outputs per active transaction • peak {peak_txs} per block{multi_str}"
                    )
            else:
                self.metric_vars["density"].set(f"{snap.get('utxos_per_block', '1.0')} outputs per block")

            win_vol = snap.get("window_issued_bcc") or "0.00 BCC"
            avg_blk = snap.get("avg_reward_per_block_bcc") or "0.0000 BCC"
            self.metric_vars["issuance"].set(f"{win_vol} • ~{avg_blk} per block")

            diff_txt = snap["last_difficulty_fmt"]
            diff_delta = snap.get("diff_delta_str")
            if diff_delta and diff_delta != "Steady":
                diff_txt = f"{diff_txt} ({diff_delta})"
            max_z = int(snap.get("max_zero_bits", 0) or 0)
            z_note = f" • best hash {max_z} zero bits" if max_z > 0 else ""
            self.metric_vars["diff"].set(f"{diff_txt}{z_note}")

            user_tx_str = snap.get("user_txs_per_block", "0.0")
            self.metric_vars["avg_txs"].set(
                f"{snap['avg_txs_per_block']} total per block ({user_tx_str} user transfers)"
            )

            split_pct = snap.get("coinstake_split_pct", "0%")
            uniq_stakers = int(snap.get("unique_stakers", 0) or 0)
            staker_note = f" • {uniq_stakers} active stakers" if uniq_stakers > 0 else ""
            self.metric_vars["pos_share"].set(
                f"{snap['stake_share_pct']}% Proof of Stake ({snap['stake_blocks_in_window']} of {comp_cnt}) • {split_pct} splits{staker_note}"
            )
            self.metric_vars["largest_out"].set(snap["largest_recent_utxo"])
            self.metric_vars["smallest_out"].set(snap["smallest_recent_utxo"])

            if self._is_landscape:
                stk_bcc = snap.get("stake_reward_bcc", "0.00 BCC")
                min_bcc = snap.get("mined_reward_bcc", "0.00 BCC")
                self.metric_vars["reward_split"].set(f"{stk_bcc} PoS • {min_bcc} PoW")
                if age_sec is not None:
                    self.metric_vars["outlook"].set(self._compute_pace_outlook_str(snap, age_sec))
                avg_pb = snap.get("avg_payload_bytes", "0 bytes")
                b_pu = snap.get("bytes_per_utxo", "0 bytes")
                self.metric_vars["payload"].set(f"~{avg_pb} per block • ~{b_pu} per output")
                self.metric_vars["protocol"].set(
                    f"{snap.get('version_summary', 'version 3')} • {snap.get('last_nonce_hex', '0x00000000')}"
                )

            tiers = snap.get("size_tiers", [])
            pcts = [float(tiers[i]["pct"]) if i < len(tiers) else 0.0 for i in range(len(self.tier_widgets))]
            self._set_tier_targets(pcts, hit_blocks=added, celebrate_all=major_surge)

            self._tape_blocks = list(snap.get("block_strip") or snap.get("latest_blocks") or [])[:STREAM_TAPE_BLOCKS]
            if self._pinned_block_index is not None and self._pinned_block_index >= len(self._tape_blocks):
                self._pinned_block_index = None
            self._tape_flash_count = (
                min(len(self._tape_blocks), max(added, 3 if major_surge else 1))
                if (added > 0 and self._scan_count > 1)
                else 0
            )
            self._render_block_tape()

        self._refresh_raw_proof()

    def _auto_poll_loop(self) -> None:
        self.trigger_poll(force_tail_jump=False, allow_when_offline=False)
        self.after(POLL_INTERVAL_MS, self._auto_poll_loop)

    def _live_tick_loop(self) -> None:
        prev_pulse = self.pulse_on
        self.pulse_on = not self.pulse_on
        if self.pulse_on != prev_pulse and self._celebration_step <= 0 and not self._replay_active:
            if self.has_error:
                self._draw_beacon("#f87171", "#7f1d1d", surge=False)
            elif self.wallet_offline:
                self._draw_beacon(SLATE_IDLE, BORDER_SUBTLE, surge=False)
            else:
                self._draw_beacon(ORANGE_BRIGHT, ORANGE_MAIN, surge=False)

        if self._surge_flash_ticks > 0:
            self._surge_flash_ticks -= 1

        if self._celebration_step <= 0 and not self._replay_active:
            active_col = self._top_core_on if self.pulse_on else self._top_core_off
            self.lbl_top_left.config(fg=active_col)
            self.lbl_top_right.config(fg=active_col)
            self._draw_top_lamp(
                active_col,
                self._top_halo_col,
                intense=(self._top_tier_mode in {"surge", "active"}),
            )

        if self.latest_snap and self.latest_snap.get("last_block_ts") and not self._replay_active:
            now_ts = time.time()
            self._sync_live_ages_and_pace(now_ts)
            age_s = max(0.0, now_ts - float(self.latest_snap["last_block_ts"]))
            if self._celebration_step <= 0 and not self.has_error and not self.wallet_offline:
                recent_1h = int(self.latest_snap.get("recent_1h_blocks", 0) or 0)
                try:
                    bph_val = float(self.latest_snap.get("blocks_per_hour", 0.0) or 0.0)
                except ValueError:
                    bph_val = 0.0
                left_word, right_tier, tier_mode = self._compute_top_activity_tier(
                    age_s, recent_1h, bph_val, 0
                )
                self._set_health_indicator("ok", left_word, right_tier, tier_mode)

        self.after(1000, self._live_tick_loop)

    def _globe_anim_loop(self) -> None:
        if self.globe_frames and not self.has_error and not self.wallet_offline:
            self.globe_idx = (self.globe_idx + 1) % len(self.globe_frames)
            if self.lbl_globe.winfo_ismapped():
                self.lbl_globe.config(image=self.globe_frames[self.globe_idx], text="")
        self.after(110, self._globe_anim_loop)


def main() -> None:
    app = BCCMiningWidget()
    app.mainloop()


if __name__ == "__main__":
    main()
