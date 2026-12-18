from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from chain_reader import LiveLatestChainReader, default_blk_path, get_profile

APP_TITLE = "ThebCC.info - BCC bitconnectCoin Timechain Native Block-Explorer"


def _enable_windows_vt_mode() -> bool:
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            if kernel32.SetConsoleMode(handle, mode.value | 0x0004):
                return True
    except Exception:
        pass
    return False


def _clear_screen(vt_enabled: bool, is_loop: bool) -> None:
    if not is_loop:
        return
    if vt_enabled:
        sys.stdout.write("\x1b[2J\x1b[H")
        sys.stdout.flush()
    else:
        print("\n" * 3)


def _fmt_local(ts_val: float | int) -> str:
    try:
        dt = datetime.fromtimestamp(float(ts_val)).astimezone()
        tz_name = dt.tzname() or "Local"
        return f"{dt.strftime('%Y-%m-%d %H:%M:%S')} {tz_name}"
    except Exception:
        return "—"


def render_once(
    reader: LiveLatestChainReader,
    force_tail_jump: bool = False,
    clear_loop: bool = False,
    vt_enabled: bool = True,
) -> None:
    snap = reader.poll_latest(force_tail_jump=force_tail_jump)
    ticker = str(snap.get("ticker") or reader.ticker)

    tip_h = int(snap.get("tip_height", 0) or 0)
    tip_hash = str(snap.get("tip_hash_short") or "—")
    age_str = str(snap.get("last_block_age") or "—")
    bph = str(snap.get("blocks_per_hour") or "0.0")
    win_cnt = int(snap.get("window_blocks_count", 0) or 0)
    pos_pct = str(snap.get("stake_share_pct") or "0")
    split_pct = str(snap.get("coinstake_split_pct") or "0%")
    in_cnt = int(snap.get("total_inputs", 0) or 0)
    out_cnt = int(snap.get("total_utxos", 0) or 0)
    med_gap = str(snap.get("median_interval_fmt") or "—")

    _clear_screen(vt_enabled=vt_enabled, is_loop=clear_loop)
    print(APP_TITLE)
    print(f"File: {reader.path} (read-only mode in memory)")
    print("-" * 88)
    print(f"Tip block: #{tip_h:,} ({tip_hash}...) | Age: {age_str} | Pace: ~{bph} blocks per hour")
    print(f"Loaded window: {win_cnt} blocks | Proof of stake: {pos_pct}% | Split blocks: {split_pct}")
    print(f"Activity: {in_cnt:,} inputs / {out_cnt:,} outputs | Median interval: {med_gap} | Median output: {snap.get('median_utxo_fmt', '—')}")
    print("-" * 88)

    blocks = snap.get("window_blocks") or []
    for blk in reversed(blocks[-10:]):
        ts_int = int(blk.get("ts", 0) or 0)
        kind = (
            "PoS Split"
            if (blk.get("stake_block") and blk.get("coinstake_split"))
            else ("PoS" if blk.get("stake_block") else "Block")
        )
        print(
            f"#{int(blk.get('height', 0)):>9,}  "
            f"{_fmt_local(ts_int)}  "
            f"kind={kind:<9}  "
            f"txs={int(blk.get('tx_count', 0)):>3}  "
            f"out={float(blk.get('value_out', 0.0)):>12,.4f} {ticker}  "
            f"hash={str(blk.get('block_hash') or '')[:12]}..."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=APP_TITLE)
    parser.add_argument("--profile", default="bcc", choices=["bcc", "bccx"], help="Chain profile")
    parser.add_argument("--blk", type=Path, default=None, help="Path to block data file")
    parser.add_argument("--interval", type=float, default=3.0, help="Refresh interval in seconds")
    parser.add_argument("--once", action="store_true", help="Print one snapshot and exit")
    args = parser.parse_args()

    profile = get_profile(args.profile)
    blk_path = args.blk or default_blk_path(args.profile)
    vt_enabled = _enable_windows_vt_mode()
    reader = LiveLatestChainReader(blk_path=blk_path, profile_id=args.profile)
    if args.once:
        render_once(reader, force_tail_jump=True, clear_loop=False, vt_enabled=vt_enabled)
        return

    first = True
    try:
        while True:
            render_once(reader, force_tail_jump=first, clear_loop=not first, vt_enabled=vt_enabled)
            first = False
            time.sleep(max(0.5, args.interval))
    except KeyboardInterrupt:
        print(f"\nStopped ({profile['ticker']}).")


if __name__ == "__main__":
    main()
