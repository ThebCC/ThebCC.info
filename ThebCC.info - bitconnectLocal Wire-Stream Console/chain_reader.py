from __future__ import annotations

import hashlib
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
BCC_MAGIC_BYTES = bytes.fromhex("325e6f86")
BCCX_MAGIC_BYTES = bytes.fromhex("b8087209")
WINDOW_BLOCKS = 100
TAIL_SEEK_BYTES = 512 * 1024  # Instant 512 KB tail read

BCC_TIER_LABELS = [
    "< 0.1",
    "0.1–1",
    "1–10",
    "10–100",
    "100–1K",
    "1K–5K",
    "5K–10K",
    "10K+",
]

BCCX_TIER_LABELS = [
    "< 960",
    "960–2.5K",
    "2.5K–10K",
    "10K–25K",
    "25K–100K",
    "100K–250K",
    "250K–1M",
    "1M+",
]

DISPLAY_TIER_LABELS = BCC_TIER_LABELS


def get_tier_labels(is_bccx: bool) -> list[str]:
    return BCCX_TIER_LABELS if is_bccx else BCC_TIER_LABELS


def classify_tier_index(val_coin: float, is_bccx: bool = False) -> int:
    if is_bccx:
        if val_coin < 960.0:
            return 0
        if val_coin < 2_500.0:
            return 1
        if val_coin < 10_000.0:
            return 2
        if val_coin < 25_000.0:
            return 3
        if val_coin < 100_000.0:
            return 4
        if val_coin < 250_000.0:
            return 5
        if val_coin < 1_000_000.0:
            return 6
        return 7

    if val_coin < 0.1:
        return 0
    if val_coin < 1.0:
        return 1
    if val_coin < 10.0:
        return 2
    if val_coin < 100.0:
        return 3
    if val_coin < 1_000.0:
        return 4
    if val_coin < 5_000.0:
        return 5
    if val_coin < 10_000.0:
        return 6
    return 7


_classify_tier_index = classify_tier_index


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
        return f"{min_txt} {_plural_unit(rem_s, 'second', 'seconds')} ago" if mins < 15 else f"{min_txt} ago"
    hours, rem_m = divmod(mins, 60)
    if hours < 48:
        return f"{_plural_unit(hours, 'hour', 'hours')} {_plural_unit(rem_m, 'minute', 'minutes')} ago"
    days, rem_h = divmod(hours, 24)
    return f"{_plural_unit(days, 'day', 'days')} {_plural_unit(rem_h, 'hour', 'hours')} ago"


def format_age_compact(seconds: float | int | None) -> str:
    if seconds is None or seconds < 0:
        return "NOW"
    sec = int(seconds)
    if sec < 60:
        return f"{sec}S AGO"
    mins, rem_s = divmod(sec, 60)
    if mins < 60:
        return f"{mins}M {rem_s}S AGO" if mins < 15 else f"{mins}M AGO"
    hours, rem_m = divmod(mins, 60)
    if hours < 48:
        return f"{hours}H {rem_m}M AGO"
    days, rem_h = divmod(hours, 24)
    return f"{days}D {rem_h}H AGO"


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
        return f"{min_txt} {_plural_unit(rem_s, 'second', 'seconds')}" if mins < 20 else min_txt
    hours, rem_m = divmod(mins, 60)
    if hours < 72:
        return f"{_plural_unit(hours, 'hour', 'hours')} {_plural_unit(rem_m, 'minute', 'minutes')}"
    days, rem_h = divmod(hours, 24)
    return f"{_plural_unit(days, 'day', 'days')} {_plural_unit(rem_h, 'hour', 'hours')}"


def _bits_to_diff(bits: int) -> float | None:
    if bits <= 0:
        return None
    exponent = (bits >> 24) & 0xFF
    mantissa = bits & 0x007FFFFF
    if mantissa == 0:
        return None
    target = mantissa * (256 ** (exponent - 3))
    if target <= 0:
        return None
    return (0x0000FFFF * (256 ** (0x1D - 3))) / target


def _double_sha256_hex_be(data: bytes | memoryview) -> str:
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()[::-1].hex()


def _header_leading_zero_bits(header_80: bytes) -> int:
    val = int.from_bytes(hashlib.sha256(hashlib.sha256(header_80).digest()).digest()[::-1], "big")
    return 256 if val <= 0 else max(0, 256 - val.bit_length())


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
    is_bccx = profile_id.lower() in {"bccx", "bitconnectx"}
    folder_names = ["bitconnectx", "BitconnectX"] if is_bccx else ["bitconnect", "BitconnectCoin"]
    appdata = os.environ.get("APPDATA")
    candidates: list[Path] = []
    if appdata:
        candidates.extend(Path(appdata) / fn / "blk0001.dat" for fn in folder_names)
    elif os.name == "posix" and Path.home().joinpath("Library", "Application Support").exists():
        candidates.extend(Path.home() / "Library" / "Application Support" / fn / "blk0001.dat" for fn in folder_names)
    else:
        for fn in folder_names:
            candidates.append(Path.home() / f".{fn.lower()}" / "blk0001.dat")
            candidates.append(Path.home() / fn / "blk0001.dat")

    for candidate in candidates:
        if candidate.exists():
            return candidate
    local_blk = Path.cwd() / ("blk0001_bccx.dat" if is_bccx else "blk0001.dat")
    return local_blk if local_blk.exists() else candidates[0]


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


def _read_script_bytes(buf: memoryview, pos: int) -> tuple[bytes, int]:
    length, pos = _read_varint(buf, pos)
    end = pos + length
    if end > len(buf):
        raise EOFError("Script out of bounds")
    return bytes(buf[pos:end]), end


def _decode_bip34_height(coinbase_script: bytes) -> int | None:
    """Extract BIP34 block height push-int from tx[0] vin[0] scriptSig."""
    if len(coinbase_script) < 2:
        return None
    n_bytes = coinbase_script[0]
    if 1 <= n_bytes <= 6 and len(coinbase_script) >= 1 + n_bytes:
        val = int.from_bytes(coinbase_script[1 : 1 + n_bytes], "little", signed=False)
        if 1 <= val <= 50_000_000:
            return val
    return None


def _classify_output_script(raw_script: bytes) -> tuple[str, str]:
    if not raw_script:
        return "EMPTY", ""
    op0 = raw_script[0]
    if op0 == 0x6A:
        payload = raw_script[2:] if len(raw_script) > 2 else b""
        return "OP_RETURN", "".join(chr(b) if 32 <= b <= 126 else "" for b in payload).strip()[:36]
    if len(raw_script) >= 25 and raw_script[0] == 0x76 and raw_script[1] == 0xA9 and raw_script[-2:] == b"\x88\xac":
        return "P2PKH", ""
    if len(raw_script) >= 35 and raw_script[-1] == 0xAC and raw_script[0] in (0x21, 0x41):
        return "P2PK", ""
    if len(raw_script) == 23 and raw_script[0] == 0xA9 and raw_script[-1] == 0x87:
        return "P2SH", ""
    return "OTHER", ""


def _estimate_staked_input_coin(coinstake_pos_outputs: list[float], is_bccx: bool) -> float | None:
    """
    Reconstruct the true underlying staked UTXO size BEFORE post-hit stake splitting
    and BEFORE block reward inflation.
    """
    if not coinstake_pos_outputs:
        return None
    gross_coinstake = sum(coinstake_pos_outputs)
    if gross_coinstake <= 0.0:
        return None
    est_reward = 1.0 if is_bccx else 1.4
    net_staked = max(0.00000001, gross_coinstake - est_reward) if gross_coinstake > (est_reward * 1.05) else gross_coinstake
    return net_staked


def _parse_txs_from(
    mv: memoryview, start_pos: int, tx_count: int, has_tx_ntime: bool, block_ts: int, is_bccx: bool = False
) -> dict[str, Any]:
    pos = start_pos
    total_out_sat = 0
    total_in_count = 0
    utxo_count = 0
    out_values_coin: list[float] = []
    coinstake_pos_outputs: list[float] = []
    has_coinstake = False
    coinstake_split = False
    staker_script_id = ""
    bip34_height: int | None = None
    script_counts: dict[str, int] = {"P2PK": 0, "P2PKH": 0, "P2SH": 0, "OP_RETURN": 0, "OTHER": 0}
    op_return_texts: list[str] = []
    consolidation_txs = 0
    timelocked_txs = 0
    max_clock_skew_sec = 0
    spent_outpoints: list[tuple[bytes, int]] = []
    created_outpoints: list[tuple[bytes, int, float]] = []

    for tx_idx in range(tx_count):
        tx_start = pos
        if pos + 4 > len(mv):
            raise EOFError("Tx version out of bounds")
        pos += 4

        if has_tx_ntime:
            if pos + 4 > len(mv):
                raise EOFError("Tx ntime out of bounds")
            tx_ntime = struct.unpack_from("<I", mv, pos)[0]
            if tx_ntime < 1_200_000_000 or tx_ntime > 2_200_000_000:
                raise ValueError("Implausible tx_ntime")
            max_clock_skew_sec = max(max_clock_skew_sec, abs(int(block_ts) - int(tx_ntime)))
            pos += 4

        vin_count, pos = _read_varint(mv, pos)
        if vin_count == 0 or vin_count > 50_000:
            raise EOFError("Input count out of bounds")
        total_in_count += vin_count

        is_coinbase_in = False
        tx_spent: list[tuple[bytes, int]] = []
        for vin_i in range(vin_count):
            if pos + 36 > len(mv):
                raise EOFError("Prevout out of bounds")
            prev_hash = bytes(mv[pos : pos + 32])
            prev_n = struct.unpack_from("<I", mv, pos + 32)[0]
            if tx_idx == 0 and vin_i == 0 and prev_hash == (b"\x00" * 32) and prev_n == 0xFFFFFFFF:
                is_coinbase_in = True
            else:
                tx_spent.append((prev_hash, prev_n))
            pos += 36
            in_script, pos = _read_script_bytes(mv, pos)
            if is_coinbase_in and tx_idx == 0 and vin_i == 0:
                bip34_height = _decode_bip34_height(in_script)
            if pos + 4 > len(mv):
                raise EOFError("Sequence out of bounds")
            pos += 4

        vout_count, pos = _read_varint(mv, pos)
        if vout_count == 0 or vout_count > 50_000:
            raise EOFError("Output count out of bounds")

        tx_out_sat = 0
        tx_pos_outputs = 0
        tx_pos_vals: list[float] = []
        first_vout_zero = False
        tx_outputs_for_id: list[tuple[int, float]] = []
        for vout_idx in range(vout_count):
            if pos + 8 > len(mv):
                raise EOFError("Output value out of bounds")
            val_sat = struct.unpack_from("<q", mv, pos)[0]
            if val_sat < 0 or val_sat > 10_000_000_000_000_000:
                raise ValueError("Implausible satoshis")
            pos += 8

            if vout_idx == 0 and val_sat == 0:
                first_vout_zero = True

            raw_script, pos = _read_script_bytes(mv, pos)
            if raw_script:
                s_kind, op_txt = _classify_output_script(raw_script)
                if s_kind in script_counts:
                    script_counts[s_kind] += 1
                if op_txt:
                    op_return_texts.append(op_txt)
                if tx_idx == 1 and val_sat > 0 and not staker_script_id:
                    staker_script_id = hashlib.sha256(raw_script).hexdigest()[:6]

            if val_sat > 0:
                val_coin = val_sat / COIN_UNIT
                tx_out_sat += val_sat
                utxo_count += 1
                tx_pos_outputs += 1
                tx_pos_vals.append(val_coin)
                out_values_coin.append(val_coin)
                tx_outputs_for_id.append((vout_idx, val_coin))

        if vin_count >= 4 and tx_pos_outputs <= 2 and not is_coinbase_in:
            consolidation_txs += 1

        is_this_coinstake = bool(tx_idx == 1 and not is_coinbase_in and (first_vout_zero or tx_out_sat > 0))
        total_out_sat += tx_out_sat
        if is_this_coinstake:
            has_coinstake = True
            coinstake_pos_outputs = tx_pos_vals
            if tx_pos_outputs >= 2:
                coinstake_split = True

        if pos + 4 > len(mv):
            raise EOFError("Locktime out of bounds")
        if struct.unpack_from("<I", mv, pos)[0] > 0:
            timelocked_txs += 1
        pos += 4

        txid_le = hashlib.sha256(hashlib.sha256(mv[tx_start:pos]).digest()).digest()
        spent_outpoints.extend(tx_spent)
        for vo_idx, vo_coin in tx_outputs_for_id:
            created_outpoints.append((txid_le, vo_idx, vo_coin))

    staked_input_coin = _estimate_staked_input_coin(coinstake_pos_outputs, is_bccx=is_bccx) if has_coinstake else None

    return {
        "total_out_sat": total_out_sat,
        "total_in_count": total_in_count,
        "utxo_count": utxo_count,
        "out_values_coin": out_values_coin,
        "staked_input_coin": staked_input_coin,
        "bip34_height": bip34_height,
        "has_coinstake": has_coinstake,
        "coinstake_split": coinstake_split,
        "staker_script_id": staker_script_id,
        "script_counts": script_counts,
        "op_return_texts": op_return_texts,
        "consolidation_txs": consolidation_txs,
        "timelocked_txs": timelocked_txs,
        "max_clock_skew_sec": max_clock_skew_sec,
        "spent_outpoints": spent_outpoints,
        "created_outpoints": created_outpoints,
    }


def _parse_block_payload(raw_block: bytes, block_seq: int = 0, is_bccx: bool = False) -> dict[str, Any] | None:
    if len(raw_block) < 81:
        return None
    mv = memoryview(raw_block)
    version = struct.unpack_from("<I", mv, 0)[0]
    prev_hash_hex = bytes(mv[4:36])[::-1].hex()
    merkle_hex = bytes(mv[36:68]).hex()
    ts, bits, nonce = struct.unpack_from("<III", mv, 68)
    if ts < 1_300_000_000 or ts > 2_100_000_000:
        return None

    block_hash_hex = _double_sha256_hex_be(mv[:80])
    zero_bits = _header_leading_zero_bits(raw_block[:80])
    try:
        tx_count, tx_pos = _read_varint(mv, 80)
        if tx_count <= 0 or tx_count > 50_000:
            return None

        modes = (True, False) if version >= 3 else (False, True)
        for has_tx_ntime in modes:
            try:
                tx_info = _parse_txs_from(mv, tx_pos, tx_count, has_tx_ntime, ts, is_bccx=is_bccx)
                is_stake = bool(tx_info["has_coinstake"])
                return {
                    "seq": block_seq,
                    "bip34_height": tx_info["bip34_height"],
                    "block_hash": block_hash_hex,
                    "prev_hash": prev_hash_hex,
                    "merkle_hex": merkle_hex,
                    "ts": ts,
                    "bits": bits,
                    "nonce": nonce,
                    "zero_bits": zero_bits,
                    "staker_id": tx_info["staker_script_id"] if is_stake else "",
                    "tx_count": tx_count,
                    "in_count": tx_info["total_in_count"],
                    "utxo_count": tx_info["utxo_count"],
                    "consolidation_txs": tx_info["consolidation_txs"],
                    "timelocked_txs": tx_info["timelocked_txs"],
                    "max_clock_skew_sec": tx_info["max_clock_skew_sec"],
                    "script_counts": tx_info["script_counts"],
                    "op_return_texts": tx_info["op_return_texts"],
                    "spent_outpoints": tx_info["spent_outpoints"],
                    "created_outpoints": tx_info["created_outpoints"],
                    "coinstake_split": bool(is_stake and tx_info["coinstake_split"]),
                    "value_out": tx_info["total_out_sat"] / COIN_UNIT,
                    "out_values_bcc": tx_info["out_values_coin"],
                    "staked_input_coin": tx_info["staked_input_coin"],
                    "stake_block": is_stake,
                    "parsed_complete": True,
                }
            except Exception:
                continue
    except Exception:
        pass
    return None


@dataclass
class LiveLatestChainReader:
    """Zero-RPC, Zero-Index Bounded Tail Reader (reads strictly trailing 512 KB on startup)."""

    blk_path: Path
    profile_id: str = "bcc"
    window_size: int = WINDOW_BLOCKS
    magic_bytes: bytes = field(default_factory=lambda: BCC_MAGIC_BYTES)
    offset: int = 0
    _seq_counter: int = 0
    _initialized: bool = False
    _blocks: list[dict[str, Any]] = field(default_factory=list)
    last_scan_stats: dict[str, Any] = field(default_factory=dict)
    _cached_snapshot: dict[str, Any] | None = None
    _base_height_offset: int | None = None
    _last_known_height: int | None = None

    def __post_init__(self) -> None:
        self.path = Path(self.blk_path)
        self.is_bccx = self.profile_id.lower() in {"bccx", "bitconnectx"}
        self.ticker = "BCCX" if self.is_bccx else "BCC"
        if self.is_bccx and self.magic_bytes == BCC_MAGIC_BYTES:
            self.magic_bytes = BCCX_MAGIC_BYTES

    def _fast_count_frames_to_offset(self, target_offset: int) -> int:
        count = 0
        magic = self.magic_bytes
        try:
            with self.path.open("rb") as fh:
                pos = 0
                while pos + 8 <= target_offset:
                    fh.seek(pos)
                    hdr = fh.read(8)
                    if len(hdr) < 8:
                        break
                    if hdr[:4] != magic:
                        pos += 1
                        continue
                    plen = struct.unpack_from("<I", hdr, 4)[0]
                    if plen <= 80 or plen > 8_000_000:
                        pos += 1
                        continue
                    if pos + 8 + plen > target_offset:
                        break
                    count += 1
                    pos += 8 + plen
        except Exception:
            pass
        return count

    def _resolve_window_heights(self, window: list[dict[str, Any]], start_scan_offset: int) -> None:
        if not window:
            return
        anchor_idx = None
        anchor_h = None
        for idx in range(len(window) - 1, -1, -1):
            bh = window[idx].get("bip34_height")
            if isinstance(bh, int) and bh > 0:
                anchor_idx = idx
                anchor_h = bh
                break

        if anchor_idx is not None and anchor_h is not None:
            for i, b in enumerate(window):
                b["height"] = max(1, anchor_h + (i - anchor_idx))
            self._last_known_height = int(window[-1]["height"])
            return

        if self._base_height_offset is None:
            prior_frames = self._fast_count_frames_to_offset(start_scan_offset)
            self._base_height_offset = max(0, prior_frames)

        base_h = self._base_height_offset + max(0, self._seq_counter - len(window))
        for i, b in enumerate(window):
            b["height"] = base_h + i + 1
        self._last_known_height = int(window[-1]["height"])

    def _scan_range(self, start_offset: int, end_offset: int) -> tuple[int, int, dict[str, Any]]:
        t0 = time.perf_counter()
        added = 0
        with self.path.open("rb") as fh:
            fh.seek(start_offset)
            data = fh.read(max(0, end_offset - start_offset))

        idx = 0
        n = len(data)
        last_valid_end = 0
        magic = self.magic_bytes
        while idx + 8 <= n:
            if data[idx : idx + 4] != magic:
                idx += 1
                continue
            payload_len = struct.unpack_from("<I", data, idx + 4)[0]
            start = idx + 8
            end = start + payload_len
            if payload_len <= 80 or payload_len > 8_000_000:
                idx += 1
                continue
            if end > n:
                break
            parsed = _parse_block_payload(data[start:end], block_seq=self._seq_counter + 1, is_bccx=self.is_bccx)
            if parsed is not None:
                self._seq_counter += 1
                self._blocks.append(parsed)
                added += 1
                last_valid_end = end
            idx = end

        new_offset = (start_offset + last_valid_end) if last_valid_end > 0 else start_offset
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return added, new_offset, {"bytes_read": len(data), "blocks_added": added, "scan_ms": round(elapsed_ms, 1)}

    def _scan_file(self, force_tail_jump: bool = False) -> tuple[int, int]:
        if not self.path.exists():
            raise FileNotFoundError(f"Chain file not found: {self.path}")

        file_size = self.path.stat().st_size
        if file_size < self.offset:
            self.offset = 0
            self._initialized = False
            self._blocks.clear()
            self._cached_snapshot = None
            self._base_height_offset = None

        if not self._initialized or force_tail_jump:
            self._blocks.clear()
            self._seq_counter = 0
            self._base_height_offset = None
            start_off = max(0, file_size - TAIL_SEEK_BYTES)
            added, next_off, stats = self._scan_range(start_off, file_size)
            if added < 10 and start_off > 0:
                start_off = max(0, file_size - (4 * 1024 * 1024))
                added, next_off, stats = self._scan_range(start_off, file_size)
            self.offset = next_off
            self._initialized = True
            self.last_scan_stats = stats
            self._blocks = self._blocks[-self.window_size :]
            return added, start_off

        if file_size == self.offset:
            self.last_scan_stats = {"bytes_read": 0, "blocks_added": 0, "scan_ms": 0.1}
            return 0, self.offset

        added, next_off, stats = self._scan_range(self.offset, file_size)
        self.offset = next_off
        self.last_scan_stats = stats
        if len(self._blocks) > self.window_size:
            self._blocks = self._blocks[-self.window_size :]
        return added, self.offset

    def poll_latest(self, force_tail_jump: bool = False) -> dict[str, Any]:
        added, scan_start_off = self._scan_file(force_tail_jump=force_tail_jump)
        now = time.time()
        unit = self.ticker

        if added == 0 and not force_tail_jump and self._cached_snapshot is not None:
            cached = dict(self._cached_snapshot)
            cached["new_blocks"] = 0
            cached["scan_stats"] = dict(self.last_scan_stats)
            last_ts = cached.get("last_block_ts")
            if last_ts:
                cached["last_block_age"] = format_age(now - float(last_ts))
            cached["recent_1h_blocks"] = sum(1 for b in self._blocks if (now - float(b["ts"])) <= 3600.0)
            return cached

        window = self._blocks[-WINDOW_BLOCKS:]
        win_cnt = len(window)
        if win_cnt == 0:
            return {"ticker": unit, "new_blocks": added, "window_blocks_count": 0, "window_blocks": []}

        self._resolve_window_heights(window, scan_start_off)

        intervals: list[float] = []
        sub_second_count = 0
        cur_flurry = 1
        max_flurry = 1
        linked_pairs = 0
        prev_hash_ctr: Counter[str] = Counter()

        for i, b in enumerate(window):
            ph = str(b.get("prev_hash") or "")
            if ph:
                prev_hash_ctr[ph] += 1
            if i > 0:
                if ph and ph == str(window[i - 1].get("block_hash") or ""):
                    linked_pairs += 1
                dt = float(b["ts"]) - float(window[i - 1]["ts"])
                if 0 <= dt < 365 * 24 * 3600:
                    intervals.append(dt)
                if 0 <= dt <= 1.0:
                    sub_second_count += 1
                    cur_flurry += 1
                    max_flurry = max(max_flurry, cur_flurry)
                else:
                    cur_flurry = 1

        chain_continuity_pct = (linked_pairs / max(1, win_cnt - 1) * 100.0) if win_cnt > 1 else 100.0
        stale_sibling_blocks = sum(cnt - 1 for cnt in prev_hash_ctr.values() if cnt > 1)
        min_gap_sec = min(intervals) if intervals else None
        max_gap_sec = max(intervals) if intervals else None
        if len(intervals) >= 4:
            q_vals = statistics.quantiles(intervals, n=4)
            p25_gap_sec, p75_gap_sec = float(q_vals[0]), float(q_vals[2])
        else:
            p25_gap_sec, p75_gap_sec = float(min_gap_sec or 0.0), float(max_gap_sec or 0.0)

        first_blk, last_blk = window[0], window[-1]
        first_ts, last_ts = float(first_blk["ts"]), float(last_blk["ts"])
        raw_span_sec = max(last_ts - first_ts, now - first_ts) if win_cnt > 1 else 0.0
        has_valid_span = win_cnt > 1 and raw_span_sec >= 60.0
        span_sec = raw_span_sec if has_valid_span else 3600.0
        blocks_per_hour = (win_cnt / span_sec) * 3600.0 if has_valid_span else 0.0
        recent_1h = sum(1 for b in window if (now - float(b["ts"])) <= 3600.0)

        created_utxo_map: dict[tuple[bytes, int], float] = {}
        coin_age_samples_days: list[float] = []
        for b in window:
            b_ts = float(b["ts"])
            for ph, pn in (b.get("spent_outpoints") or []):
                mint_ts = created_utxo_map.get((ph, pn))
                if mint_ts is not None:
                    coin_age_samples_days.append(max(0.0, (b_ts - mint_ts) / 86400.0))
            for txid_le, vo_idx, _vo_coin in (b.get("created_outpoints") or []):
                created_utxo_map[(txid_le, vo_idx)] = b_ts

        median_coin_age_days = statistics.median(coin_age_samples_days) if coin_age_samples_days else None

        total_inputs = sum(int(b.get("in_count", 0) or 0) for b in window)
        total_utxos = sum(int(b.get("utxo_count", 0) or 0) for b in window)
        total_consolidations = sum(int(b.get("consolidation_txs", 0) or 0) for b in window)
        total_timelocked = sum(int(b.get("timelocked_txs", 0) or 0) for b in window)
        max_clock_skew = max((int(b.get("max_clock_skew_sec", 0) or 0) for b in window), default=0)

        agg_scripts: Counter[str] = Counter()
        all_op_returns: list[str] = []
        for b in window:
            for sk, sv in (b.get("script_counts") or {}).items():
                agg_scripts[sk] += int(sv or 0)
            for txt in (b.get("op_return_texts") or []):
                if txt and txt not in all_op_returns:
                    all_op_returns.append(txt)

        nonzero_nonces = sum(1 for b in window if int(b.get("nonce", 0) or 0) != 0)
        min_floor_blocks = sum(1 for b in window if int(b.get("bits", 0) or 0) == 0x1E0FFFFF)
        user_txs = sum(max(0, int(b.get("tx_count", 0) or 0) - (2 if b.get("stake_block") else 1)) for b in window)

        stake_blocks = sum(1 for b in window if b.get("stake_block"))
        coinstake_splits = sum(1 for b in window if b.get("coinstake_split"))
        stake_share_pct = (stake_blocks / win_cnt) * 100.0
        coinstake_split_pct = (coinstake_splits / stake_blocks * 100.0) if stake_blocks > 0 else 0.0

        staker_counts: Counter[str] = Counter()
        staker_hours: dict[str, Counter[int]] = {}
        for b in window:
            if not b.get("stake_block"):
                continue
            sid = str(b.get("staker_id") or "")
            if not sid:
                continue
            b_ts = float(b["ts"])
            staker_counts[sid] += 1
            staker_hours.setdefault(sid, Counter())[datetime.fromtimestamp(b_ts, tz=timezone.utc).hour] += 1

        unique_stakers = len(staker_counts)
        ranked_stakers = staker_counts.most_common()
        top_staker_id = ranked_stakers[0][0] if ranked_stakers else ""

        quiet_window_str = "24/7 ACTIVE"
        if top_staker_id and top_staker_id in staker_hours and len(staker_hours[top_staker_id]) <= 16:
            active_hrs = staker_hours[top_staker_id]
            best_start = min(range(24), key=lambda hs: sum(active_hrs[(hs + off) % 24] for off in range(5)))
            quiet_window_str = f"{best_start:02d}:00–{(best_start + 5) % 24:02d}:00 UTC"

        max_zero_bits = max((int(b.get("zero_bits", 0) or 0) for b in window), default=0)
        window_issued = sum(float(b.get("value_out", 0.0) or 0.0) for b in window)

        tier_labels = get_tier_labels(self.is_bccx)
        tier_counts = [0] * len(tier_labels)
        measured_vals: list[float] = []
        sub_960_staked_count = 0

        for b in window:
            if self.is_bccx:
                staked_in = b.get("staked_input_coin")
                if staked_in is not None and float(staked_in) > 0.0:
                    fv = float(staked_in)
                    measured_vals.append(fv)
                    tier_counts[classify_tier_index(fv, is_bccx=True)] += 1
                    if fv < 960.0:
                        sub_960_staked_count += 1
            else:
                for v in (b.get("out_values_bcc") or []):
                    fv = float(v)
                    if fv > 0.0:
                        measured_vals.append(fv)
                        tier_counts[classify_tier_index(fv, is_bccx=False)] += 1

        total_tier_items = max(1, sum(tier_counts))
        size_tiers = [
            {"label": lbl, "count": tier_counts[i], "pct": (tier_counts[i] / total_tier_items) * 100.0}
            for i, lbl in enumerate(tier_labels)
        ]

        net_new_utxos = max(0, total_utxos - total_inputs)
        net_utxos_per_hr = (net_new_utxos / span_sec) * 3600.0 if (has_valid_span and net_new_utxos > 0) else 0.0
        ticket_double_days = (total_utxos / (net_utxos_per_hr * 24.0)) if net_utxos_per_hr > 0 else None

        largest_utxo = max(measured_vals) if measured_vals else 0.0
        smallest_utxo = min(measured_vals) if measured_vals else None
        median_utxo = statistics.median(measured_vals) if measured_vals else 0.0
        gini_val = _gini_coefficient(measured_vals)

        diff_now = _bits_to_diff(int(last_blk.get("bits", 0) or 0))
        diff_start = _bits_to_diff(int(first_blk.get("bits", 0) or 0)) if win_cnt > 1 else None
        if diff_now and diff_start and diff_start > 0:
            diff_delta_pct = ((diff_now - diff_start) / diff_start) * 100.0
            diff_delta_str = "Steady" if abs(diff_delta_pct) < 0.01 else f"{'+' if diff_delta_pct >= 0 else ''}{diff_delta_pct:.2f}%"
        else:
            diff_delta_str = "Steady"

        chronological_100 = [
            {
                "seq": int(b.get("seq", idx + 1)),
                "height": int(b.get("height", idx + 1)),
                "ticker": unit,
                "merkle_hex": str(b.get("merkle_hex") or ""),
                "ts": float(b["ts"]),
                "zero_bits": int(b.get("zero_bits", 0) or 0),
                "value_out_fmt": f"{float(b.get('value_out', 0.0)):,.4f}",
                "out_values_bcc": list(b.get("out_values_bcc") or []),
                "staked_input_coin": b.get("staked_input_coin"),
            }
            for idx, b in enumerate(window)
        ]

        tip_height = int(last_blk.get("height", win_cnt))

        result: dict[str, Any] = {
            "ticker": unit,
            "tip_height": tip_height,
            "tip_hash_short": str(last_blk.get("block_hash") or "")[:12],
            "new_blocks": added,
            "window_blocks_count": win_cnt,
            "recent_1h_blocks": recent_1h,
            "last_block_ts": last_ts,
            "last_block_age": format_age(now - last_ts),
            "last_block_local": datetime.fromtimestamp(last_ts).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"),
            "blocks_per_hour": f"{blocks_per_hour:.1f}",
            "p25_gap_sec": p25_gap_sec,
            "p75_gap_sec": p75_gap_sec,
            "sub_second_count": sub_second_count,
            "max_flurry_blocks": max_flurry,
            "min_interval_fmt": format_duration_short(min_gap_sec),
            "max_interval_fmt": format_duration_short(max_gap_sec),
            "diff_delta_str": diff_delta_str,
            "min_floor_blocks": min_floor_blocks,
            "nonzero_nonces": nonzero_nonces,
            "max_zero_bits": max_zero_bits,
            "unique_stakers": unique_stakers,
            "quiet_window_str": quiet_window_str,
            "ticket_double_days": ticket_double_days,
            "chain_continuity_pct": chain_continuity_pct,
            "stale_sibling_blocks": stale_sibling_blocks,
            "hot_restakes_count": len(coin_age_samples_days),
            "median_coin_age_days": median_coin_age_days,
            "script_counts": dict(agg_scripts),
            "op_return_texts": all_op_returns[:4],
            "total_consolidations": total_consolidations,
            "total_timelocked": total_timelocked,
            "max_clock_skew_sec": max_clock_skew,
            "user_txs_total": user_txs,
            "sub_960_count": sub_960_staked_count if self.is_bccx else 0,
            "gini_str": f"{gini_val:.2f}",
            "coinstake_split_pct": f"{coinstake_split_pct:.0f}%",
            "total_utxos": total_utxos,
            "stake_share_pct": f"{stake_share_pct:.0f}",
            "largest_recent_utxo": f"{largest_utxo:,.4f} {unit}" if measured_vals else f"0.0000 {unit}",
            "smallest_recent_utxo": f"{smallest_utxo:,.4f} {unit}" if smallest_utxo is not None else f"0.0000 {unit}",
            "median_utxo_fmt": f"{median_utxo:,.4f} {unit}",
            "window_issued_bcc": f"{window_issued:,.2f} {unit}",
            "size_tiers": size_tiers,
            "window_blocks": chronological_100,
            "newest_block": chronological_100[-1],
            "scan_stats": dict(self.last_scan_stats),
        }
        self._cached_snapshot = dict(result)
        return result