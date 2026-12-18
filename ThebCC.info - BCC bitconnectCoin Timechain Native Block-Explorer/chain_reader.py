from __future__ import annotations

import hashlib
import os
import statistics
import struct
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

COIN_UNIT = 100_000_000.0
WINDOW_BLOCKS = 100
TAIL_SEEK_BYTES = 512 * 1024
MIN_BLOCK_TS = 1_300_000_000
MAX_BLOCK_TS = 4_100_000_000  # Future-proof through late 21st century

PROFILES: dict[str, dict[str, Any]] = {
    "bcc": {
        "ticker": "BCC",
        "magic": bytes.fromhex("325e6f86"),
        "folders": ["bitconnect", "BitconnectCoin"],
        "local_name": "blk0001.dat",
    },
    "bccx": {
        "ticker": "BCCX",
        "magic": bytes.fromhex("b8087209"),
        "folders": ["bitconnectx", "BitconnectX"],
        "local_name": "blk0001_bccx.dat",
    },
}


def get_profile(profile_id: str = "bcc") -> dict[str, Any]:
    key = (profile_id or "bcc").strip().lower()
    if key in {"bccx", "bitconnectx"}:
        return PROFILES["bccx"]
    return PROFILES["bcc"]


def _plural(value: int, singular: str, plural: str) -> str:
    return f"{value} {singular if abs(value) == 1 else plural}"


def format_age_full(seconds: float | int | None) -> str:
    if seconds is None or seconds < 0:
        return "just now"
    sec = int(seconds)
    if sec < 60:
        return f"{_plural(sec, 'second', 'seconds')} ago"
    mins, rem_s = divmod(sec, 60)
    if mins < 60:
        if mins < 15:
            return f"{_plural(mins, 'minute', 'minutes')} {_plural(rem_s, 'second', 'seconds')} ago"
        return f"{_plural(mins, 'minute', 'minutes')} ago"
    hours, rem_m = divmod(mins, 60)
    if hours < 48:
        return f"{_plural(hours, 'hour', 'hours')} {_plural(rem_m, 'minute', 'minutes')} ago"
    days, rem_h = divmod(hours, 24)
    return f"{_plural(days, 'day', 'days')} {_plural(rem_h, 'hour', 'hours')} ago"


def format_duration_full(seconds: float | int | None) -> str:
    if seconds is None or seconds < 0:
        return "steady pace"
    sec = int(seconds)
    if sec == 0:
        return "under one second"
    if sec < 60:
        return _plural(sec, "second", "seconds")
    mins, rem_s = divmod(sec, 60)
    if mins < 60:
        if mins < 20 and rem_s > 0:
            return f"{_plural(mins, 'minute', 'minutes')} {_plural(rem_s, 'second', 'seconds')}"
        return _plural(mins, "minute", "minutes")
    hours, rem_m = divmod(mins, 60)
    if hours < 72:
        if rem_m > 0:
            return f"{_plural(hours, 'hour', 'hours')} {_plural(rem_m, 'minute', 'minutes')}"
        return _plural(hours, "hour", "hours")
    days, rem_h = divmod(hours, 24)
    if rem_h > 0:
        return f"{_plural(days, 'day', 'days')} {_plural(rem_h, 'hour', 'hours')}"
    return _plural(days, "day", "days")


def _double_sha256_hex_be(data: bytes | memoryview) -> str:
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()[::-1].hex()


def _header_leading_zero_bits(header_80: bytes | memoryview) -> int:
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


def _size_tiers(values: list[float]) -> list[dict[str, Any]]:
    bounds = [
        ("under 0.1", 0.0, 0.1),
        ("0.1 to 1", 0.1, 1.0),
        ("1 to 10", 1.0, 10.0),
        ("10 to 100", 10.0, 100.0),
        ("100 and above", 100.0, float("inf")),
    ]
    total = len(values)
    return [
        {
            "label": label,
            "count": (cnt := sum(1 for v in values if lo <= v < hi)),
            "pct": (cnt / total * 100.0) if total > 0 else 0.0,
        }
        for label, lo, hi in bounds
    ]


def default_blk_path(profile_id: str = "bcc") -> Path:
    profile = get_profile(profile_id)
    folder_names: list[str] = profile["folders"]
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
    local_blk = Path.cwd() / str(profile["local_name"])
    return local_blk if local_blk.exists() else candidates[0]


def _read_varint(buf: bytes | memoryview, pos: int) -> tuple[int, int]:
    if pos >= len(buf):
        raise EOFError("Variable integer out of bounds")
    first = buf[pos]
    pos += 1
    if first < 0xFD:
        return first, pos
    if first == 0xFD:
        if pos + 2 > len(buf):
            raise EOFError("Sixteen-bit variable integer out of bounds")
        return struct.unpack_from("<H", buf, pos)[0], pos + 2
    if first == 0xFE:
        if pos + 4 > len(buf):
            raise EOFError("Thirty-two-bit variable integer out of bounds")
        return struct.unpack_from("<I", buf, pos)[0], pos + 4
    if pos + 8 > len(buf):
        raise EOFError("Sixty-four-bit variable integer out of bounds")
    return struct.unpack_from("<Q", buf, pos)[0], pos + 8


def _read_script_bytes(buf: bytes | memoryview, pos: int) -> tuple[bytes, int]:
    length, pos = _read_varint(buf, pos)
    end = pos + length
    if end > len(buf):
        raise EOFError("Script out of bounds")
    return bytes(buf[pos:end]), end


def _decode_bip34_height(coinbase_script: bytes) -> int | None:
    if len(coinbase_script) < 2:
        return None
    n_bytes = coinbase_script[0]
    if 1 <= n_bytes <= 6 and len(coinbase_script) >= 1 + n_bytes:
        val = int.from_bytes(coinbase_script[1 : 1 + n_bytes], "little", signed=False)
        if 1 <= val <= 500_000_000:
            return val
    return None


def _classify_output_script(raw_script: bytes) -> tuple[str, str]:
    if not raw_script:
        return "Empty script", ""
    if raw_script[0] == 0x6A:
        payload = raw_script[2:] if len(raw_script) > 2 else b""
        return "Data note", "".join(chr(b) if 32 <= b <= 126 else "" for b in payload).strip()[:36]
    if len(raw_script) >= 25 and raw_script[0] == 0x76 and raw_script[1] == 0xA9 and raw_script[-2:] == b"\x88\xac":
        return "Pay to public key hash", ""
    if len(raw_script) >= 35 and raw_script[-1] == 0xAC and raw_script[0] in (0x21, 0x41):
        return "Pay to public key", ""
    if len(raw_script) == 23 and raw_script[0] == 0xA9 and raw_script[-1] == 0x87:
        return "Pay to script hash", ""
    return "Other script", ""


def _parse_txs_from(mv: memoryview, start_pos: int, tx_count: int, has_tx_ntime: bool) -> dict[str, Any]:
    pos = start_pos
    total_out_sat = 0
    total_in_count = 0
    utxo_count = 0
    out_values_coin: list[float] = []
    has_coinstake = False
    coinstake_split = False
    staker_script_id = ""
    bip34_height: int | None = None
    script_counts: Counter[str] = Counter()
    op_return_texts: list[str] = []
    consolidation_txs = 0
    timelocked_txs = 0
    tx_records: list[dict[str, Any]] = []

    for tx_idx in range(tx_count):
        tx_start = pos
        if pos + 4 > len(mv):
            raise EOFError("Transaction version out of bounds")
        tx_ver = struct.unpack_from("<i", mv, pos)[0]
        pos += 4

        tx_ntime: int | None = None
        if has_tx_ntime:
            if pos + 4 > len(mv):
                raise EOFError("Transaction timestamp out of bounds")
            tx_ntime = struct.unpack_from("<I", mv, pos)[0]
            if tx_ntime < 1_200_000_000 or tx_ntime > MAX_BLOCK_TS + 100_000_000:
                raise ValueError("Implausible transaction timestamp")
            pos += 4

        vin_count, pos = _read_varint(mv, pos)
        if vin_count == 0 or vin_count > 50_000:
            raise EOFError("Input count out of bounds")
        total_in_count += vin_count

        is_coinbase_in = False
        vin_entries: list[dict[str, Any]] = []
        for vin_i in range(vin_count):
            if pos + 36 > len(mv):
                raise EOFError("Previous output reference out of bounds")
            prev_hash_hex = bytes(mv[pos : pos + 32])[::-1].hex()
            prev_n = struct.unpack_from("<I", mv, pos + 32)[0]
            if tx_idx == 0 and vin_i == 0 and prev_hash_hex == ("00" * 32) and prev_n == 0xFFFFFFFF:
                is_coinbase_in = True
            pos += 36
            in_script, pos = _read_script_bytes(mv, pos)
            if is_coinbase_in and tx_idx == 0 and vin_i == 0:
                bip34_height = _decode_bip34_height(in_script)
            if pos + 4 > len(mv):
                raise EOFError("Sequence out of bounds")
            seq_num = struct.unpack_from("<I", mv, pos)[0]
            pos += 4
            vin_entries.append(
                {
                    "prev_txid": prev_hash_hex,
                    "prev_vout": prev_n,
                    "sequence": seq_num,
                    "script_sig_hex": in_script.hex(),
                    "script_sig_len": len(in_script),
                }
            )

        vout_count, pos = _read_varint(mv, pos)
        if vout_count == 0 or vout_count > 50_000:
            raise EOFError("Output count out of bounds")

        tx_out_sat = 0
        tx_pos_outputs = 0
        first_vout_zero = False
        vout_entries: list[dict[str, Any]] = []
        for vout_idx in range(vout_count):
            if pos + 8 > len(mv):
                raise EOFError("Output value out of bounds")
            val_sat = struct.unpack_from("<q", mv, pos)[0]
            if val_sat < 0 or val_sat > 10_000_000_000_000_000:
                raise ValueError("Implausible coin value")
            pos += 8

            if vout_idx == 0 and val_sat == 0:
                first_vout_zero = True

            raw_script, pos = _read_script_bytes(mv, pos)
            s_kind = "Empty script"
            if raw_script:
                s_kind, op_txt = _classify_output_script(raw_script)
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
                out_values_coin.append(val_coin)

            vout_entries.append(
                {
                    "n": vout_idx,
                    "value_sat": val_sat,
                    "value_coin": val_sat / COIN_UNIT,
                    "script_kind": s_kind,
                    "script_pubkey_hex": raw_script.hex(),
                    "script_pubkey_len": len(raw_script),
                }
            )

        if vin_count >= 4 and tx_pos_outputs <= 2 and not is_coinbase_in:
            consolidation_txs += 1

        is_this_coinstake = bool(tx_idx == 1 and not is_coinbase_in and (first_vout_zero or tx_out_sat > 0))
        total_out_sat += tx_out_sat
        if is_this_coinstake:
            has_coinstake = True
            if tx_pos_outputs >= 2:
                coinstake_split = True

        if pos + 4 > len(mv):
            raise EOFError("Locktime out of bounds")
        locktime_val = struct.unpack_from("<I", mv, pos)[0]
        if locktime_val > 0:
            timelocked_txs += 1
        pos += 4

        raw_tx_hex = bytes(mv[tx_start:pos]).hex()
        txid_hex = hashlib.sha256(hashlib.sha256(mv[tx_start:pos]).digest()).digest()[::-1].hex()
        tx_records.append(
            {
                "tx_idx": tx_idx,
                "tx_version": tx_ver,
                "tx_ntime": tx_ntime,
                "locktime": locktime_val,
                "tx_bytes": pos - tx_start,
                "txid": txid_hex,
                "vin_count": vin_count,
                "vout_count": vout_count,
                "out_sat": tx_out_sat,
                "out_coin": tx_out_sat / COIN_UNIT,
                "is_coinbase": is_coinbase_in,
                "is_coinstake": is_this_coinstake,
                "vins": vin_entries,
                "vouts": vout_entries,
                "raw_tx_hex": raw_tx_hex,
            }
        )

    return {
        "total_out_sat": total_out_sat,
        "total_in_count": total_in_count,
        "utxo_count": utxo_count,
        "out_values_coin": out_values_coin,
        "bip34_height": bip34_height,
        "has_coinstake": has_coinstake,
        "coinstake_split": coinstake_split,
        "staker_script_id": staker_script_id,
        "script_counts": dict(script_counts),
        "op_return_texts": op_return_texts,
        "consolidation_txs": consolidation_txs,
        "timelocked_txs": timelocked_txs,
        "tx_records": tx_records,
    }


def _parse_block_payload(raw_block: bytes | memoryview, block_seq: int = 0) -> dict[str, Any] | None:
    if len(raw_block) < 81:
        return None
    mv = memoryview(raw_block)
    version = struct.unpack_from("<I", mv, 0)[0]
    prev_hash_hex = bytes(mv[4:36])[::-1].hex()
    merkle_hex = bytes(mv[36:68]).hex()
    ts, bits, nonce = struct.unpack_from("<III", mv, 68)
    if ts < MIN_BLOCK_TS or ts > MAX_BLOCK_TS:
        return None

    raw_header_80_hex = bytes(mv[:80]).hex()
    raw_payload_hex = bytes(mv).hex()
    block_hash_hex = _double_sha256_hex_be(mv[:80])
    zero_bits = _header_leading_zero_bits(mv[:80])
    try:
        tx_count, tx_pos = _read_varint(mv, 80)
        if tx_count <= 0 or tx_count > 50_000:
            return None

        modes = (True, False) if version >= 3 else (False, True)
        for has_tx_ntime in modes:
            try:
                tx_info = _parse_txs_from(mv, tx_pos, tx_count, has_tx_ntime)
                is_stake = bool(tx_info["has_coinstake"])
                out_coin = tx_info["total_out_sat"] / COIN_UNIT
                return {
                    "seq": block_seq,
                    "version": version,
                    "has_tx_ntime": has_tx_ntime,
                    "payload_bytes": len(raw_block),
                    "bip34_height": tx_info["bip34_height"],
                    "block_hash": block_hash_hex,
                    "prev_hash": prev_hash_hex,
                    "merkle_hex": merkle_hex,
                    "ts": ts,
                    "bits_u32": bits,
                    "nonce_u32": nonce,
                    "bits_hex": f"0x{bits:08x}",
                    "nonce_hex": f"0x{nonce:08x}",
                    "zero_bits": zero_bits,
                    "staker_id": tx_info["staker_script_id"] if is_stake else "",
                    "tx_count": tx_count,
                    "in_count": tx_info["total_in_count"],
                    "utxo_count": tx_info["utxo_count"],
                    "consolidation_txs": tx_info["consolidation_txs"],
                    "timelocked_txs": tx_info["timelocked_txs"],
                    "script_counts": tx_info["script_counts"],
                    "op_return_texts": tx_info["op_return_texts"],
                    "tx_records": tx_info["tx_records"],
                    "coinstake_split": bool(is_stake and tx_info["coinstake_split"]),
                    "value_out_sat": tx_info["total_out_sat"],
                    "value_out": out_coin,
                    "value_out_fmt": f"{out_coin:,.4f}",
                    "out_values_coin": tx_info["out_values_coin"],
                    "stake_block": is_stake,
                    "raw_header_80_hex": raw_header_80_hex,
                    "raw_payload_hex": raw_payload_hex,
                }
            except Exception:
                continue
    except Exception:
        pass
    return None


@dataclass
class LiveLatestChainReader:
    """Zero-RPC, Zero-Index Bounded Tail Reader + Fast Lookup."""

    blk_path: Path
    profile_id: str = "bcc"
    window_size: int = WINDOW_BLOCKS
    offset: int = 0
    _seq_counter: int = 0
    _initialized: bool = False
    _blocks: list[dict[str, Any]] = field(default_factory=list)
    last_scan_stats: dict[str, Any] = field(default_factory=dict)
    _cached_snapshot: dict[str, Any] | None = None
    _base_height_offset: int | None = None

    def __post_init__(self) -> None:
        self.profile = get_profile(self.profile_id)
        self.ticker = str(self.profile["ticker"])
        self.magic_bytes: bytes = self.profile["magic"]
        self.set_path(self.blk_path)

    def set_path(self, new_path: Path) -> None:
        self.path = Path(new_path)
        self.offset = 0
        self._seq_counter = 0
        self._initialized = False
        self._blocks.clear()
        self._cached_snapshot = None
        self._base_height_offset = None
        self._ram_height_offsets: dict[int, int] = {}
        self._ram_hash_offsets: dict[str, int] = {}
        self._ram_index_pos: int = 0
        self._ram_index_seq: int = 0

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
            return

        if self._base_height_offset is None:
            self._base_height_offset = max(0, self._fast_count_frames_to_offset(start_scan_offset))

        base_h = self._base_height_offset + max(0, self._seq_counter - len(window))
        for i, b in enumerate(window):
            b["height"] = base_h + i + 1

    def _scan_range(self, start_offset: int, end_offset: int) -> tuple[int, int, dict[str, Any]]:
        t0 = time.perf_counter()
        added = 0
        seen_keys = {
            (str(b.get("block_hash") or ""), int(b.get("file_offset", -1))) for b in self._blocks
        }
        with self.path.open("rb") as fh:
            fh.seek(start_offset)
            data = fh.read(max(0, end_offset - start_offset))

        mv = memoryview(data)
        idx = 0
        n = len(data)
        last_valid_end = 0
        magic = self.magic_bytes
        while idx + 8 <= n:
            hit = data.find(magic, idx)
            if hit < 0 or hit + 8 > n:
                break
            payload_len = struct.unpack_from("<I", mv, hit + 4)[0]
            start = hit + 8
            end = start + payload_len
            if payload_len <= 80 or payload_len > 8_000_000:
                idx = hit + 1
                continue
            if end > n:
                break
            parsed = _parse_block_payload(mv[start:end], block_seq=self._seq_counter + 1)
            if parsed is not None:
                abs_off = start_offset + hit
                bhash = str(parsed.get("block_hash") or "").lower()
                dedup_key = (bhash, abs_off)
                if dedup_key not in seen_keys:
                    seen_keys.add(dedup_key)
                    parsed["file_offset"] = abs_off
                    parsed["wire_frame_len"] = 8 + payload_len
                    self._seq_counter += 1
                    self._blocks.append(parsed)
                    added += 1
                    if bhash:
                        self._ram_hash_offsets[bhash] = abs_off
                last_valid_end = end
            idx = end

        new_offset = (start_offset + last_valid_end) if last_valid_end > 0 else start_offset
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return added, new_offset, {"bytes_read": len(data), "blocks_added": added, "scan_ms": round(elapsed_ms, 1)}

    def _scan_file(self, force_tail_jump: bool = False) -> tuple[int, int]:
        if not self.path.exists():
            raise FileNotFoundError(f"Block data file not found: {self.path}")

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

    def _read_block_at_offset(self, abs_offset: int, fallback_height: int | None = None) -> dict[str, Any] | None:
        magic = self.magic_bytes
        with self.path.open("rb") as fh:
            fh.seek(abs_offset)
            hdr = fh.read(8)
            if len(hdr) < 8 or hdr[:4] != magic:
                return None
            plen = struct.unpack_from("<I", hdr, 4)[0]
            if plen <= 80 or plen > 8_000_000:
                return None
            payload = fh.read(plen)
            if len(payload) < plen:
                return None
        parsed = _parse_block_payload(payload, block_seq=fallback_height or 0)
        if parsed is None:
            return None
        parsed["file_offset"] = abs_offset
        parsed["wire_frame_len"] = 8 + plen
        bh = parsed.get("bip34_height")
        parsed["height"] = int(bh) if isinstance(bh, int) and bh > 0 else int(fallback_height or 0)
        parsed["value_out_fmt"] = f"{float(parsed.get('value_out', 0.0)):,.4f}"
        parsed["ticker"] = self.ticker
        return parsed

    def find_block_in_chain(
        self,
        query: str,
        progress_cb: Any = None,
        stop_event: Any = None,
        on_hit_cb: Any = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """Search loaded memory first, then stream read-only file chunks."""
        q = (query or "").strip()
        if not q:
            return None, "Enter a block number, block hash, or transaction identifier."

        cleaned_num = q.lstrip("#").replace(",", "").replace(" ", "").strip()
        target_h = int(cleaned_num) if cleaned_num.isdigit() else None
        q_low = q.lower()

        for b in reversed(self._blocks):
            b_h = int(b.get("height", 0) or 0)
            b_hash = str(b.get("block_hash") or "").lower()
            if target_h is not None and b_h == target_h:
                out = dict(b)
                out["ticker"] = self.ticker
                return out, f"Matched block #{b_h:,} in active memory."
            if len(q) >= 6 and q_low in b_hash:
                out = dict(b)
                out["ticker"] = self.ticker
                return out, f"Matched block hash on block #{b_h:,} in active memory."
            if len(q) >= 12:
                for tr in (b.get("tx_records") or []):
                    txid_s = str(tr.get("txid") or "").lower()
                    if txid_s.startswith(q_low) or q_low in txid_s:
                        out = dict(b)
                        out["ticker"] = self.ticker
                        out["matched_txid"] = str(tr.get("txid") or "")
                        return out, f"Matched transaction in block #{b_h:,} in active memory."

        if target_h is not None and target_h in self._ram_height_offsets:
            blk = self._read_block_at_offset(self._ram_height_offsets[target_h], fallback_height=target_h)
            if blk is not None:
                return blk, f"Jumped directly to block #{target_h:,}."
        if len(q) >= 6:
            for h_key, off in self._ram_hash_offsets.items():
                if h_key.startswith(q_low) or q_low in h_key:
                    matched_h = next((k for k, v in self._ram_height_offsets.items() if v == off), 0)
                    blk = self._read_block_at_offset(off, fallback_height=matched_h)
                    if blk is not None:
                        return blk, "Jumped directly to matching block hash."

        if not self.path.exists():
            raise FileNotFoundError(f"Block data file not found: {self.path}")

        file_size = self.path.stat().st_size
        if file_size < self._ram_index_pos:
            self._ram_height_offsets.clear()
            self._ram_hash_offsets.clear()
            self._ram_index_pos = 0
            self._ram_index_seq = 0

        magic = self.magic_bytes
        chunk_size = 8 * 1024 * 1024
        scanned_frames = 0
        want_tx_scan = target_h is None and len(q) >= 16

        with self.path.open("rb") as fh:
            pos = self._ram_index_pos
            while pos + 8 <= file_size:
                if stop_event is not None and stop_event.is_set():
                    return None, "Lookup stopped."
                fh.seek(pos)
                buf = fh.read(min(chunk_size, file_size - pos))
                if len(buf) < 8:
                    break

                mv = memoryview(buf)
                idx = 0
                n = len(buf)
                consumed = 0

                while idx + 8 <= n:
                    if stop_event is not None and stop_event.is_set():
                        return None, "Lookup stopped."
                    hit = buf.find(magic, idx)
                    if hit < 0 or hit + 8 > n:
                        break
                    plen = struct.unpack_from("<I", mv, hit + 4)[0]
                    frame_end = hit + 8 + plen
                    if plen <= 80 or plen > 8_000_000:
                        idx = hit + 1
                        continue
                    if frame_end > n:
                        break

                    abs_start = pos + hit
                    payload = mv[hit + 8 : frame_end]
                    self._ram_index_seq += 1
                    scanned_frames += 1

                    if len(payload) >= 81:
                        ts = struct.unpack_from("<I", payload, 68)[0]
                        if MIN_BLOCK_TS <= ts <= MAX_BLOCK_TS:
                            bhash = _double_sha256_hex_be(payload[:80]).lower()
                            height = self._ram_index_seq
                            try:
                                tx_cnt, tpos = _read_varint(payload, 80)
                                if 1 <= tx_cnt <= 50_000 and tpos + 4 <= len(payload):
                                    tpos += 4
                                    if struct.unpack_from("<I", payload, 0)[0] >= 3 and tpos + 4 <= len(payload):
                                        tpos += 4
                                    vin_cnt, tpos = _read_varint(payload, tpos)
                                    if vin_cnt >= 1 and tpos + 36 <= len(payload):
                                        tpos += 36
                                        in_scr, _ = _read_script_bytes(payload, tpos)
                                        bh = _decode_bip34_height(in_scr)
                                        if isinstance(bh, int) and bh > 0:
                                            height = bh
                            except Exception:
                                pass

                            self._ram_height_offsets[height] = abs_start
                            if bhash:
                                self._ram_hash_offsets[bhash] = abs_start

                            matched_now = (target_h is not None and height == target_h) or (
                                len(q) >= 6 and (bhash.startswith(q_low) or q_low in bhash)
                            )
                            if not matched_now and want_tx_scan:
                                full_blk = _parse_block_payload(payload, block_seq=height)
                                if full_blk:
                                    for tr in (full_blk.get("tx_records") or []):
                                        txid_s = str(tr.get("txid") or "").lower()
                                        if txid_s.startswith(q_low) or q_low in txid_s:
                                            full_blk["file_offset"] = abs_start
                                            full_blk["wire_frame_len"] = 8 + plen
                                            full_blk["height"] = height
                                            full_blk["matched_txid"] = str(tr.get("txid") or "")
                                            full_blk["ticker"] = self.ticker
                                            self._ram_index_pos = frame_end
                                            msg = f"Matched transaction in block #{height:,} after checking {scanned_frames:,} blocks."
                                            if callable(on_hit_cb):
                                                on_hit_cb(full_blk, msg)
                                            return full_blk, msg

                            if matched_now:
                                self._ram_index_pos = frame_end
                                blk = self._read_block_at_offset(abs_start, fallback_height=height)
                                if blk is not None:
                                    msg = f"Matched block #{blk['height']:,} after checking {scanned_frames:,} blocks."
                                    if callable(on_hit_cb):
                                        on_hit_cb(blk, msg)
                                    return blk, msg

                    idx = frame_end
                    consumed = frame_end

                if consumed <= 0:
                    break
                pos += consumed
                self._ram_index_pos = pos

                if callable(progress_cb):
                    pct = (pos / max(1, file_size)) * 100.0
                    progress_cb(f"Scanning block history... {pct:.1f}% complete")

        if target_h is not None:
            return None, f"Block #{target_h:,} was not found in the scanned file."
        return None, f"No block or transaction matched '{q}'."

    def poll_latest(self, force_tail_jump: bool = False) -> dict[str, Any]:
        added, scan_start_off = self._scan_file(force_tail_jump=force_tail_jump)
        now = time.time()
        unit = self.ticker
        file_size = self.path.stat().st_size if self.path.exists() else 0

        if added == 0 and not force_tail_jump and self._cached_snapshot is not None:
            cached = dict(self._cached_snapshot)
            cached["new_blocks"] = 0
            cached["file_size_bytes"] = file_size
            cached["read_offset_bytes"] = self.offset
            cached["scan_stats"] = dict(self.last_scan_stats)
            last_ts = cached.get("last_block_ts")
            if last_ts:
                cached["last_block_age"] = format_age_full(now - float(last_ts))
            return cached

        raw_window = self._blocks[-WINDOW_BLOCKS:]
        deduped_window: list[dict[str, Any]] = []
        seen_hashes: set[str] = set()
        for blk in raw_window:
            bh = str(blk.get("block_hash") or "").lower()
            if bh and bh in seen_hashes:
                continue
            if bh:
                seen_hashes.add(bh)
            deduped_window.append(blk)

        window = deduped_window
        win_cnt = len(window)
        if win_cnt == 0:
            return {
                "ticker": unit,
                "new_blocks": added,
                "window_blocks_count": 0,
                "window_blocks": [],
                "size_tiers": [],
            }

        self._resolve_window_heights(window, scan_start_off)

        intervals: list[float] = []
        known_hashes: set[str] = set()
        for i, b in enumerate(window):
            bhash = str(b.get("block_hash") or "")
            ph = str(b.get("prev_hash") or "")
            b["prev_link_verified"] = bool(ph and ph in known_hashes)
            if bhash:
                known_hashes.add(bhash)

            if i > 0:
                dt = float(b["ts"]) - float(window[i - 1]["ts"])
                b["mined_duration_fmt"] = format_duration_full(dt) if 0 <= dt < 365 * 24 * 3600 else "unknown gap"
                if 0 <= dt < 365 * 24 * 3600:
                    intervals.append(dt)
            else:
                b["mined_duration_fmt"] = "first block in loaded window"

        min_gap_sec = min(intervals) if intervals else None
        max_gap_sec = max(intervals) if intervals else None
        median_gap_sec = statistics.median(intervals) if intervals else None

        first_ts, last_ts = float(window[0]["ts"]), float(window[-1]["ts"])
        window_span_sec = max(0.0, last_ts - first_ts) if win_cnt > 1 else 0.0
        blocks_per_hour = ((win_cnt - 1) / window_span_sec) * 3600.0 if window_span_sec > 0.0 else 0.0

        total_inputs = sum(int(b.get("in_count", 0) or 0) for b in window)
        total_utxos = sum(int(b.get("utxo_count", 0) or 0) for b in window)
        stake_blocks = sum(1 for b in window if b.get("stake_block"))
        coinstake_splits = sum(1 for b in window if b.get("coinstake_split"))
        stake_share_pct = (stake_blocks / win_cnt) * 100.0
        coinstake_split_pct = (coinstake_splits / stake_blocks * 100.0) if stake_blocks > 0 else 0.0

        measured_vals = [float(v) for b in window for v in (b.get("out_values_coin") or []) if float(v) > 0.0]
        gini_val = _gini_coefficient(measured_vals)

        chronological_100 = [
            {
                "seq": int(b.get("seq", idx + 1)),
                "height": int(b.get("height", idx + 1)),
                "version": int(b.get("version", 1) or 1),
                "has_tx_ntime": bool(b.get("has_tx_ntime", False)),
                "payload_bytes": int(b.get("payload_bytes", 0) or 0),
                "wire_frame_len": int(b.get("wire_frame_len", 0) or 0),
                "file_offset": int(b.get("file_offset", 0) or 0),
                "ticker": unit,
                "block_hash": str(b.get("block_hash") or ""),
                "prev_hash": str(b.get("prev_hash") or ""),
                "prev_link_verified": bool(b.get("prev_link_verified", False)),
                "mined_duration_fmt": str(b.get("mined_duration_fmt") or "unknown"),
                "merkle_hex": str(b.get("merkle_hex") or ""),
                "ts": float(b["ts"]),
                "zero_bits": int(b.get("zero_bits", 0) or 0),
                "bits_u32": int(b.get("bits_u32", 0) or 0),
                "nonce_u32": int(b.get("nonce_u32", 0) or 0),
                "bits_hex": str(b.get("bits_hex") or "0x00000000"),
                "nonce_hex": str(b.get("nonce_hex") or "0x00000000"),
                "tx_count": int(b.get("tx_count", 0) or 0),
                "in_count": int(b.get("in_count", 0) or 0),
                "utxo_count": int(b.get("utxo_count", 0) or 0),
                "stake_block": bool(b.get("stake_block")),
                "coinstake_split": bool(b.get("coinstake_split")),
                "staker_id": str(b.get("staker_id") or ""),
                "script_counts": dict(b.get("script_counts") or {}),
                "op_return_texts": list(b.get("op_return_texts") or []),
                "tx_records": list(b.get("tx_records") or []),
                "consolidation_txs": int(b.get("consolidation_txs", 0) or 0),
                "timelocked_txs": int(b.get("timelocked_txs", 0) or 0),
                "value_out_sat": int(b.get("value_out_sat", 0) or 0),
                "value_out": float(b.get("value_out", 0.0)),
                "value_out_fmt": f"{float(b.get('value_out', 0.0)):,.4f}",
                "out_values_coin": list(b.get("out_values_coin") or []),
                "raw_header_80_hex": str(b.get("raw_header_80_hex") or ""),
                "raw_payload_hex": str(b.get("raw_payload_hex") or ""),
            }
            for idx, b in enumerate(window)
        ]

        result: dict[str, Any] = {
            "ticker": unit,
            "tip_height": int(window[-1].get("height", win_cnt)),
            "tip_hash_short": str(window[-1].get("block_hash") or "")[:12],
            "file_size_bytes": file_size,
            "read_offset_bytes": self.offset,
            "magic_hex": f"0x{self.magic_bytes.hex()}",
            "new_blocks": added,
            "window_blocks_count": win_cnt,
            "last_block_ts": last_ts,
            "last_block_age": format_age_full(now - last_ts),
            "blocks_per_hour": f"{blocks_per_hour:.1f}",
            "median_interval_sec": median_gap_sec,
            "median_interval_fmt": format_duration_full(median_gap_sec),
            "min_interval_fmt": format_duration_full(min_gap_sec),
            "max_interval_fmt": format_duration_full(max_gap_sec),
            "gini_str": f"{gini_val:.2f}",
            "median_utxo_fmt": f"{statistics.median(measured_vals):,.4f} {unit}" if measured_vals else f"0.0000 {unit}",
            "size_tiers": _size_tiers(measured_vals),
            "coinstake_split_pct": f"{coinstake_split_pct:.0f}%",
            "total_inputs": total_inputs,
            "total_utxos": total_utxos,
            "stake_share_pct": f"{stake_share_pct:.0f}",
            "window_blocks": chronological_100,
            "newest_block": chronological_100[-1],
            "scan_stats": dict(self.last_scan_stats),
        }
        self._cached_snapshot = dict(result)
        return result
