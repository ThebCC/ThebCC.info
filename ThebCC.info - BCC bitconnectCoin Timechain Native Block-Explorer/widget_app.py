from __future__ import annotations

import os
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk

if os.name == "nt":
    import msvcrt
else:
    import fcntl

from chain_reader import LiveLatestChainReader, default_blk_path, format_age_full, format_duration_full, get_profile

PROFILE_ID = "bcc"
LANGUAGE = "en"
REPO_URL = "https://github.com/ThebCC/ThebCC.info"
SETUP_URL = "https://github.com/bitconnectcoin/bitconnectcoin/tree/master/setup"
WINDOW_TITLE = "ThebCC.info - BCC bitconnectCoin Timechain Native Block-Explorer"
POLL_MS = 3000
SPLASH_MS = 3000

BG_WINDOW = "#3f3f3f"
BG_PANEL = "#2d2d2d"
BG_CARD = "#363636"
BG_INPUT = "#1b1b1b"
BORDER_ORANGE = "#f38b1c"
BORDER_ORANGE_BRIGHT = "#ffa938"
BORDER_ORANGE_DIM = "#8a5314"
BORDER_INSET = "#525252"
FG_PRIMARY = "#ffffff"
FG_MUTED = "#d4d4d8"
ACCENT_ORANGE = "#f38b1c"
ACCENT_ORANGE_HOVER = "#ffa938"

# Smooth vertical blockstream gradient: lightest at row 0, stepping down steadily
STREAM_GRADIENT_ROWS = [
    "#f38b1c",
    "#cc7014",
    "#a65910",
    "#82440c",
    "#623309",
    "#472507",
    "#321a05",
    "#241304",
    "#1b0e03",
    "#150b02",
]

UI_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "default_header_info": "Read-only file stream in memory • Zero RPC",
        "search_label": "Search:",
        "find_btn": "Find",
        "stop_btn": "Stop",
        "stream_hint": "Newest block appears lightest at the top and steps down into deeper amber.",
        "col_height": "Height",
        "col_time": "Time",
        "col_age": "Age",
        "col_kind": "Kind",
        "inspector_title": "BLOCK INSPECTOR",
        "unpin_btn": "Unpin",
        "copy_hash_btn": "Copy Hash",
        "next_btn": "Next Block",
        "prev_btn": "Previous Block",
        "update_btn": "Update Now",
        "recheck_btn": "Recheck",
        "choose_btn": "Choose File",
        "snapshots_btn": "Snapshots",
        "synced_label": "Synced",
        "offline_label": "No Node Sync",
        "no_data_label": "No Data",
    }
}


def _tr(key: str, lang: str = LANGUAGE) -> str:
    pack = UI_STRINGS.get(lang) or UI_STRINGS["en"]
    return pack.get(key) or UI_STRINGS["en"].get(key, key)


def _plural_txt(n: int, singular: str, plural: str) -> str:
    return f"{n:,} {singular if abs(n) == 1 else plural}"


def _fit_text_to_px(text: str, font_obj: tkfont.Font, max_px: int) -> str:
    if max_px <= 24 or not text:
        return text
    try:
        if font_obj.measure(text) <= max_px:
            return text
        ellipsis = "..."
        ell_w = font_obj.measure(ellipsis)
        if ell_w >= max_px:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if font_obj.measure(text[:mid]) + ell_w <= max_px:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip() + ellipsis if lo > 0 else text
    except Exception:
        return text


def _probe_wallet_online(blk_path: Path) -> bool:
    """
    Zero-RPC, zero-write OS handle check.
    Returns True if a local node/wallet process currently holds an active lock on
    .lock or blk0001.dat. Never writes or modifies any file.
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


def _draw_soft_rect(
    cv: tk.Canvas,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    r: float = 9.0,
    fill: str = "",
    outline: str = "",
    width: float = 1.0,
) -> int:
    """Rectangular shape with softened corners matching previous widgets."""
    w = max(4.0, x1 - x0)
    h = max(4.0, y1 - y0)
    rad = max(0.0, min(float(r), w / 3.0, h / 2.2))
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
    return cv.create_polygon(pts, smooth=True, splinesteps=10, fill=fill, outline=outline, width=width)


class RAMExplorerState:
    """100% volatile in-memory state. Never writes files or uses RPC."""

    def __init__(self) -> None:
        self.last_seen_tip: int | None = None
        self.latest_tip_note: str = "Awaiting local read-only block data..."
        self.latest_snap: dict = {}
        self.loaded_files: list[Path] = []
        self.file_cycle_idx: int = 0
        self.has_data: bool = False
        self.wallet_online: bool = False

    def register_file(self, path: Path) -> None:
        resolved = Path(path).resolve()
        if resolved not in self.loaded_files:
            self.loaded_files.append(resolved)
        self.file_cycle_idx = self.loaded_files.index(resolved)
        self.has_data = False
        self.wallet_online = _probe_wallet_online(resolved)

    def next_snapshot_file(self) -> Path | None:
        if len(self.loaded_files) <= 1:
            return None
        self.file_cycle_idx = (self.file_cycle_idx + 1) % len(self.loaded_files)
        return self.loaded_files[self.file_cycle_idx]

    def refresh_wallet_state(self, path: Path) -> tuple[bool, bool, str]:
        online = _probe_wallet_online(path)
        self.wallet_online = online
        if not self.has_data:
            return False, online, f"No block window loaded from {path.name}"
        if online:
            return True, True, f"Node sync active • Read-only block stream from {path.name}"
        return True, False, f"No active node • Read-only block stream from {path.name}"

    def ingest_snapshot(self, snap: dict) -> bool:
        self.latest_snap = snap
        win_cnt = int(snap.get("window_blocks_count", 0) or 0)
        self.has_data = win_cnt > 0
        tip_h = int(snap.get("tip_height", 0) or 0)
        newest = snap.get("newest_block") or {}
        arrived = False

        if tip_h > 0:
            tx_cnt = int(newest.get("tx_count", 0) or 0)
            in_cnt = int(newest.get("in_count", 0) or 0)
            utxo_cnt = int(newest.get("utxo_count", 0) or 0)
            if self.last_seen_tip is None:
                self.last_seen_tip = tip_h
                self.latest_tip_note = (
                    f"Latest block carries {_plural_txt(tx_cnt, 'transaction', 'transactions')} "
                    f"({_plural_txt(in_cnt, 'input', 'inputs')} to {_plural_txt(utxo_cnt, 'output', 'outputs')})."
                )
            elif tip_h > self.last_seen_tip:
                delta = tip_h - self.last_seen_tip
                self.last_seen_tip = tip_h
                arrived = True
                self.latest_tip_note = (
                    f"{_plural_txt(delta, 'new block', 'new blocks')} appended — "
                    f"latest carries {_plural_txt(tx_cnt, 'transaction', 'transactions')} "
                    f"({_plural_txt(in_cnt, 'input', 'inputs')} to {_plural_txt(utxo_cnt, 'output', 'outputs')})."
                )

        return arrived


class SoftRectCompatPill(tk.Canvas):
    """Soft-cornered rectangle pill: Compatible With [BC1.png] BCC [BC2.png] BCC (1.0px border)."""

    def __init__(self, parent: tk.Widget, base_dir: Path, ticker: str, hint_cb: object) -> None:
        super().__init__(
            parent,
            width=296,
            height=26,
            bg=BG_PANEL,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.base_dir = base_dir
        self._imgs: list[tk.PhotoImage] = []
        self._hint_cb = hint_cb
        _draw_soft_rect(self, 1, 1, 294, 25, r=9.0, fill=BG_INPUT, outline=BORDER_ORANGE, width=1.0)
        self._place_content(ticker)
        hint_text = f"Compatible with bitconnectCoin official wallet setup releases — {SETUP_URL}"
        self.bind("<Button-1>", lambda _e: webbrowser.open(SETUP_URL))
        self.bind("<Enter>", lambda _e: self._hint_cb(hint_text))  # type: ignore[operator]
        self.bind("<Leave>", lambda _e: self._hint_cb(""))  # type: ignore[operator]

    def _load_thumb(self, stem: str, size: int = 15) -> tk.PhotoImage | None:
        for ext in (".png", ".PNG", ".webp"):
            p = self.base_dir / f"{stem}{ext}"
            if not p.exists():
                continue
            try:
                from PIL import Image, ImageTk  # type: ignore

                im = Image.open(p).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
                tk_im = ImageTk.PhotoImage(im)
                self._imgs.append(tk_im)
                return tk_im
            except Exception:
                if p.suffix.lower() == ".png":
                    try:
                        tk_im = tk.PhotoImage(file=str(p))
                        scale = max(1, min(tk_im.width(), tk_im.height()) // size)
                        if scale > 1:
                            tk_im = tk_im.subsample(scale, scale)
                        self._imgs.append(tk_im)
                        return tk_im
                    except Exception:
                        pass
        return None

    def _place_content(self, ticker: str) -> None:
        inner = tk.Frame(self, bg=BG_INPUT, cursor="hand2")
        hint_text = f"Compatible with bitconnectCoin official wallet setup releases — {SETUP_URL}"
        inner.bind("<Button-1>", lambda _e: webbrowser.open(SETUP_URL))
        inner.bind("<Enter>", lambda _e: self._hint_cb(hint_text))  # type: ignore[operator]
        inner.bind("<Leave>", lambda _e: self._hint_cb(""))  # type: ignore[operator]

        lbl_prefix = tk.Label(
            inner,
            text="Compatible With",
            bg=BG_INPUT,
            fg=FG_PRIMARY,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
        )
        lbl_prefix.pack(side="left", padx=(0, 5))
        lbl_prefix.bind("<Button-1>", lambda _e: webbrowser.open(SETUP_URL))

        for stem in ("BC1", "BC2"):
            thumb = self._load_thumb(stem, 15)
            if thumb is not None:
                ic_lbl = tk.Label(inner, image=thumb, bg=BG_INPUT, cursor="hand2")
                ic_lbl.pack(side="left", padx=(2, 2))
                ic_lbl.bind("<Button-1>", lambda _e: webbrowser.open(SETUP_URL))

            t_lbl = tk.Label(
                inner,
                text=ticker,
                bg=BG_INPUT,
                fg=ACCENT_ORANGE,
                font=("Segoe UI", 8, "bold"),
                cursor="hand2",
            )
            t_lbl.pack(side="left", padx=(0, 5))
            t_lbl.bind("<Button-1>", lambda _e: webbrowser.open(SETUP_URL))

        self.create_window(148, 13, window=inner, anchor="center")


class SyncStatusBadge(tk.Frame):
    """Single combined widget locking sync/node status text and globe together."""

    def __init__(self, parent: tk.Widget, planet_frames: list[tk.PhotoImage], hint_cb: object) -> None:
        super().__init__(parent, bg=BG_PANEL, padx=6, pady=2)
        self._frames = planet_frames
        self._idx = 0
        self._pulse_ticks = 0
        self._is_synced_active = False
        self._hint_cb = hint_cb
        self._hint_text = "No active node on block stream"

        self.lbl_text = tk.Label(
            self,
            text=_tr("no_data_label"),
            bg=BG_PANEL,
            fg=FG_MUTED,
            font=("Segoe UI", 9, "bold"),
        )
        self.lbl_text.pack(side="left")

        init_img = self._frames[0] if self._frames else None
        self.lbl_globe = tk.Label(self, image=init_img, bg=BG_PANEL)  # type: ignore[arg-type]
        self._globe_visible = False

        for w in (self, self.lbl_text, self.lbl_globe):
            w.bind("<Enter>", lambda _e: self._hint_cb(self._hint_text))  # type: ignore[operator]
            w.bind("<Leave>", lambda _e: self._hint_cb(""))  # type: ignore[operator]

    def _set_globe_visible(self, visible: bool) -> None:
        if visible and not self._globe_visible:
            self.lbl_text.pack_configure(side="left", padx=(0, 5))
            self.lbl_globe.pack(side="left")
            self._globe_visible = True
        elif not visible and self._globe_visible:
            self.lbl_globe.pack_forget()
            self.lbl_text.pack_configure(side="left", padx=(0, 0))
            self._globe_visible = False

    def set_wallet_state(self, has_data: bool, wallet_online: bool, detail_hint: str) -> None:
        self._hint_text = detail_hint
        if not has_data:
            self._is_synced_active = False
            self._pulse_ticks = 0
            self.lbl_text.configure(text=_tr("no_data_label"), fg=FG_MUTED)
            self._set_globe_visible(False)
        elif wallet_online:
            self._is_synced_active = True
            self.lbl_text.configure(text=_tr("synced_label"), fg=ACCENT_ORANGE)
            self._set_globe_visible(True)
        else:
            self._is_synced_active = False
            self._pulse_ticks = 0
            self.lbl_text.configure(text=_tr("offline_label"), fg=FG_MUTED)
            self._set_globe_visible(False)

    def trigger_arrival_lift(self) -> None:
        if not self._is_synced_active:
            return
        self._pulse_ticks = 14
        self.lbl_text.configure(text=_tr("synced_label"), fg=ACCENT_ORANGE_HOVER)

    def tick_animation(self) -> int:
        if not self._is_synced_active:
            return 160
        if self._pulse_ticks > 0:
            if self._frames:
                self._idx = (self._idx + 1) % len(self._frames)
                self.lbl_globe.configure(image=self._frames[self._idx])
            self._pulse_ticks -= 1
            if self._pulse_ticks == 0:
                self.lbl_text.configure(text=_tr("synced_label"), fg=ACCENT_ORANGE)
            return 65
        if self._frames:
            self._idx = (self._idx + 1) % len(self._frames)
            self.lbl_globe.configure(image=self._frames[self._idx])
        return 125


class BCCTimechainExplorerApp(tk.Tk):
    def __init__(self, blk_path: Path | None = None, profile_id: str = PROFILE_ID) -> None:
        super().__init__()
        self.withdraw()
        self.profile = get_profile(profile_id)
        self.ticker = str(self.profile["ticker"])
        self.title(WINDOW_TITLE)
        self.configure(bg=BG_WINDOW)
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass

        sw = max(640, self.winfo_screenwidth())
        sh = max(480, self.winfo_screenheight())
        self._win_w = min(1240, max(740, sw - 24))
        self._win_h = min(590, max(460, sh - 48))
        self.geometry(self._centered_geometry(self._win_w, self._win_h))
        self.minsize(740, 460)
        self.resizable(True, True)

        self.base_dir = Path(__file__).resolve().parent
        self.reader = LiveLatestChainReader(
            blk_path=blk_path or default_blk_path(profile_id),
            profile_id=profile_id,
        )
        self.state = RAMExplorerState()
        self.state.register_file(self.reader.path)

        self._blocks: list[dict] = []
        self._seq_to_block: dict[int, dict] = {}
        self._selected_seq: int | None = None
        self._pinned_block: dict | None = None
        self._rendered_inspector_key: tuple[int | None, str | None] | None = None
        self._raw_inspector_title: str = _tr("inspector_title")
        self._search_stop = threading.Event()
        self._search_busy = False
        self._poll_busy = False
        self._splash_done = False
        self._border_warm_ticks = 0
        self._resize_after_id: str | None = None
        self._default_header_info = _tr("default_header_info")
        self._raw_header_info = ""
        self._kpi_records: list[tuple[tk.Frame, tk.Label, tk.Label, str, str, str]] = []

        self._font_header_info = tkfont.Font(family="Segoe UI", size=8)
        self._font_insp_title = tkfont.Font(family="Segoe UI", size=8, weight="bold")
        self._font_kpi_main = tkfont.Font(family="Segoe UI", size=10, weight="bold")
        self._font_kpi_sub = tkfont.Font(family="Segoe UI", size=7)

        self._icon_img: tk.PhotoImage | None = None
        self._title_emblem_img: tk.PhotoImage | None = None
        self._planet_frames: list[tk.PhotoImage] = []
        self._splash_frames: list[tk.PhotoImage] = []
        self._splash_delays: list[int] = []
        self._splash_idx: int = 0
        self._splash_win: tk.Toplevel | None = None
        self._splash_mask: object = None

        self._apply_theme_styles()
        self._apply_bcc_icon()
        self._load_planet_frames()
        self._build_ui()
        self.sync_badge.set_wallet_state(False, False, f"Reading {self.reader.path.name}...")
        self.bind("<Configure>", self._on_window_resize, add="+")

        self._show_2s_soft_splash()
        self.after(80, lambda: self._trigger_async_poll(force_tail_jump=True))
        self.after(POLL_MS, self._poll_loop)
        self.after(1000, self._live_age_tick_loop)
        self.after(125, self._planet_loop)
        self.after(160, self._border_warm_loop)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _centered_geometry(self, width: int, height: int) -> str:
        self.update_idletasks()
        screen_w = max(640, self.winfo_screenwidth())
        screen_h = max(480, self.winfo_screenheight())
        w = min(width, max(320, screen_w - 16))
        h = min(height, max(240, screen_h - 32))
        pos_x = max(0, (screen_w - w) // 2)
        pos_y = max(0, (screen_h - h) // 2)
        return f"{w}x{h}+{pos_x}+{pos_y}"

    def _on_window_resize(self, event: tk.Event) -> None:
        if event.widget is not self:
            return
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except Exception:
                pass
        self._resize_after_id = self.after(45, self._apply_debounced_resize)

    def _apply_debounced_resize(self) -> None:
        self._resize_after_id = None
        self._refresh_header_info_text()
        self._refit_all_kpi_boxes()
        self._refit_tree_columns()
        self._refit_inspector_title()

    def _refresh_header_info_text(self) -> None:
        if not hasattr(self, "lbl_header_info"):
            return
        raw = self._raw_header_info.strip()
        msg = raw if raw else self._default_header_info
        color = ACCENT_ORANGE_HOVER if raw else FG_MUTED
        avail = max(80, self.lbl_header_info.winfo_width() - 8)
        self.lbl_header_info.configure(text=_fit_text_to_px(msg, self._font_header_info, avail), fg=color)

    def _refit_inspector_title(self) -> None:
        if not hasattr(self, "lbl_inspector_title") or not hasattr(self, "insp_hdr"):
            return
        btns_w = sum(b.winfo_reqwidth() + 3 for b in getattr(self, "_inspector_btns", []))
        avail = max(48, self.insp_hdr.winfo_width() - btns_w - 12)
        self.lbl_inspector_title.configure(text=_fit_text_to_px(self._raw_inspector_title, self._font_insp_title, avail))

    def _set_header_info(self, text: str) -> None:
        self._raw_header_info = text or ""
        self._refresh_header_info_text()

    def _bind_info(self, widget: tk.Widget, text: str) -> None:
        widget.bind("<Enter>", lambda _e, t=text: self._set_header_info(t), add="+")
        widget.bind("<Leave>", lambda _e: self._set_header_info(""), add="+")

    def _on_close(self) -> None:
        self._splash_done = True
        self._search_stop.set()
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except Exception:
                pass
            self._resize_after_id = None
        if self._splash_win is not None:
            try:
                self._splash_win.destroy()
            except Exception:
                pass
            self._splash_win = None
        self.destroy()

    def _apply_theme_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "BCC.Treeview",
            background=BG_INPUT,
            foreground=FG_PRIMARY,
            fieldbackground=BG_INPUT,
            bordercolor=BORDER_INSET,
            lightcolor=BG_CARD,
            darkcolor=BG_CARD,
            rowheight=20,
            font=("Segoe UI", 8),
        )
        style.configure(
            "BCC.Treeview.Heading",
            background=BG_CARD,
            foreground=ACCENT_ORANGE,
            bordercolor=BORDER_INSET,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
        )
        style.map(
            "BCC.Treeview",
            background=[("selected", BORDER_ORANGE_DIM)],
            foreground=[("selected", "#ffffff")],
        )

    def _apply_bcc_icon(self) -> None:
        """Use BCC.png as primary window icon and header emblem."""
        for name in ("BCC.png", "BCC.PNG", "bcc.png"):
            p = self.base_dir / name
            if not p.exists():
                continue
            try:
                from PIL import Image, ImageTk  # type: ignore

                pil_ico = Image.open(p).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
                self._icon_img = ImageTk.PhotoImage(pil_ico)
                self.iconphoto(True, self._icon_img)

                pil_hdr = Image.open(p).convert("RGBA").resize((24, 24), Image.Resampling.LANCZOS)
                self._title_emblem_img = ImageTk.PhotoImage(pil_hdr)
                return
            except Exception:
                try:
                    img = tk.PhotoImage(file=str(p))
                    self._icon_img = img
                    self.iconphoto(True, img)
                    self._title_emblem_img = img
                    return
                except Exception:
                    pass

    def _load_planet_frames(self) -> None:
        candidates = (
            self.base_dir / "bitconnectPlanet.webp",
            self.base_dir / "bitconnectPlanet.png",
            self.base_dir / "bitconnectPlanet.PNG",
        )
        for path in candidates:
            if not path.exists():
                continue
            try:
                from PIL import Image, ImageSequence, ImageTk  # type: ignore

                im = Image.open(path)
                raw_frames = [f.convert("RGBA").resize((18, 18), Image.Resampling.LANCZOS) for f in ImageSequence.Iterator(im)]
                if len(raw_frames) > 1:
                    self._planet_frames = [ImageTk.PhotoImage(fr) for fr in raw_frames]
                    return
                if raw_frames:
                    base_rgba = raw_frames[0]
                    self._planet_frames = [
                        ImageTk.PhotoImage(base_rgba.rotate(-angle, resample=Image.Resampling.BILINEAR))
                        for angle in range(0, 360, 20)
                    ]
                    return
            except Exception:
                if path.suffix.lower() == ".png":
                    try:
                        img = tk.PhotoImage(file=str(path))
                        scale = max(1, min(img.width(), img.height()) // 18)
                        if scale > 1:
                            img = img.subsample(scale, scale)
                        self._planet_frames = [img]
                        return
                    except Exception:
                        pass

    def _planet_loop(self) -> None:
        delay = 140
        if hasattr(self, "sync_badge"):
            try:
                delay = self.sync_badge.tick_animation()
            except Exception:
                pass
        self.after(delay, self._planet_loop)

    def _border_warm_loop(self) -> None:
        if self._border_warm_ticks > 0:
            self._border_warm_ticks -= 1
            col = BORDER_ORANGE_BRIGHT if (self._border_warm_ticks % 2 == 1) else BORDER_ORANGE
            try:
                self.left_panel.configure(highlightbackground=col)
                self.tip_box.configure(highlightbackground=col)
            except Exception:
                pass
        else:
            try:
                self.left_panel.configure(highlightbackground=BORDER_ORANGE)
                self.tip_box.configure(highlightbackground=BORDER_ORANGE)
            except Exception:
                pass
        self.after(160, self._border_warm_loop)

    def _render_soft_splash_frame(self, pil_frame: object, w: int = 440, h: int = 248, r: int = 16) -> object:
        from PIL import Image, ImageDraw  # type: ignore

        rgba = pil_frame.convert("RGBA")  # type: ignore[attr-defined]
        resized = rgba.resize((w, h), Image.Resampling.BILINEAR)
        if self._splash_mask is None:
            mask = Image.new("L", (w, h), 0)
            ImageDraw.Draw(mask).rounded_rectangle((1, 1, w - 2, h - 2), radius=r, fill=255)
            self._splash_mask = mask
        out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        out.paste(resized, (0, 0), self._splash_mask)  # type: ignore[arg-type]
        ImageDraw.Draw(out).rounded_rectangle((1, 1, w - 2, h - 2), radius=r, outline=ACCENT_ORANGE, width=1)
        return out

    def _show_2s_soft_splash(self) -> None:
        splash_path = self.base_dir / "bitconnectSplash.gif"
        if not splash_path.exists():
            self._close_splash_and_show_main()
            return
        try:
            from PIL import Image, ImageSequence, ImageTk  # type: ignore

            w, h = 440, 248
            with Image.open(splash_path) as im:
                d0 = max(35, min(250, int(im.info.get("duration", 70) or 70)))
                first_pil = self._render_soft_splash_frame(im, w=w, h=h, r=16)
                self._splash_frames.append(ImageTk.PhotoImage(first_pil))
                self._splash_delays.append(d0)
                extra_raw: list[tuple[Image.Image, int]] = []
                if bool(getattr(im, "is_animated", False) and getattr(im, "n_frames", 1) > 1):
                    for idx, fr in enumerate(ImageSequence.Iterator(im)):
                        if idx == 0:
                            continue
                        dur = max(35, min(250, int(fr.info.get("duration", 70) or 70)))
                        extra_raw.append((fr.copy(), dur))

            win = tk.Toplevel(self)
            win.overrideredirect(True)
            win.configure(bg="#010203")
            win.attributes("-topmost", True)
            try:
                win.wm_attributes("-transparentcolor", "#010203")
            except Exception:
                win.configure(bg=BG_WINDOW)

            win.geometry(self._centered_geometry(w, h))
            lbl = tk.Label(win, image=self._splash_frames[0], bg="#010203", bd=0, highlightthickness=0)
            lbl.pack(fill="both", expand=True)
            self._splash_win = win
            win.update_idletasks()
            win.deiconify()
            win.lift()

            def _decode_rest() -> None:
                if self._splash_done:
                    return
                for raw_fr, dur in extra_raw:
                    if self._splash_done:
                        return
                    rendered = self._render_soft_splash_frame(raw_fr, w=w, h=h, r=16)
                    self.after(0, lambda rf=rendered, d=dur: self._append_splash_frame(rf, d))

            if extra_raw:
                threading.Thread(target=_decode_rest, daemon=True).start()

            def _tick_splash() -> None:
                if self._splash_done or not win.winfo_exists():
                    return
                if len(self._splash_frames) > 1:
                    self._splash_idx = (self._splash_idx + 1) % len(self._splash_frames)
                    lbl.configure(image=self._splash_frames[self._splash_idx])
                delay = self._splash_delays[self._splash_idx % len(self._splash_delays)] if self._splash_delays else 70
                self.after(delay, _tick_splash)

            self.after(self._splash_delays[0], _tick_splash)
            self.after(SPLASH_MS, self._close_splash_and_show_main)
        except Exception:
            self._close_splash_and_show_main()

    def _append_splash_frame(self, pil_img: object, delay_ms: int) -> None:
        if self._splash_done:
            return
        try:
            from PIL import ImageTk  # type: ignore

            self._splash_frames.append(ImageTk.PhotoImage(pil_img))
            self._splash_delays.append(delay_ms)
        except Exception:
            pass

    def _close_splash_and_show_main(self) -> None:
        self._splash_done = True
        if self._splash_win is not None:
            try:
                self._splash_win.destroy()
            except Exception:
                pass
            self._splash_win = None
        self._splash_frames.clear()
        self._splash_delays.clear()
        self._splash_mask = None
        self.configure(bg=BORDER_ORANGE)
        self.geometry(self._centered_geometry(self._win_w, self._win_h))
        self.update_idletasks()
        self.deiconify()
        try:
            self.attributes("-alpha", 1.0)
        except Exception:
            pass
        self.lift()

    def _build_ui(self) -> None:
        outer_border = tk.Frame(self, bg=BORDER_ORANGE, padx=2, pady=2)
        outer_border.pack(fill="both", expand=True)

        root = tk.Frame(outer_border, bg=BG_WINDOW, padx=8, pady=5)
        root.pack(fill="both", expand=True)

        # 1. Header with exact title and unobstructed top-right readout
        hdr = tk.Frame(root, bg=BG_PANEL, highlightbackground=BORDER_ORANGE, highlightthickness=1, padx=10, pady=4)
        hdr.pack(fill="x", pady=(0, 4))

        title_box = tk.Frame(hdr, bg=BG_PANEL, cursor="hand2")
        title_box.pack(side="left")

        title_widgets: list[tk.Widget] = [title_box]
        if self._title_emblem_img is not None:
            lbl_emblem = tk.Label(title_box, image=self._title_emblem_img, bg=BG_PANEL, bd=0, highlightthickness=0)
            lbl_emblem.pack(side="left", padx=(0, 7))
            title_widgets.append(lbl_emblem)

        lbl_a = tk.Label(
            title_box,
            text=f"ThebCC.info - {self.ticker} ",
            bg=BG_PANEL,
            fg=FG_PRIMARY,
            font=("Segoe UI", 11, "bold"),
            padx=0,
            pady=0,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        lbl_a.pack(side="left")

        lbl_b = tk.Label(
            title_box,
            text="bitconnect",
            bg=BG_PANEL,
            fg=FG_PRIMARY,
            font=("Segoe UI", 11, "bold italic"),
            padx=0,
            pady=0,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        lbl_b.pack(side="left")

        lbl_c = tk.Label(
            title_box,
            text="Coin",
            bg=BG_PANEL,
            fg=ACCENT_ORANGE,
            font=("Segoe UI", 11, "bold italic"),
            padx=0,
            pady=0,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        lbl_c.pack(side="left")

        lbl_d = tk.Label(
            title_box,
            text=" Timechain Native Block-Explorer",
            bg=BG_PANEL,
            fg=FG_PRIMARY,
            font=("Segoe UI", 11, "bold"),
            padx=0,
            pady=0,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        lbl_d.pack(side="left")

        title_widgets.extend([lbl_a, lbl_b, lbl_c, lbl_d])
        for w in title_widgets:
            w.bind("<Button-1>", lambda _e: webbrowser.open(REPO_URL))
            self._bind_info(w, f"Open repository: {REPO_URL}")

        self.lbl_header_info = tk.Label(
            hdr,
            text=self._default_header_info,
            bg=BG_PANEL,
            fg=FG_MUTED,
            font=self._font_header_info,
            anchor="e",
        )
        self.lbl_header_info.pack(side="right", fill="x", expand=True, padx=(14, 0))

        # 2. Top Metric Boxes (5 centered boxes ordered shortest-to-longest)
        kpi_row = tk.Frame(root, bg=BG_WINDOW)
        kpi_row.pack(fill="x", pady=(0, 4))
        for col in range(5):
            kpi_row.columnconfigure(col, weight=1, uniform="kpi")

        self.lbl_box_height = self._make_kpi_box(
            kpi_row, 0, "BLOCK HEIGHT", "—", "Loaded window tip",
            "Latest block height in the currently loaded window",
            accent=True,
        )
        self.lbl_box_age = self._make_kpi_box(
            kpi_row, 1, "LAST BLOCK", "—", "Latest block hash start",
            "Elapsed time since the newest block timestamp"
        )
        self.lbl_box_expected = self._make_kpi_box(
            kpi_row, 2, "NEXT BLOCK EXPECTED", "—", "Median pace estimate",
            "Estimated arrival pace based on recent block intervals (not guaranteed)"
        )
        self.lbl_box_median_gap = self._make_kpi_box(
            kpi_row, 3, "MEDIAN INTERVAL", "—", "Loaded window spacing",
            "Median time between consecutive blocks in the loaded window"
        )
        self.lbl_box_speed = self._make_kpi_box(
            kpi_row, 4, "BLOCK SPEED", "—", "Shortest to longest gap",
            "Average blocks per hour and shortest to longest time between blocks"
        )

        # 3. Main Split: Vertical Gradient Blockstream Table (Left) & Block Inspector (Right)
        body = tk.Frame(root, bg=BG_WINDOW)
        body.pack(fill="both", expand=True, pady=(0, 4))
        body.columnconfigure(0, weight=6, minsize=340)
        body.columnconfigure(1, weight=5, minsize=310)
        body.rowconfigure(0, weight=1)

        self.left_panel = tk.Frame(
            body, bg=BG_PANEL, highlightbackground=BORDER_ORANGE, highlightthickness=1, padx=8, pady=5
        )
        self.left_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 3))

        search_row = tk.Frame(self.left_panel, bg=BG_PANEL)
        search_row.pack(fill="x", pady=(0, 2))

        lbl_q = tk.Label(
            search_row,
            text=_tr("search_label"),
            bg=BG_PANEL,
            fg=FG_PRIMARY,
            font=("Segoe UI", 8, "bold"),
        )
        lbl_q.pack(side="left", padx=(0, 5))

        self.ent_search = tk.Entry(
            search_row,
            bg=BG_INPUT,
            fg=FG_PRIMARY,
            insertbackground=ACCENT_ORANGE,
            highlightbackground=BORDER_ORANGE,
            highlightthickness=1,
            relief="flat",
            font=("Segoe UI", 8),
        )
        self.ent_search.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.ent_search.bind("<Return>", lambda _e: self._on_find_block())
        self._bind_info(self.ent_search, "Search by block number, block hash, or transaction identifier")

        self.btn_go = tk.Button(
            search_row,
            text=_tr("find_btn"),
            command=self._on_find_block,
            bg=ACCENT_ORANGE,
            fg="#000000",
            activebackground=ACCENT_ORANGE_HOVER,
            activeforeground="#000000",
            relief="flat",
            padx=12,
            pady=1,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
        )
        self.btn_go.pack(side="left")
        self._bind_info(self.btn_go, "Run lookup (click Stop while scanning)")

        self.lbl_search_status = tk.Label(
            self.left_panel,
            text=_tr("stream_hint"),
            bg=BG_PANEL,
            fg=FG_MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        )
        self.lbl_search_status.pack(fill="x", pady=(0, 2))

        cols = ("height", "time", "age", "kind")
        self.tree = ttk.Treeview(self.left_panel, style="BCC.Treeview", columns=cols, show="headings", height=9)
        self.tree.heading("height", text=_tr("col_height"), anchor="center")
        self.tree.heading("time", text=_tr("col_time"), anchor="center")
        self.tree.heading("age", text=_tr("col_age"), anchor="center")
        self.tree.heading("kind", text=_tr("col_kind"), anchor="center")

        self.tree.column("height", width=110, minwidth=70, anchor="center", stretch=True)
        self.tree.column("time", width=170, minwidth=110, anchor="center", stretch=True)
        self.tree.column("age", width=180, minwidth=120, anchor="center", stretch=True)
        self.tree.column("kind", width=150, minwidth=95, anchor="center", stretch=True)

        for g_idx, hex_col in enumerate(STREAM_GRADIENT_ROWS):
            fg_col = "#000000" if g_idx == 0 else "#ffffff"
            self.tree.tag_configure(f"grad_{g_idx}", background=hex_col, foreground=fg_col)

        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_select_block)
        self._bind_info(self.tree, "Vertical blockstream tape: lightest row at top, darkening toward bottom")

        right = tk.Frame(body, bg=BG_PANEL, highlightbackground=BORDER_ORANGE, highlightthickness=1, padx=8, pady=5)
        right.grid(row=0, column=1, sticky="nsew", padx=(3, 0))

        self.insp_hdr = tk.Frame(right, bg=BG_PANEL)
        self.insp_hdr.pack(fill="x", pady=(0, 3))

        self._inspector_btns: list[tk.Button] = []
        for text, cmd, tip in (
            (_tr("unpin_btn"), self._on_unpin_block, "Return inspector to live or selected block"),
            (_tr("copy_hash_btn"), self._on_copy_hash, "Copy inspected block hash to clipboard"),
            (_tr("next_btn"), lambda: self._step_block(+1), "Inspect next block height"),
            (_tr("prev_btn"), lambda: self._step_block(-1), "Inspect previous block height"),
        ):
            btn = tk.Button(
                self.insp_hdr,
                text=text,
                command=cmd,
                bg=BG_CARD,
                fg=FG_PRIMARY,
                activebackground=BORDER_ORANGE,
                activeforeground="#000000",
                highlightbackground=BORDER_ORANGE_DIM,
                highlightthickness=1,
                relief="flat",
                padx=5,
                pady=1,
                font=("Segoe UI", 7, "bold"),
                cursor="hand2",
            )
            btn.pack(side="right", padx=(2, 0))
            self._bind_info(btn, tip)
            self._inspector_btns.append(btn)
            if text == _tr("unpin_btn"):
                self.btn_unpin = btn

        self.lbl_inspector_title = tk.Label(
            self.insp_hdr,
            text=self._raw_inspector_title,
            bg=BG_PANEL,
            fg=ACCENT_ORANGE,
            font=self._font_insp_title,
            anchor="w",
        )
        self.lbl_inspector_title.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.txt_inspector = tk.Text(
            right,
            bg=BG_INPUT,
            fg=FG_PRIMARY,
            font=("Segoe UI", 8),
            relief="flat",
            wrap="word",
            padx=8,
            pady=5,
            highlightbackground=BORDER_INSET,
            highlightthickness=1,
        )
        self.txt_inspector.pack(fill="both", expand=True)
        self.txt_inspector.insert("1.0", "Select a block or search a block number, hash, or transaction.")
        self.txt_inspector.configure(state="disabled")

        # 4. Tip Arrival Strip below table and inspector
        self.tip_box = tk.Frame(
            root, bg=BG_PANEL, highlightbackground=BORDER_ORANGE, highlightthickness=1, padx=10, pady=4
        )
        self.tip_box.pack(fill="x", pady=(0, 4))

        self.lbl_tip_note = tk.Label(
            self.tip_box,
            text=self.state.latest_tip_note,
            bg=BG_PANEL,
            fg=FG_PRIMARY,
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        )
        self.lbl_tip_note.pack(fill="x")
        self._bind_info(self.tip_box, "Latest block arrival and transaction flow summary")

        # 5. Bottom Bar: Action Buttons (Left) | Soft-Cornered Pill (Center) | Combined Status+Planet (Right)
        bot = tk.Frame(root, bg=BG_PANEL, highlightbackground=BORDER_ORANGE, highlightthickness=1, padx=8, pady=4)
        bot.pack(fill="x")
        bot.columnconfigure(0, weight=0)
        bot.columnconfigure(1, weight=1)
        bot.columnconfigure(2, weight=0)

        left_btns = tk.Frame(bot, bg=BG_PANEL)
        left_btns.grid(row=0, column=0, sticky="w")

        for text, cmd, primary, tip in (
            (_tr("update_btn"), self._on_update_now, True, "Check the read-only block file for newly appended blocks"),
            (_tr("recheck_btn"), self._on_recheck_now, False, "Re-read recent blocks from the read-only block file"),
            (_tr("choose_btn"), self._on_choose_file, False, "Select a local block data file in read-only mode"),
            (_tr("snapshots_btn"), self._on_snapshots, False, "Cycle between loaded block data files in memory (or browse for another)"),
        ):
            b = tk.Button(
                left_btns,
                text=text,
                command=cmd,
                bg=ACCENT_ORANGE if primary else BG_CARD,
                fg="#000000" if primary else FG_PRIMARY,
                activebackground=ACCENT_ORANGE_HOVER if primary else BORDER_ORANGE,
                activeforeground="#000000",
                highlightbackground=BORDER_ORANGE if primary else BORDER_ORANGE_DIM,
                highlightthickness=1,
                relief="flat",
                padx=8,
                pady=2,
                font=("Segoe UI", 8, "bold"),
                cursor="hand2",
            )
            b.pack(side="left", padx=(0, 6))
            self._bind_info(b, tip)

        mid_holder = tk.Frame(bot, bg=BG_PANEL)
        mid_holder.grid(row=0, column=1, sticky="ew")
        pill = SoftRectCompatPill(mid_holder, self.base_dir, self.ticker, self._set_header_info)
        pill.pack(anchor="center")

        self.sync_badge = SyncStatusBadge(bot, self._planet_frames, self._set_header_info)
        self.sync_badge.grid(row=0, column=2, sticky="e")

    def _refit_tree_columns(self) -> None:
        if not hasattr(self, "tree"):
            return
        avail_w = max(320, self.tree.winfo_width())
        cols = ("height", "time", "age", "kind")
        col_w = max(70, avail_w // len(cols))
        for col in cols:
            self.tree.column(col, width=col_w, anchor="center")

    def _make_kpi_box(
        self,
        parent: tk.Widget,
        col: int,
        title: str,
        main_val: str,
        sub_val: str,
        tip: str,
        accent: bool = False,
    ) -> tk.Label:
        card = tk.Frame(parent, bg=BG_PANEL, highlightbackground=BORDER_ORANGE, highlightthickness=1, padx=7, pady=4)
        padx_val = (0, 3) if col == 0 else ((3, 0) if col == 4 else (3, 3))
        card.grid(row=0, column=col, sticky="nsew", padx=padx_val)

        lbl_t = tk.Label(
            card, text=title, bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 7, "bold"), anchor="center", justify="center"
        )
        lbl_t.pack(anchor="center", fill="x")
        val_lbl = tk.Label(
            card,
            text=main_val,
            bg=BG_PANEL,
            fg=ACCENT_ORANGE if accent else FG_PRIMARY,
            font=self._font_kpi_main,
            anchor="center",
            justify="center",
        )
        val_lbl.pack(anchor="center", fill="x", pady=(1, 0))
        sub_lbl = tk.Label(
            card, text=sub_val, bg=BG_PANEL, fg=FG_MUTED, font=self._font_kpi_sub, anchor="center", justify="center"
        )
        sub_lbl.pack(anchor="center", fill="x")
        card._sub_lbl = sub_lbl  # type: ignore[attr-defined]
        self._kpi_records.append((card, val_lbl, sub_lbl, main_val, sub_val, tip))
        for w in (card, lbl_t, val_lbl, sub_lbl):
            self._bind_info(w, tip)
        return val_lbl

    def _refit_single_kpi(self, card: tk.Frame, val_lbl: tk.Label, sub_lbl: tk.Label, main_val: str, sub_val: str) -> None:
        inner_w = max(56, card.winfo_width() - 16)
        val_lbl.config(text=_fit_text_to_px(main_val, self._font_kpi_main, inner_w))
        sub_lbl.config(text=_fit_text_to_px(sub_val, self._font_kpi_sub, inner_w))

    def _refit_all_kpi_boxes(self) -> None:
        for card, val_lbl, sub_lbl, m_raw, s_raw, _tip in self._kpi_records:
            self._refit_single_kpi(card, val_lbl, sub_lbl, m_raw, s_raw)

    def _set_box(self, lbl: tk.Label, main_val: str, sub_val: str) -> None:
        for idx, (card, v_lbl, s_lbl, _m, _s, tip) in enumerate(self._kpi_records):
            if v_lbl is lbl:
                self._kpi_records[idx] = (card, v_lbl, s_lbl, main_val, sub_val, tip)
                self._refit_single_kpi(card, v_lbl, s_lbl, main_val, sub_val)
                return
        lbl.config(text=main_val)
        sub_lbl = getattr(lbl.master, "_sub_lbl", None)
        if sub_lbl is not None:
            sub_lbl.config(text=sub_val)

    @staticmethod
    def _fmt_local_time(ts_val: float | int) -> str:
        try:
            return datetime.fromtimestamp(float(ts_val)).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return "—"

    @staticmethod
    def _fmt_local_with_tz(ts_val: float | int) -> str:
        try:
            dt = datetime.fromtimestamp(float(ts_val)).astimezone()
            tz_name = dt.tzname() or "Local"
            return f"{dt.strftime('%Y-%m-%d %H:%M:%S')} {tz_name}"
        except Exception:
            return "—"

    def _fmt_expected_next(self, median_sec: float | None, age_sec: float) -> tuple[str, str]:
        if median_sec is None or median_sec <= 0:
            return "Steady", "Estimating cadence"
        rem = median_sec - age_sec
        if rem >= 15.0:
            return f"~{format_duration_full(rem)}", "Estimate from median gap"
        if rem >= -15.0:
            return "Due now", "At median interval pace"
        return f"+{format_duration_full(abs(rem))}", "Over median interval pace"

    def _active_inspected_block(self) -> dict | None:
        if self._pinned_block is not None:
            return self._pinned_block
        if self._selected_seq is not None:
            return self._seq_to_block.get(self._selected_seq)
        return None

    def _sync_inspector_pin_badge(self) -> None:
        if self._pinned_block is not None:
            h_val = int(self._pinned_block.get("height", 0) or 0)
            self._raw_inspector_title = f"INSPECTOR #{h_val:,}" if h_val else "INSPECTOR (PINNED)"
            self.lbl_inspector_title.config(fg=ACCENT_ORANGE_HOVER)
            self.btn_unpin.configure(bg=ACCENT_ORANGE, fg="#000000")
        else:
            self._raw_inspector_title = _tr("inspector_title")
            self.lbl_inspector_title.config(fg=ACCENT_ORANGE)
            self.btn_unpin.configure(bg=BG_CARD, fg=FG_PRIMARY)
        self._refit_inspector_title()

    def _step_block(self, delta: int) -> None:
        cur = self._active_inspected_block()
        if not cur:
            return
        cur_h = int(cur.get("height", 0) or 0)
        target_h = max(1, cur_h + delta)
        if target_h == cur_h:
            return
        self.ent_search.delete(0, "end")
        self.ent_search.insert(0, str(target_h))
        self._on_find_block()

    def _on_copy_hash(self) -> None:
        blk = self._active_inspected_block()
        bhash = str((blk or {}).get("block_hash") or "").strip()
        if not bhash:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(bhash)
            self.lbl_search_status.config(text=f"Copied block hash {bhash[:18]}...", fg=ACCENT_ORANGE)
        except Exception:
            pass

    def _on_unpin_block(self) -> None:
        self._pinned_block = None
        self._sync_inspector_pin_badge()
        if self._blocks:
            tip_seq = int(self._blocks[-1].get("seq", 0) or 0)
            self._selected_seq = tip_seq
            if self.tree.exists(str(tip_seq)):
                self.tree.selection_set(str(tip_seq))
                self.tree.see(str(tip_seq))
            self._render_inspector(self._seq_to_block.get(tip_seq), reset_scroll=True)

    def _show_found_block(self, blk: dict, msg: str) -> None:
        self.lbl_search_status.config(text=f"{msg} Pinned in inspector.", fg=ACCENT_ORANGE)
        self._pinned_block = dict(blk)
        self._sync_inspector_pin_badge()
        seq = int(blk.get("seq", 0) or 0)
        if seq and self.tree.exists(str(seq)):
            self._selected_seq = seq
            self.tree.selection_set(str(seq))
            self.tree.see(str(seq))
        self._seq_to_block[seq or -1] = blk
        self._render_inspector(blk, reset_scroll=True)

    def _on_find_block(self) -> None:
        if self._search_busy:
            self._search_stop.set()
            self.lbl_search_status.config(text="Stopping lookup...", fg=ACCENT_ORANGE)
            return

        query = self.ent_search.get().strip()
        if not query:
            self.lbl_search_status.config(text="Enter a block height, block hash, or transaction identifier.", fg=ACCENT_ORANGE)
            return

        self._search_stop.clear()
        self._search_busy = True
        self.btn_go.config(text=_tr("stop_btn"))
        self.lbl_search_status.config(text=f"Searching for '{query}'...", fg=ACCENT_ORANGE)

        delivered_early = {"done": False}

        def _worker() -> None:
            def _on_progress(status_txt: str) -> None:
                self.after(0, lambda t=status_txt: self.lbl_search_status.config(text=t, fg=ACCENT_ORANGE))

            def _on_hit(hit_blk: dict, hit_msg: str) -> None:
                delivered_early["done"] = True
                self.after(0, lambda b=hit_blk, m=hit_msg: self._show_found_block(b, m))

            try:
                blk, msg = self.reader.find_block_in_chain(
                    query,
                    progress_cb=_on_progress,
                    stop_event=self._search_stop,
                    on_hit_cb=_on_hit,
                )
            except Exception as exc:
                blk, msg = None, f"Lookup error: {str(exc)[:60]}"

            def _finish() -> None:
                self._search_busy = False
                self.btn_go.config(text=_tr("find_btn"))
                if blk is not None:
                    if not delivered_early["done"]:
                        self._show_found_block(blk, msg)
                    else:
                        self.lbl_search_status.config(text=f"{msg} Pinned in inspector.", fg=ACCENT_ORANGE)
                else:
                    self.lbl_search_status.config(text=msg, fg=FG_MUTED)

            self.after(0, _finish)

        threading.Thread(target=_worker, daemon=True).start()

    def _trigger_async_poll(self, force_tail_jump: bool, status_msg: str | None = None) -> None:
        if self._poll_busy:
            return
        self._poll_busy = True
        if status_msg:
            self.lbl_search_status.config(text=status_msg, fg=ACCENT_ORANGE)

        def _worker() -> None:
            try:
                snap = self.reader.poll_latest(force_tail_jump=force_tail_jump)
                err: str | None = None
            except Exception as exc:
                snap, err = None, str(exc)[:48]

            def _done() -> None:
                self._poll_busy = False
                if status_msg:
                    self.lbl_search_status.config(text=_tr("stream_hint"), fg=FG_MUTED)
                if err:
                    self.state.has_data = False
                    has_d, online, hint_txt = self.state.refresh_wallet_state(self.reader.path)
                    self._set_box(self.lbl_box_height, "NO FILE", err)
                    self.sync_badge.set_wallet_state(has_d, online, hint_txt)
                    return
                if snap is not None:
                    self._apply_snapshot_to_ui(snap)

            self.after(0, _done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_update_now(self) -> None:
        self._trigger_async_poll(force_tail_jump=False, status_msg="Checking for newly appended blocks...")

    def _on_recheck_now(self) -> None:
        self._trigger_async_poll(force_tail_jump=True, status_msg="Rechecking recent blocks from disk...")

    def _on_choose_file(self) -> None:
        init_dir = str(self.reader.path.parent if self.reader.path.parent.exists() else Path.home())
        chosen = filedialog.askopenfilename(
            parent=self,
            title="Select block data file (read-only)",
            initialdir=init_dir,
            filetypes=[("Block data files", "*.dat"), ("All files", "*.*")],
        )
        if not chosen:
            return
        chosen_path = Path(chosen)
        self.state.register_file(chosen_path)
        self._pinned_block = None
        self._selected_seq = None
        self.reader.set_path(chosen_path)
        self._trigger_async_poll(force_tail_jump=True, status_msg=f"Opened {chosen_path.name} in read-only mode.")

    def _on_snapshots(self) -> None:
        next_path = self.state.next_snapshot_file()
        if next_path is None:
            self._on_choose_file()
            return
        self._pinned_block = None
        self._selected_seq = None
        self.reader.set_path(next_path)
        self._trigger_async_poll(
            force_tail_jump=True,
            status_msg=f"Switched session snapshot to {next_path.name} (read-only in memory).",
        )

    def _render_inspector(self, blk: dict | None, reset_scroll: bool = False) -> None:
        if not blk:
            self._rendered_inspector_key = None
            self.txt_inspector.configure(state="normal")
            self.txt_inspector.delete("1.0", "end")
            self.txt_inspector.insert("1.0", "No block selected.")
            self.txt_inspector.configure(state="disabled")
            return

        render_key = (
            int(blk.get("seq", 0) or 0),
            str(blk.get("block_hash") or ""),
        )
        if not reset_scroll and render_key == self._rendered_inspector_key:
            return

        prev_top = 0.0 if reset_scroll else float(self.txt_inspector.yview()[0])
        self._rendered_inspector_key = render_key

        ts_val = blk.get("ts", 0)
        ts_int = int(ts_val or 0)
        scripts = blk.get("script_counts") or {}
        if scripts:
            script_lines = "\n".join(
                f"  {k}: {_plural_txt(int(v), 'output', 'outputs')}"
                for k, v in scripts.items()
                if v is not None
            )
        else:
            script_lines = "  none recorded"

        op_rets = [str(x) for x in (blk.get("op_return_texts") or []) if str(x).strip()]
        op_section = (
            "\n".join(f"  Note {i + 1}: {txt}" for i, txt in enumerate(op_rets))
            if op_rets
            else "  none"
        )

        is_stake = bool(blk.get("stake_block"))
        is_split = bool(blk.get("coinstake_split"))
        mode_phrase = (
            "proof of stake split"
            if (is_stake and is_split)
            else ("proof of stake" if is_stake else "standard block")
        )
        staker_id = str(blk.get("staker_id") or "").strip()
        producer_txt = f"staker signature #{staker_id}" if staker_id else "recorded block producer"
        elapsed_prev = str(blk.get("mined_duration_fmt") or "unknown")
        mined_sentence = f"Mined in {elapsed_prev} by {producer_txt} ({mode_phrase})."

        link_ok = (
            "matches prior block hash in loaded window"
            if blk.get("prev_link_verified")
            else "prior block hash outside loaded window"
        )

        bip34_h = blk.get("bip34_height")
        height_src = (
            f"coinbase height field (#{int(bip34_h):,})"
            if isinstance(bip34_h, int) and bip34_h > 0
            else "resolved window/sequence position (no BIP34 height in coinbase)"
        )

        out_vals = [float(v) for v in (blk.get("out_values_coin") or []) if float(v) > 0.0]
        if out_vals:
            out_stats_line = (
                f"Positive outputs: {_plural_txt(len(out_vals), 'output', 'outputs')}  |  "
                f"Min: {min(out_vals):,.8f} {self.ticker}  |  "
                f"Max: {max(out_vals):,.8f} {self.ticker}"
            )
        else:
            out_stats_line = "Positive outputs: 0  |  Min/Max: none recorded"

        tx_records = blk.get("tx_records") or []
        tx_rows: list[str] = []
        for idx, tr in enumerate(tx_records):
            if not isinstance(tr, dict):
                tx_rows.append(f"  Tx #{idx + 1}: {repr(tr)}")
                continue
            tx_num = int(tr.get("tx_idx", idx)) + 1
            role = (
                "coinstake"
                if tr.get("is_coinstake")
                else ("coinbase slot" if tr.get("is_coinbase") else "transfer")
            )
            txid_full = str(tr.get("txid") or "—")
            vin_detail_lines: list[str] = []
            for v_i, vin in enumerate(tr.get("vins") or []):
                if isinstance(vin, dict):
                    vin_detail_lines.append(
                        f"      vin[{v_i}]: prev={vin.get('prev_txid')}:{vin.get('prev_vout')} | "
                        f"seq=0x{int(vin.get('sequence', 0) or 0):08x} ({vin.get('sequence')}) | "
                        f"scriptSig_len={vin.get('script_sig_len')} | scriptSig={vin.get('script_sig_hex')}"
                    )
            vout_detail_lines: list[str] = []
            for vo_i, vout in enumerate(tr.get("vouts") or []):
                if isinstance(vout, dict):
                    vout_detail_lines.append(
                        f"      vout[{vo_i}]: val={float(vout.get('value_coin', 0.0)):.8f} {self.ticker} "
                        f"({vout.get('value_sat')} sat) | kind={vout.get('script_kind')} | "
                        f"scriptPubKey_len={vout.get('script_pubkey_len')} | scriptPubKey={vout.get('script_pubkey_hex')}"
                    )
            tx_parts = [
                f"  Tx #{tx_num} [{role}]:",
                f"    ID: {txid_full}",
                f"    Ver: {tr.get('tx_version')} | nTime: {tr.get('tx_ntime')} | Locktime: {tr.get('locktime')} | Bytes: {tr.get('tx_bytes')}",
                f"    Inputs / Outputs: {_plural_txt(int(tr.get('vin_count', 0)), 'input', 'inputs')} / "
                f"{_plural_txt(int(tr.get('vout_count', 0)), 'output', 'outputs')}  |  "
                f"Output sum: {float(tr.get('out_coin', 0.0)):,.8f} {self.ticker} ({tr.get('out_sat')} sat)",
            ]
            if vin_detail_lines:
                tx_parts.append("    Inputs:")
                tx_parts.extend(vin_detail_lines)
            if vout_detail_lines:
                tx_parts.append("    Outputs:")
                tx_parts.extend(vout_detail_lines)
            if tr.get("raw_tx_hex"):
                tx_parts.append(f"    Raw tx hex: {tr.get('raw_tx_hex')}")
            tx_rows.append("\n".join(tx_parts))
        tx_section = "\n".join(tx_rows) if tx_rows else "  No individual transaction entries recorded"

        matched_tx = str(blk.get("matched_txid") or "")
        confirm_line = ""
        if matched_tx:
            tip_h = int((self.state.latest_snap or {}).get("tip_height", 0) or 0)
            blk_h = int(blk.get("height", 0) or 0)
            if tip_h > 0 and blk_h > 0 and tip_h >= blk_h:
                confs = (tip_h - blk_h) + 1
                confirm_line = f"Matched transaction:\n{matched_tx}\nConfirmations (loaded tip):\n{confs:,}\n"
            else:
                confirm_line = f"Matched transaction:\n{matched_tx}\nConfirmations:\nunavailable in current window\n"

        extra_fields = [
            f"  {k}: {repr(v)}"
            for k, v in blk.items()
            if k
            not in {
                "tx_records",
                "out_values_coin",
                "script_counts",
                "op_return_texts",
                "raw_header_80_hex",
                "raw_payload_hex",
            }
        ]
        if blk.get("out_values_coin"):
            extra_fields.append(f"  out_values_coin: {blk.get('out_values_coin')}")

        lines = [
            mined_sentence,
            f"Recorded time:\n{self._fmt_local_with_tz(ts_int)} (raw unix ts: {ts_val})",
            f"Block #{int(blk.get('height', 0) or 0):,}  |  Window seq: {int(blk.get('seq', 0) or 0):,}",
            f"Height source:\n{height_src}",
            f"Header version: {int(blk.get('version', 1) or 1)}  |  Tx nTime present: {blk.get('has_tx_ntime')}  |  "
            f"Payload size: {_plural_txt(int(blk.get('payload_bytes', 0) or 0), 'byte', 'bytes')}  |  "
            f"Wire frame len: {blk.get('wire_frame_len')}  |  File byte offset: {int(blk.get('file_offset', 0) or 0):,}",
            "------------------------------------------------------------------------",
            f"Block hash:\n{blk.get('block_hash', '—')}",
            f"Previous block hash:\n{blk.get('prev_hash', '—')}",
            f"Chain link check:\n{link_ok}",
            f"Merkle root:\n{blk.get('merkle_hex', '—')}",
            "------------------------------------------------------------------------",
            f"Leading zero bits: {blk.get('zero_bits', 0)}  |  Target bits: {blk.get('bits_hex', '0x0')} ({blk.get('bits_u32')})  |  "
            f"Nonce: {blk.get('nonce_hex', '0x0')} ({blk.get('nonce_u32')})",
            f"Transactions: {int(blk.get('tx_count', 0) or 0):,}  |  Total inputs: {int(blk.get('in_count', 0) or 0):,}  |  Positive outputs: {int(blk.get('utxo_count', 0) or 0):,}",
            f"Coinstake flag: {'yes' if is_stake else 'no'}  |  Split coinstake: {'yes' if is_split else 'no'}  |  Staker ID: {staker_id or 'none'}",
            f"Observed block output sum:\n{blk.get('value_out_fmt', '0.0000')} {self.ticker} ({blk.get('value_out_sat')} sat)",
            out_stats_line,
            f"{confirm_line}Honesty note: raw wire data only—cannot prove spent inputs, exact fees, UTXO status, main-chain status, or future yield.",
            "------------------------------------------------------------------------",
            f"Transaction breakdown ({_plural_txt(len(tx_records), 'transaction', 'transactions')}):",
            tx_section,
            "------------------------------------------------------------------------",
            "Output scripts:",
            script_lines,
            "Data notes (OP_RETURN):",
            op_section,
            f"Merged inputs: {int(blk.get('consolidation_txs', 0) or 0):,}  |  Time-locked transactions: {int(blk.get('timelocked_txs', 0) or 0):,}",
            "------------------------------------------------------------------------",
            "Raw wire hex:",
            f"  80-byte header hex: {blk.get('raw_header_80_hex') or '—'}",
            f"  Payload hex: {blk.get('raw_payload_hex') or '—'}",
            "------------------------------------------------------------------------",
            "All parsed block fields:",
            "\n".join(extra_fields) if extra_fields else "  none",
        ]

        self.txt_inspector.configure(state="normal")
        self.txt_inspector.delete("1.0", "end")
        self.txt_inspector.insert("1.0", "\n".join(lines))
        self.txt_inspector.configure(state="disabled")
        if not reset_scroll and prev_top > 0.0:
            self.txt_inspector.update_idletasks()
            self.txt_inspector.yview_moveto(prev_top)

    def _on_select_block(self, _event: object) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        try:
            seq = int(sel[0])
        except ValueError:
            return
        self._selected_seq = seq
        self._pinned_block = None
        self._sync_inspector_pin_badge()
        self._render_inspector(self._seq_to_block.get(seq), reset_scroll=True)

    def _populate_tree(self) -> None:
        now = time.time()
        current_sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        max_g = len(STREAM_GRADIENT_ROWS) - 1
        for row_idx, blk in enumerate(reversed(self._blocks)):
            seq = int(blk.get("seq", 0))
            iid = str(seq)
            is_stake = bool(blk.get("stake_block"))
            is_split = bool(blk.get("coinstake_split"))
            kind_label = (
                "Proof of Stake Split"
                if (is_stake and is_split)
                else ("Proof of Stake" if is_stake else "Block")
            )
            tag = f"grad_{min(max_g, row_idx)}"
            self.tree.insert(
                "",
                "end",
                iid=iid,
                tags=(tag,),
                values=(
                    f"#{int(blk.get('height', 0) or 0):,}",
                    self._fmt_local_time(blk.get("ts", 0)),
                    format_age_full(now - float(blk.get("ts", now))),
                    kind_label,
                ),
            )
        if current_sel:
            valid_sel = [iid for iid in current_sel if self.tree.exists(iid)]
            if valid_sel:
                self.tree.selection_set(valid_sel)

    def _live_age_tick_loop(self) -> None:
        now = time.time()
        has_d, online, hint_txt = self.state.refresh_wallet_state(self.reader.path)
        if hasattr(self, "sync_badge"):
            self.sync_badge.set_wallet_state(has_d, online, hint_txt)

        if self._splash_done and self._blocks:
            for blk in reversed(self._blocks):
                iid = str(int(blk.get("seq", 0)))
                if self.tree.exists(iid):
                    vals = list(self.tree.item(iid, "values"))
                    if len(vals) >= 4:
                        vals[2] = format_age_full(now - float(blk.get("ts", now)))
                        self.tree.item(iid, values=vals)
            newest_ts = float(self._blocks[-1].get("ts", now))
            age_s = max(0.0, now - newest_ts)
            self._set_box(
                self.lbl_box_age,
                format_age_full(age_s),
                f"hash {str(self._blocks[-1].get('block_hash') or '')[:12]}",
            )
            med_sec = (self.state.latest_snap or {}).get("median_interval_sec")
            exp_main, exp_sub = self._fmt_expected_next(med_sec, age_s)
            self._set_box(self.lbl_box_expected, exp_main, exp_sub)
        self.after(1000, self._live_age_tick_loop)

    def _apply_snapshot_to_ui(self, snap: dict) -> None:
        win_blocks = snap.get("window_blocks") or []
        by_seq = {int(b.get("seq", 0)): dict(b) for b in self.reader._blocks}
        merged: list[dict] = []
        for item in win_blocks:
            seq = int(item.get("seq", 0))
            full = dict(by_seq.get(seq, {}))
            full.update(item)
            merged.append(full)

        self._blocks = merged
        self._seq_to_block = {int(b.get("seq", 0)): b for b in merged}

        arrived = self.state.ingest_snapshot(snap)
        has_d, online, hint_txt = self.state.refresh_wallet_state(self.reader.path)
        self.lbl_tip_note.config(text=self.state.latest_tip_note)
        self._sync_inspector_pin_badge()

        self.sync_badge.set_wallet_state(has_d, online, hint_txt)
        if arrived and has_d and online:
            self._border_warm_ticks = 10
            self.sync_badge.trigger_arrival_lift()

        tip_h = int(snap.get("tip_height", 0) or 0)
        age_str = str(snap.get("last_block_age") or "—")
        bph = str(snap.get("blocks_per_hour") or "0.0")
        min_gap = str(snap.get("min_interval_fmt") or "—")
        max_gap = str(snap.get("max_interval_fmt") or "—")
        med_gap = str(snap.get("median_interval_fmt") or "—")

        self._set_box(self.lbl_box_height, f"#{tip_h:,}" if tip_h else "—", "Loaded window tip")
        self._set_box(self.lbl_box_age, age_str, f"hash {snap.get('tip_hash_short', '—')}")

        last_ts = snap.get("last_block_ts")
        age_s = max(0.0, time.time() - float(last_ts)) if last_ts else 0.0
        exp_main, exp_sub = self._fmt_expected_next(snap.get("median_interval_sec"), age_s)
        self._set_box(self.lbl_box_expected, exp_main, exp_sub)
        self._set_box(self.lbl_box_median_gap, med_gap, "Loaded window spacing")
        self._set_box(self.lbl_box_speed, f"~{bph} per hour", f"{min_gap} to {max_gap}")

        self._populate_tree()

        if self._pinned_block is not None:
            self._render_inspector(self._pinned_block)
            return

        if merged:
            if arrived or self._selected_seq is None or self._selected_seq not in self._seq_to_block:
                target_seq = int(merged[-1].get("seq", 0))
            else:
                target_seq = int(self._selected_seq)
            self._selected_seq = target_seq
            self._render_inspector(self._seq_to_block.get(target_seq))

    def _poll_loop(self) -> None:
        self._trigger_async_poll(force_tail_jump=False)
        self.after(POLL_MS, self._poll_loop)


def main() -> None:
    app = BCCTimechainExplorerApp(profile_id=PROFILE_ID)
    app.mainloop()


if __name__ == "__main__":
    main()
