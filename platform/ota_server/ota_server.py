"""Server OTA & Registri Firmware Kelas 5C (Kontrak OTA v1.0 — Lampiran B).

Fungsi:
  - Mendaftarkan biner firmware ke registri (versi, version_code, SHA-256, ukuran, tanggal, catatan)
  - Membangkitkan manifes OTA sesuai Lampiran B -> publish ke iot5/{tenant}/{device_id}/ota/offer
  - Memotong biner menjadi chunk 1024 byte base64 + chunk_sha256 -> publish ke ota/chunk
    dengan pengendalian laju <= 20 chunk/detik (interval >= 55 ms).
"""

from __future__ import annotations

import base64
import csv
import hashlib
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
REGISTRY_CSV = ROOT / "hasil" / "registri_firmware.csv"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_manifest(
    campaign_id: str,
    device_id: str,
    fw_version: str,
    fw_version_code: int,
    binary: bytes,
    chunk_size: int = 1024,
    min_fw_version_code: int = 10000,
    allow_downgrade: bool = False,
    timeout_unduh_s: int = 120,
    timeout_self_test_s: int = 30,
    override_sha256: str | None = None,
) -> dict:
    chunk_count = math.ceil(len(binary) / chunk_size)
    return {
        "schema_version": "1.0",
        "campaign_id": campaign_id,
        "device_id": device_id,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "fw_version": fw_version,
        "fw_version_code": fw_version_code,
        "fw_sha256": override_sha256 or sha256_bytes(binary),
        "fw_size_byte": len(binary),
        "chunk_size_byte": chunk_size,
        "chunk_count": chunk_count,
        "chunk_encoding": "base64",
        "min_fw_version_code": min_fw_version_code,
        "allow_downgrade": allow_downgrade,
        "timeout_unduh_s": timeout_unduh_s,
        "timeout_self_test_s": timeout_self_test_s,
    }


def slice_binary_chunks(
    campaign_id: str,
    device_id: str,
    binary: bytes,
    chunk_size: int = 1024,
) -> list[dict]:
    total = math.ceil(len(binary) / chunk_size)
    chunks = []
    for seq in range(total):
        piece = binary[seq * chunk_size : (seq + 1) * chunk_size]
        chunks.append(
            {
                "schema_version": "1.0",
                "campaign_id": campaign_id,
                "device_id": device_id,
                "seq": seq,
                "total": total,
                "data": base64.b64encode(piece).decode("ascii"),
                "chunk_sha256": sha256_bytes(piece),
            }
        )
    return chunks


def append_registry_row(
    campaign_id: str,
    device_id: str,
    fw_version: str,
    fw_version_code: int,
    binary: bytes,
    final_state: str,
    alasan: str,
    catatan: str,
) -> None:
    REGISTRY_CSV.parent.mkdir(parents=True, exist_ok=True)
    write_header = not REGISTRY_CSV.exists()
    with REGISTRY_CSV.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if write_header:
            w.writerow([
                "tanggal_utc", "campaign_id", "device_id", "fw_version", "fw_version_code",
                "fw_sha256", "fw_size_byte", "chunk_count", "state_akhir", "alasan", "catatan",
            ])
        w.writerow([
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            campaign_id,
            device_id,
            fw_version,
            fw_version_code,
            sha256_bytes(binary),
            len(binary),
            math.ceil(len(binary) / 1024),
            final_state,
            alasan,
            catatan,
        ])
