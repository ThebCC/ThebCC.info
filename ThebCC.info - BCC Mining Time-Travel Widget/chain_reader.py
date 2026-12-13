from __future__ import annotations

import hashlib
import math
import os
import statistics
import struct
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

COIN_UNIT = 100_000_000.0
DEFAULT_DESYNC_AGE_SEC = 21 * 24 * 3600
BCC_MAGIC_BYTES = bytes.fromhex("325e6f86")
STREAM_TAPE_BLOCKS = 50

DISPLAY_TIER_LABELS = [
    "< 0.1",
    "0.1–1",
    "1–10",
    "10–100",
    "100–1,000",
    "1,000–5,000",
    "5,000–10,000",
    "10,000+",
]


def _plural_unit(value: int, singular: str, plural: str) -> str:
    return f"{value} {singular if value == 1 else plural}"


def format_age(seconds: float | int | None) -> str:
    if seconds is None or seconds < 0:
        return "just now"
    sec = int(seconds)
    if sec < 60:
        return f"{_plural_unit(sec, 'second', 'seconds')} ago"
    mins, rem_s = divmod(sec, 60)
    if mins < 60:
        min_txt = _plural_unit(mins, "minute", "minutes")
        if mins < 15:
            sec_txt = _plural_unit(rem_s, "second", "seconds")
            return f"{min_txt} {sec_txt} ago"
        return f"{min_txt} ago"
    hours, rem_m = divmod(mins, 60)
    if hours < 48:
        hr_txt = _plural_unit(hours, "hour", "hours")
        min_txt = _plural_unit(rem_m, "minute", "minutes")
        return f"{hr_txt} {min_txt} ago"
    days, rem_h = divmod(hours, 24)
    day_txt = _plural_unit(days, "day", "days")
    hr_txt = _plural_unit(rem_h, "hour", "hours")
    return f"{day_txt} {hr_txt} ago"


def format_duration_short(seconds: float | int | None) -> str:
    if seconds is None or seconds < 0:
        return "Steady"
    sec = int(seconds)
    if sec == 0:
        return "under 1 second"
    if sec < 60:
        return _plural_unit(sec, "second", "seconds")
    mins, rem_s = divmod(sec, 60)
    if mins < 60:
        min_txt = _plural_unit(mins, "minute", "minutes")
        if mins < 20:
            sec_txt = _plural_unit(rem_s, "second", "seconds")
            return f"{min_txt} {sec_txt}"
        return min_txt
    hours, rem_m = divmod(mins, 60)
    if hours < 72:
        hr_txt = _plural_unit(hours, "hour", "hours")
        min_txt = _plural_unit(rem_m, "minute", "minutes")
        return f"{hr_txt} {min_txt}"
    days, rem_h = divmod(hours, 24)
    day_txt = _plural_unit(days, "day", "days")
    hr_txt = _plural_unit(rem_h, "hour", "hours")
    return f"{day_txt} {hr_txt}"


def _bits_to_diff(bits: int) -> float | None:
    if bits <= 0:
        return None
    exponent = (bits >> 24) & 0xFF
    mantissa = bits & 0x007FFFFF
    if mantissa == 0:
        return None
    target = mantissa * (256 ** (exponent - 3))
    pow1_target = 0x0000FFFF * (256 ** (0x1D - 3))
    if target <= 0:
        return None
    return pow1_target / target


def format_difficulty_from_bits(bits: int) -> str:
    diff = _bits_to_diff(bits)
    if diff is None:
        return "Standard Proof of Stake" if bits <= 0 else f"0x{bits:08x}"
    if diff >= 1_000_000:
        return f"{diff / 1_000_000:,.2f} million • 0x{bits:08x}"
    if diff >= 1_000:
        return f"{diff:,.2f} • 0x{bits:08x}"
    if diff >= 0.0001:
        return f"{diff:.6f} • 0x{bits:08x}"
    exp10 = math.floor(math.log10(diff))
    return f"{diff:.4e} • 10^{exp10} • 0x{bits:08x}"


def _header_leading_zero_bits(header_80: bytes) -> int:
    digest_le = hashlib.sha256(hashlib.sha256(header_80).digest()).digest()
    val = int.from_bytes(digest_le[::-1], "big")
    if val <= 0:
        return 256
    return max(0, 256 - val.bit_length())


def _gini_coefficient(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    s = sorted(max(0.0, float(v)) for v in values)
    total = sum(s)
    if total <= 0.0:
        return 0.0
    weighted_sum = sum((2 * (i + 1) - n - 1) * val for i, val in enumerate(s))
    return max(0.0, min(1.0, weighted_sum / (n * total)))


def default_blk_path(profile_id: str = "bcc") -> Path:
    base_name = "bitconnectx" if profile_id.lower() in {"bccx", "bitconnectx"} else "bitconnect"
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates = [Path(appdata) / base_name / "blk0001.dat"]
    elif os.name == "posix" and Path.home().joinpath("Library", "Application Support").exists():
        candidates = [Path.home() / "Library" / "Application Support" / base_name / "blk0001.dat"]
    else:
        candidates = [
            Path.home() / f".{base_name}" / "blk0001.dat",
            Path.home() / base_name / "blk0001.dat",
        ]

    for candidate in candidates:
        if candidate.exists():
            return candidate

    local_blk = Path.cwd() / "blk0001.dat"
    if local_blk.exists():
        return local_blk
    return candidates[0]


def _read_varint(buf: memoryview, pos: int) -> tuple[int, int]:
    if pos >= len(buf):
        raise EOFError("Varint out of bounds")
    first = buf[pos]
    pos += 1
    if first < 0xFD:
        return first, pos
    if first == 0xFD:
        if pos + 2 > len(buf):
            raise EOFError("Varint16 out of bounds")
        return struct.unpack_from("<H", buf, pos)[0], pos + 2
    if first == 0xFE:
        if pos + 4 > len(buf):
            raise EOFError("Varint32 out of bounds")
        return struct.unpack_from("<I", buf, pos)[0], pos + 4
    if pos + 8 > len(buf):
        raise EOFError("Varint64 out of bounds")
    return struct.unpack_from("<Q", buf, pos)[0], pos + 8


def _skip_script(buf: memoryview, pos: int) -> int:
    length, pos = _read_varint(buf, pos)
    end = pos + length
    if end > len(buf):
        raise EOFError("Script out of bounds")
    return end


def _read_script_bytes(buf: memoryview, pos: int) -> tuple[bytes, int]:
    length, pos = _read_varint(buf, pos)
    end = pos + length
    if end > len(buf):
        raise EOFError("Script out of bounds")
    return bytes(buf[pos:end]), end


def _parse_txs_from(
    mv: memoryview, start_pos: int, tx_count: int, has_tx_ntime: bool
) -> tuple[int, int, int, list[float], bool, int, bool, str]:
    pos = start_pos
    total_out_sat = 0
    total_in_count = 0
    utxo_count = 0
    out_values_bcc: list[float] = []
    has_coinstake = False
    multi_out_txs = 0
    coinstake_split = False
    staker_script_id = ""

    for tx_idx in range(tx_count):
        if pos + 4 > len(mv):
            raise EOFError("Transaction version out of bounds")
        pos += 4

        if has_tx_ntime:
            if pos + 4 > len(mv):
                raise EOFError("Transaction timestamp out of bounds")
            pos += 4

        vin_count, pos = _read_varint(mv, pos)
        if vin_count > 50_000:
            raise EOFError("Input count out of bounds")
        total_in_count += vin_count

        for _ in range(vin_count):
            pos += 36
            if pos > len(mv):
                raise EOFError("Previous output out of bounds")
            pos = _skip_script(mv, pos)
            pos += 4
            if pos > len(mv):
                raise EOFError("Sequence out of bounds")

        vout_count, pos = _read_varint(mv, pos)
        if vout_count > 50_000:
            raise EOFError("Output count out of bounds")

        tx_out_sat = 0
        tx_pos_outputs = 0
        for _vout_idx in range(vout_count):
            if pos + 8 > len(mv):
                raise EOFError("Output value out of bounds")
            val_sat = struct.unpack_from("<q", mv, pos)[0]
            pos += 8
            if tx_idx == 1 and val_sat > 0 and not staker_script_id:
                raw_script, pos = _read_script_bytes(mv, pos)
                if raw_script:
                    staker_script_id = hashlib.sha256(raw_script).hexdigest()[:6]
            else:
                pos = _skip_script(mv, pos)

            if val_sat > 0:
                tx_out_sat += val_sat
                utxo_count += 1
                tx_pos_outputs += 1
                out_values_bcc.append(val_sat / COIN_UNIT)

        if tx_pos_outputs >= 2:
            multi_out_txs += 1

        total_out_sat += tx_out_sat
        if tx_idx == 1 and tx_out_sat > 0:
            has_coinstake = True
            if tx_pos_outputs >= 2:
                coinstake_split = True

        pos += 4
        if pos > len(mv):
            raise EOFError("Locktime out of bounds")

    return (
        total_out_sat,
        total_in_count,
        utxo_count,
        out_values_bcc,
        has_coinstake,
        multi_out_txs,
        coinstake_split,
        staker_script_id,
    )


def _parse_block_payload(raw_block: bytes, seen_at: float | None = None) -> dict[str, Any] | None:
    if len(raw_block) < 81:
        return None
    mv = memoryview(raw_block)
    version = struct.unpack_from("<I", mv, 0)[0]
    ts, bits, nonce = struct.unpack_from("<III", mv, 68)
    if ts < 1_300_000_000 or ts > 2_000_000_000:
        return None

    payload_bytes = len(raw_block)
    captured_ts = seen_at if seen_at is not None else time.time()
    zero_bits = _header_leading_zero_bits(raw_block[:80])
    try:
        tx_count, tx_pos = _read_varint(mv, 80)
        if tx_count <= 0 or tx_count > 50_000:
            return None

        modes = (True, False) if version >= 3 else (False, True)
        last_exc: Exception | None = None
        for has_tx_ntime in modes:
            try:
                (
                    total_out_sat,
                    total_in_count,
                    utxo_count,
                    out_values_bcc,
                    has_coinstake,
                    multi_out_txs,
                    coinstake_split,
                    staker_script_id,
                ) = _parse_txs_from(mv, tx_pos, tx_count, has_tx_ntime)
                is_stake = bool(has_coinstake and version >= 3)
                return {
                    "version": version,
                    "ts": ts,
                    "seen_at": captured_ts,
                    "bits": bits,
                    "nonce": nonce,
                    "zero_bits": zero_bits,
                    "staker_id": staker_script_id if is_stake else "",
                    "payload_bytes": payload_bytes,
                    "tx_count": tx_count,
                    "in_count": total_in_count,
                    "utxo_count": utxo_count,
                    "multi_out_txs": multi_out_txs,
                    "coinstake_split": bool(is_stake and coinstake_split),
                    "value_out": total_out_sat / COIN_UNIT,
                    "out_values_bcc": out_values_bcc,
                    "stake_block": is_stake,
                    "parsed_complete": True,
                }
            except Exception as exc:
                last_exc = exc

        if last_exc is not None:
            raise last_exc
    except Exception:
        return {
            "version": version,
            "ts": ts,
            "seen_at": captured_ts,
            "bits": bits,
            "nonce": nonce,
            "zero_bits": zero_bits,
            "staker_id": "",
            "payload_bytes": payload_bytes,
            "tx_count": 1,
            "in_count": 0,
            "utxo_count": 0,
            "multi_out_txs": 0,
            "coinstake_split": False,
            "value_out": 0.0,
            "out_values_bcc": [],
            "stake_block": False,
            "parsed_complete": False,
        }

    return None


def _classify_tier_index(val_bcc: float) -> int:
    if val_bcc < 0.1:
        return 0
    if val_bcc < 1.0:
        return 1
    if val_bcc < 10.0:
        return 2
    if val_bcc < 100.0:
        return 3
    if val_bcc < 1000.0:
        return 4
    if val_bcc < 5000.0:
        return 5
    if val_bcc < 10000.0:
        return 6
    return 7


@dataclass
class LiveLatestChainReader:
    blk_path: Path
    profile_id: str = "bcc"
    window_size: int = 100
    initial_tail_kb: int = 512
    magic_bytes: bytes = field(default_factory=lambda: BCC_MAGIC_BYTES)
    offset: int = 0
    _blocks: list[dict[str, Any]] = field(default_factory=list)
    last_scan_stats: dict[str, Any] = field(default_factory=dict)
    _cached_snapshot: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        self.path = Path(self.blk_path)
        self.window_size = 100

    def set_path(self, new_path: Path, persist: bool = False) -> None:
        self.path = Path(new_path)
        self.offset = 0
        self._blocks.clear()
        self.last_scan_stats.clear()
        self._cached_snapshot = None

    def _scan_range(self, start_offset: int, end_offset: int) -> tuple[int, int, dict[str, Any]]:
        t0 = time.perf_counter()
        scan_wall_ts = time.time()
        added = 0
        magic_hits = 0
        parsed_bytes = 0
        skipped_bytes = 0

        with self.path.open("rb") as fh:
            fh.seek(start_offset)
            data = fh.read(max(0, end_offset - start_offset))
            consumed = fh.tell()

        idx = 0
        n = len(data)
        last_valid_end = 0
        while idx + 8 <= n:
            if data[idx : idx + 4] != self.magic_bytes:
                idx += 1
                skipped_bytes += 1
                continue
            magic_hits += 1
            payload_len = struct.unpack_from("<I", data, idx + 4)[0]
            start = idx + 8
            end = start + payload_len
            if payload_len <= 0 or payload_len > 8_000_000:
                idx += 1
                skipped_bytes += 1
                continue
            if end > n:
                skipped_bytes += max(0, n - idx)
                break
            parsed = _parse_block_payload(data[start:end], seen_at=scan_wall_ts)
            if parsed is not None:
                self._blocks.append(parsed)
                added += 1
                parsed_bytes += payload_len + 8
                last_valid_end = end
            else:
                skipped_bytes += 1
            idx = end

        if last_valid_end > 0:
            new_offset = start_offset + last_valid_end
        elif magic_hits == 0:
            new_offset = start_offset + max(0, len(data) - 3)
        else:
            new_offset = start_offset

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        stats: dict[str, Any] = {
            "read_mode": "read-only binary",
            "bytes_read": len(data),
            "bytes_parsed": parsed_bytes,
            "bytes_skipped_or_tail": skipped_bytes,
            "magic_matches": magic_hits,
            "blocks_added": added,
            "scan_ms": round(elapsed_ms, 1),
        }
        return added, min(consumed, max(start_offset, new_offset)), stats

    def _scan_file(self, force_tail_jump: bool = False) -> int:
        if not self.path.exists():
            raise FileNotFoundError(f"Blockchain data file not found: {self.path}")

        file_size = self.path.stat().st_size
        if file_size < self.offset:
            self.offset = 0
            self._blocks.clear()
            self._cached_snapshot = None

        tail_bytes = self.initial_tail_kb * 1024
        if file_size <= tail_bytes and (force_tail_jump or self.offset == 0):
            self.offset = 0
            self._blocks.clear()
            self._cached_snapshot = None
        elif force_tail_jump or (self.offset == 0 and file_size > tail_bytes):
            self.offset = max(0, file_size - tail_bytes)
            if force_tail_jump:
                self._blocks.clear()
                self._cached_snapshot = None

        if file_size == self.offset:
            self.last_scan_stats = {
                "read_mode": "read-only binary",
                "bytes_read": 0,
                "bytes_parsed": 0,
                "bytes_skipped_or_tail": 0,
                "magic_matches": 0,
                "blocks_added": 0,
                "scan_ms": 0.1,
            }
            return 0

        t0 = time.perf_counter()
        added, next_off, stats = self._scan_range(self.offset, file_size)
        self.offset = next_off

        if not self._blocks and self.offset > 0:
            fallback_start = max(0, self.offset - 4 * 1024 * 1024)
            fb_added, _, fb_stats = self._scan_range(fallback_start, self.offset)
            added += fb_added
            stats["bytes_read"] += fb_stats["bytes_read"]
            stats["bytes_parsed"] += fb_stats["bytes_parsed"]
            stats["bytes_skipped_or_tail"] += fb_stats["bytes_skipped_or_tail"]
            stats["magic_matches"] += fb_stats["magic_matches"]
            stats["blocks_added"] = added
            stats["scan_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)

        self.last_scan_stats = stats

        keep_limit = max(self.window_size * 4, 400)
        if len(self._blocks) > keep_limit:
            self._blocks = self._blocks[-keep_limit:]

        return added

    def poll_latest(self, force_tail_jump: bool = False) -> dict[str, Any]:
        added = self._scan_file(force_tail_jump=force_tail_jump)
        now = time.time()

        # Fast path: skip 100-block math when no new blocks landed on disk (< 0.5 ms)
        if added == 0 and not force_tail_jump and self._cached_snapshot is not None:
            cached = dict(self._cached_snapshot)
            cached["new_blocks"] = 0
            cached["scan_stats"] = dict(self.last_scan_stats)
            last_ts = cached.get("last_block_ts")
            if last_ts:
                cached["last_block_age"] = format_age(now - float(last_ts))
            cached["recent_1h_blocks"] = sum(
                1 for b in self._blocks[-100:] if (now - float(b["ts"])) <= 3600.0
            )
            return cached

        window = self._blocks[-100:] if self._blocks else []
        win_cnt = len(window)
        if win_cnt == 0:
            return {
                "new_blocks": added,
                "window_blocks_count": 0,
                "recent_1h_blocks": 0,
                "tempo_label": "STAKING • NORMAL CADENCE",
                "window_blocks": [],
                "scan_stats": dict(self.last_scan_stats),
            }

        complete_blocks = [b for b in window if b.get("parsed_complete", True)]
        if not complete_blocks:
            complete_blocks = window
        comp_cnt = len(complete_blocks)

        intervals: list[float] = []
        sub_second_count = 0
        cur_flurry_blocks = 1
        max_flurry_blocks = 1
        flurry_tag_by_idx: dict[int, str] = {}

        streak_indices: list[int] = [0]
        for i in range(1, win_cnt):
            dt = float(window[i]["ts"]) - float(window[i - 1]["ts"])
            if 0 <= dt < 365 * 24 * 3600:
                intervals.append(dt)
            if 0 <= dt <= 1.0:
                sub_second_count += 1
                cur_flurry_blocks += 1
                streak_indices.append(i)
                if cur_flurry_blocks > max_flurry_blocks:
                    max_flurry_blocks = cur_flurry_blocks
            else:
                if len(streak_indices) >= 2:
                    total_in_streak = len(streak_indices)
                    for pos_in_s, w_idx in enumerate(streak_indices, start=1):
                        flurry_tag_by_idx[w_idx] = f"flurry {pos_in_s} of {total_in_streak}"
                cur_flurry_blocks = 1
                streak_indices = [i]

        if len(streak_indices) >= 2:
            total_in_streak = len(streak_indices)
            for pos_in_s, w_idx in enumerate(streak_indices, start=1):
                flurry_tag_by_idx[w_idx] = f"flurry {pos_in_s} of {total_in_streak}"

        avg_gap_sec = (sum(intervals) / len(intervals)) if intervals else 0.0
        min_gap_sec = min(intervals) if intervals else None
        max_gap_sec = max(intervals) if intervals else None
        median_gap_sec = statistics.median(intervals) if intervals else None
        jitter_sd_sec = statistics.pstdev(intervals) if len(intervals) > 1 else 0.0

        fast_cnt = sum(1 for dt in intervals if dt <= 60.0)
        lull_cnt = sum(1 for dt in intervals if dt >= 3600.0)
        if lull_cnt > 0:
            burst_lull_str = f"{fast_cnt} fast, {lull_cnt} long"
        else:
            burst_lull_str = f"{fast_cnt} fast, {len(intervals)} intervals"

        first_blk = window[0]
        last_blk = window[-1]
        first_ts = float(first_blk["ts"])
        last_ts = float(last_blk["ts"])
        raw_span_sec = max(last_ts - first_ts, now - first_ts) if win_cnt > 1 else 0.0
        has_valid_span = win_cnt > 1 and raw_span_sec >= 60.0
        span_sec = raw_span_sec if has_valid_span else 3600.0
        blocks_per_hour = (win_cnt / span_sec) * 3600.0 if has_valid_span else 0.0
        recent_1h = sum(1 for b in window if (now - float(b["ts"])) <= 3600.0)

        if recent_1h >= 6 or blocks_per_hour >= 6.0:
            tempo_label = f"ACTIVE • ~{blocks_per_hour:.1f} per hour"
        elif recent_1h >= 1 or blocks_per_hour >= 1.0:
            tempo_label = f"STEADY • ~{blocks_per_hour:.1f} per hour"
        else:
            tempo_label = "STAKING • NORMAL CADENCE"

        total_txs = sum(int(b.get("tx_count", 0) or 0) for b in complete_blocks)
        total_inputs = sum(int(b.get("in_count", 0) or 0) for b in complete_blocks)
        total_utxos = sum(int(b.get("utxo_count", 0) or 0) for b in complete_blocks)
        total_multi_out_txs = sum(int(b.get("multi_out_txs", 0) or 0) for b in complete_blocks)
        total_payload_bytes = sum(int(b.get("payload_bytes", 0) or 0) for b in complete_blocks)

        max_txs_in_block = max((int(b.get("tx_count", 0) or 0) for b in complete_blocks), default=0)
        multi_tx_blocks = sum(
            1
            for b in complete_blocks
            if int(b.get("tx_count", 0) or 0) > (2 if b.get("stake_block") else 1)
        )
        multi_tx_share_pct = (multi_tx_blocks / comp_cnt) * 100.0
        split_out_share_pct = (total_multi_out_txs / total_txs * 100.0) if total_txs > 0 else 0.0

        active_txs = sum(
            max(0, int(b.get("tx_count", 0) or 0) - (1 if b.get("stake_block") else 0))
            for b in complete_blocks
        )
        user_txs = sum(
            max(0, int(b.get("tx_count", 0) or 0) - (2 if b.get("stake_block") else 1))
            for b in complete_blocks
        )
        utxos_per_tx = (total_utxos / active_txs) if active_txs > 0 else 0.0
        utxos_per_block = total_utxos / comp_cnt
        avg_txs_per_block = total_txs / comp_cnt
        user_txs_per_block = user_txs / comp_cnt
        utxos_per_hour = (total_utxos / span_sec) * 3600.0 if has_valid_span else 0.0

        avg_payload_bytes = total_payload_bytes / comp_cnt if comp_cnt > 0 else 0.0
        bytes_per_utxo = (total_payload_bytes / total_utxos) if total_utxos > 0 else 0.0

        stake_blocks = sum(1 for b in complete_blocks if b.get("stake_block"))
        coinstake_splits = sum(1 for b in complete_blocks if b.get("coinstake_split"))
        stake_share_pct = (stake_blocks / comp_cnt) * 100.0
        coinstake_split_pct = (coinstake_splits / stake_blocks * 100.0) if stake_blocks > 0 else 0.0

        staker_counts = Counter(
            str(b.get("staker_id")) for b in complete_blocks if b.get("stake_block") and b.get("staker_id")
        )
        unique_stakers = len(staker_counts)
        top_staker_share_pct = (
            (staker_counts.most_common(1)[0][1] / stake_blocks * 100.0)
            if (staker_counts and stake_blocks > 0)
            else 0.0
        )

        zero_bits_list = [int(b.get("zero_bits", 0) or 0) for b in window if int(b.get("zero_bits", 0) or 0) > 0]
        max_zero_bits = max(zero_bits_list) if zero_bits_list else 0
        golden_zero_threshold = max(24, max_zero_bits - 2) if max_zero_bits >= 24 else 999

        window_issued_bcc = sum(float(b.get("value_out", 0.0) or 0.0) for b in complete_blocks)
        stake_reward_bcc = sum(float(b.get("value_out", 0.0) or 0.0) for b in complete_blocks if b.get("stake_block"))
        mined_reward_bcc = sum(float(b.get("value_out", 0.0) or 0.0) for b in complete_blocks if not b.get("stake_block"))
        avg_reward_per_block_bcc = window_issued_bcc / comp_cnt

        positive_utxo_vals: list[float] = []
        tier_counts = [0] * len(DISPLAY_TIER_LABELS)
        for b in complete_blocks:
            for v in (b.get("out_values_bcc") or []):
                fv = float(v)
                if fv > 0.0:
                    positive_utxo_vals.append(fv)
                    tier_counts[_classify_tier_index(fv)] += 1

        total_tier_utxos = sum(tier_counts)
        size_tiers = [
            {
                "label": label,
                "count": tier_counts[i],
                "pct": (tier_counts[i] / total_tier_utxos * 100.0) if total_tier_utxos > 0 else 0.0,
            }
            for i, label in enumerate(DISPLAY_TIER_LABELS)
        ]

        largest_utxo = max(positive_utxo_vals) if positive_utxo_vals else 0.0
        smallest_utxo = min(positive_utxo_vals) if positive_utxo_vals else None
        median_utxo = statistics.median(positive_utxo_vals) if positive_utxo_vals else 0.0
        max_to_median_ratio = (largest_utxo / median_utxo) if median_utxo > 0 else 0.0
        gini_val = _gini_coefficient(positive_utxo_vals)

        last_dt_local = datetime.fromtimestamp(last_ts).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
        _ = datetime.fromtimestamp(last_ts, tz=timezone.utc)
        last_bits = int(last_blk.get("bits", 0) or 0)
        last_nonce = int(last_blk.get("nonce", 0) or 0)
        versions_in_win = sorted(
            {int(b.get("version", 0) or 0) for b in window if 0 < int(b.get("version", 0) or 0) < 1_000_000}
        )
        last_ver = int(last_blk.get("version", 0) or 0)
        if versions_in_win and 0 < last_ver < 1_000_000:
            if len(versions_in_win) == 1:
                ver_summary = f"version {last_ver}"
            else:
                ver_summary = f"version {last_ver} across {len(versions_in_win)} versions"
        elif versions_in_win:
            ver_summary = f"{len(versions_in_win)} versions"
        else:
            ver_summary = "standard"

        diff_now = _bits_to_diff(last_bits)
        diff_start = _bits_to_diff(int(first_blk.get("bits", 0) or 0)) if win_cnt > 1 else None
        if diff_now and diff_start and diff_start > 0:
            diff_delta_pct = ((diff_now - diff_start) / diff_start) * 100.0
            if abs(diff_delta_pct) < 0.01:
                diff_delta_str = "Steady"
            else:
                sign_d = "+" if diff_delta_pct >= 0 else ""
                diff_delta_str = f"{sign_d}{diff_delta_pct:.2f}%"
        else:
            diff_delta_str = "Steady"

        chronological_100: list[dict[str, Any]] = []
        for orig_idx, b in enumerate(window):
            if orig_idx > 0:
                gap_s = max(0.0, float(window[orig_idx]["ts"]) - float(window[orig_idx - 1]["ts"]))
                gap_fmt = format_duration_short(gap_s)
            else:
                gap_s = -1.0
                gap_fmt = "Steady"
            val_out = float(b.get("value_out", 0.0) or 0.0)
            z_bits = int(b.get("zero_bits", 0) or 0)
            chronological_100.append(
                {
                    "stake_block": bool(b.get("stake_block")),
                    "coinstake_split": bool(b.get("coinstake_split")),
                    "ts": float(b["ts"]),
                    "bits": int(b.get("bits", 0) or 0),
                    "payload_bytes": int(b.get("payload_bytes", 0) or 0),
                    "age": format_age(now - float(b["ts"])),
                    "tx_count": int(b.get("tx_count", 1) or 1),
                    "utxo_count": int(b.get("utxo_count", 0) or 0),
                    "value_out": val_out,
                    "value_out_fmt": f"{val_out:,.4f}",
                    "out_values_bcc": list(b.get("out_values_bcc") or []),
                    "interval_sec": gap_s,
                    "interval_fmt": gap_fmt,
                    "flurry_tag": flurry_tag_by_idx.get(orig_idx, ""),
                    "staker_id": str(b.get("staker_id") or ""),
                    "zero_bits": z_bits,
                    "golden_hash": bool(z_bits >= golden_zero_threshold and z_bits > 0),
                }
            )

        latest_blocks = list(reversed(chronological_100[-STREAM_TAPE_BLOCKS:]))

        result: dict[str, Any] = {
            "new_blocks": added,
            "window_blocks_count": win_cnt,
            "complete_blocks_count": comp_cnt,
            "recent_1h_blocks": recent_1h,
            "tempo_label": tempo_label,
            "first_block_ts": first_ts,
            "last_block_ts": last_ts,
            "last_block_age": format_age(now - last_ts),
            "last_block_local": last_dt_local,
            "blocks_per_hour": f"{blocks_per_hour:.1f}",
            "avg_interval_sec": avg_gap_sec,
            "avg_interval_fmt": format_duration_short(avg_gap_sec) if intervals else "Steady",
            "median_interval_fmt": format_duration_short(median_gap_sec) if median_gap_sec is not None else "Steady",
            "jitter_sd_fmt": format_duration_short(jitter_sd_sec) if len(intervals) > 1 else "Steady",
            "burst_lull_str": burst_lull_str,
            "sub_second_count": sub_second_count,
            "max_flurry_blocks": max_flurry_blocks,
            "min_interval_sec": min_gap_sec,
            "max_interval_sec": max_gap_sec,
            "min_interval_fmt": format_duration_short(min_gap_sec),
            "max_interval_fmt": format_duration_short(max_gap_sec),
            "last_difficulty_fmt": format_difficulty_from_bits(last_bits),
            "diff_delta_str": diff_delta_str,
            "max_zero_bits": max_zero_bits,
            "unique_stakers": unique_stakers,
            "top_staker_share_pct": f"{top_staker_share_pct:.0f}%",
            "magic_hex": f"0x{self.magic_bytes.hex()}",
            "version_summary": ver_summary,
            "last_nonce_hex": f"0x{last_nonce:08x}",
            "max_to_median_str": f"{max_to_median_ratio:.1f} times" if max_to_median_ratio > 0 else "Steady",
            "gini_str": f"{gini_val:.2f}",
            "utxos_per_hour_str": f"{utxos_per_hour:.1f} per hour" if has_valid_span else "Steady",
            "split_out_share_pct": f"{split_out_share_pct:.0f}%",
            "coinstake_split_pct": f"{coinstake_split_pct:.0f}%",
            "avg_payload_bytes": f"{avg_payload_bytes:,.0f} bytes",
            "bytes_per_utxo": f"{bytes_per_utxo:,.0f} bytes" if total_utxos > 0 else "Steady",
            "avg_txs_per_block": f"{avg_txs_per_block:.1f}",
            "user_txs_per_block": f"{user_txs_per_block:.1f}",
            "total_inputs": total_inputs,
            "total_utxos": total_utxos,
            "utxos_per_tx": f"{utxos_per_tx:.2f}",
            "max_txs_in_block": max_txs_in_block,
            "multi_tx_share_pct": multi_tx_share_pct,
            "stake_share_pct": f"{stake_share_pct:.1f}",
            "stake_blocks_in_window": stake_blocks,
            "largest_recent_utxo": f"{largest_utxo:,.4f} BCC" if positive_utxo_vals else "0.0000 BCC",
            "smallest_recent_utxo": f"{smallest_utxo:,.8f} BCC" if smallest_utxo is not None else "0.00000000 BCC",
            "utxos_per_block": f"{utxos_per_block:.1f}",
            "total_window_bcc": f"{window_issued_bcc:,.2f} BCC",
            "window_issued_bcc": f"{window_issued_bcc:,.2f} BCC",
            "stake_reward_bcc": f"{stake_reward_bcc:,.2f} BCC",
            "mined_reward_bcc": f"{mined_reward_bcc:,.2f} BCC",
            "avg_reward_per_block_bcc": f"{avg_reward_per_block_bcc:,.4f} BCC",
            "size_tiers": size_tiers,
            "window_blocks": chronological_100,
            "latest_blocks": latest_blocks,
            "block_strip": latest_blocks,
            "scan_stats": dict(self.last_scan_stats),
        }
        self._cached_snapshot = dict(result)
        return result
