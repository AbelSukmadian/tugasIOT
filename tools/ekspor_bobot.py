"""Ekspor bobot model Python (hasil/model_P1.npz) ke Rust const int8 (src/model.rs).

Menjalankan:
  .venv/Scripts/python.exe tools/ekspor_bobot.py

Keluaran:
  - src/model.rs (dibangkitkan otomatis, deterministik)
  - hasil/model_rs.sha256
  - hasil/dampak_kuantisasi.json (perbandingan f32 vs simulasi int8 pada 58 sampel D1)
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import yaml

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "py"))
from praproses import load_dataset_d1

ROOT = Path(__file__).resolve().parent.parent
CFG_PATH = ROOT / "py" / "konfigurasi.yaml"
MODEL_NPZ = ROOT / "hasil" / "model_P1.npz"
OUT_RS = ROOT / "src" / "model.rs"
OUT_RS_SHA = ROOT / "hasil" / "model_rs.sha256"
OUT_QUANT = ROOT / "hasil" / "dampak_kuantisasi.json"


def softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exps = np.exp(shifted)
    return exps / np.sum(exps, axis=-1, keepdims=True)


def quantize_symmetric_int8(weights: np.ndarray) -> tuple[np.ndarray, float]:
    max_abs = float(np.max(np.abs(weights)))
    scale = max_abs / 127.0 if max_abs > 0.0 else 1.0
    q = np.clip(np.round(weights / scale), -127, 127).astype(np.int8)
    return q, scale


def fmt_f32_array(arr: np.ndarray, per_line: int = 8) -> str:
    items = [f"{float(x):.8e}" for x in arr]
    lines = []
    for i in range(0, len(items), per_line):
        lines.append("    " + ", ".join(items[i : i + per_line]) + ",")
    return "\n".join(lines)


def fmt_i8_matrix(mat: np.ndarray, per_line: int = 16) -> str:
    rows = []
    for row in mat:
        items = [str(int(x)) for x in row]
        sublines = []
        for i in range(0, len(items), per_line):
            sublines.append("        " + ", ".join(items[i : i + per_line]) + ",")
        rows.append("    [\n" + "\n".join(sublines) + "\n    ],")
    return "\n".join(rows)


def main() -> None:
    cfg = yaml.safe_load(CFG_PATH.read_text(encoding="utf-8"))
    seed = int(cfg["validasi"]["seed"])
    maks_bobot = int(cfg["anggaran_memori"]["maks_bobot_byte"])
    maks_kerja = int(cfg["anggaran_memori"]["maks_penyangga_kerja_byte"])
    ambang_selisih = float(cfg["anggaran_memori"]["ambang_selisih_papan_vs_python"])

    model_sha = hashlib.sha256(MODEL_NPZ.read_bytes()).hexdigest()
    data = np.load(MODEL_NPZ, allow_pickle=False)
    coef = data["coef"].astype(np.float32)           # (12, 432)
    intercept = data["intercept"].astype(np.float32) # (12,)
    mean = data["scaler_mean"].astype(np.float32)    # (432,)
    scale = data["scaler_scale"].astype(np.float32)  # (432,)
    labels = [str(x) for x in data["label_names"].tolist()]

    n_classes, n_features = coef.shape
    bobot_q, bobot_skala = quantize_symmetric_int8(coef)

    # Hitung ukuran memori (Gerbang G3)
    weight_bytes = int(bobot_q.nbytes)
    scaler_and_bias_bytes = int(mean.nbytes + scale.nbytes + intercept.nbytes + 4)
    total_flash_const_bytes = weight_bytes + scaler_and_bias_bytes
    work_buf_bytes = (n_features * 4) + (n_classes * 4)

    if weight_bytes > maks_bobot or work_buf_bytes > maks_kerja:
        raise SystemExit(
            f"GERBANG G3 GAGAL: bobot={weight_bytes}B (maks {maks_bobot}B), "
            f"penyangga={work_buf_bytes}B (maks {maks_kerja}B)"
        )

    # Simulasi perbandingan f32 vs int8 pada seluruh 58 sampel D1
    ds = load_dataset_d1(ROOT / cfg["dataset"]["berkas_fitur"])
    X, y = ds["X"], ds["y"]
    x_norm = ((X - mean) / scale).astype(np.float32)

    logits_f32 = x_norm @ coef.T + intercept
    probs_f32 = softmax(logits_f32)
    preds_f32 = np.argmax(probs_f32, axis=1)

    coef_deq = bobot_q.astype(np.float32) * np.float32(bobot_skala)
    logits_q = x_norm @ coef_deq.T + intercept
    probs_q = softmax(logits_q)
    preds_q = np.argmax(probs_q, axis=1)

    max_prob_diff = float(np.max(np.abs(probs_f32 - probs_q)))
    mean_prob_diff = float(np.mean(np.abs(probs_f32 - probs_q)))
    label_mismatch = int(np.sum(preds_f32 != preds_q))

    if max_prob_diff > ambang_selisih:
        raise SystemExit(
            f"GERBANG G3 GAGAL: selisih maksimum kuantisasi {max_prob_diff:.6f} > ambang {ambang_selisih}"
        )

    # Bangkitkan src/model.rs secara deterministik
    labels_rs = ", ".join(f'"{lab}"' for lab in labels)
    rs_code = f"""// DIBANGKITKAN OTOMATIS OLEH tools/ekspor_bobot.py -- JANGAN DIEDIT MANUAL.
// sumber_model : hasil/model_P1.npz
// sha256_model : {model_sha}
// seed         : {seed}
// skema        : int8 simetris, satu skala per lapis

pub const MODEL_ID: &str = "P1-D1-v1";
pub const MODEL_SHA256: &str = "{model_sha}";
pub const JUMLAH_FITUR: usize = {n_features};
pub const JUMLAH_KELAS: usize = {n_classes};

pub const LABEL_NAMA: [&str; JUMLAH_KELAS] = [{labels_rs}];

// Parameter penskalaan fitur (StandardScaler)
pub const FITUR_RERATA: [f32; JUMLAH_FITUR] = [
{fmt_f32_array(mean)}
];

pub const FITUR_SKALA: [f32; JUMLAH_FITUR] = [
{fmt_f32_array(scale)}
];

// Bobot terkuantisasi int8 ({weight_bytes} byte) + skala dekuantisasi
pub const BOBOT_Q: [[i8; JUMLAH_FITUR]; JUMLAH_KELAS] = [
{fmt_i8_matrix(bobot_q)}
];

pub const BOBOT_SKALA: f32 = {bobot_skala:.8e};

pub const BIAS: [f32; JUMLAH_KELAS] = [
{fmt_f32_array(intercept)}
];
"""

    OUT_RS.write_text(rs_code, encoding="utf-8", newline="\n")
    rs_sha = hashlib.sha256(OUT_RS.read_bytes()).hexdigest()
    OUT_RS_SHA.write_text(f"{rs_sha}  src/model.rs\n", encoding="utf-8", newline="\n")

    quant_report = {
        "model_id": "P1-D1-v1",
        "sha256_model_npz": model_sha,
        "sha256_model_rs": rs_sha,
        "skema_kuantisasi": "int8_simetris_per_lapis",
        "jumlah_fitur": n_features,
        "jumlah_kelas": n_classes,
        "ukuran_bobot_int8_byte": weight_bytes,
        "ukuran_total_const_flash_byte": total_flash_const_bytes,
        "ukuran_penyangga_kerja_byte": work_buf_bytes,
        "anggaran_maks_bobot_byte": maks_bobot,
        "anggaran_maks_penyangga_byte": maks_kerja,
        "ambang_selisih_dinyatakan": ambang_selisih,
        "simulasi_int8_vs_f32": {
            "selisih_prob_maks": max_prob_diff,
            "selisih_prob_rata": mean_prob_diff,
            "jumlah_beda_label": label_mismatch,
            "akurasi_f32_train_ref": float(np.mean(preds_f32 == y)),
            "akurasi_int8_train_ref": float(np.mean(preds_q == y)),
        },
    }
    OUT_QUANT.write_text(json.dumps(quant_report, indent=2) + "\n", encoding="utf-8", newline="\n")

    print(f"OK: src/model.rs dibangkitkan (sha256={rs_sha[:16]}..., bobot_int8={weight_bytes}B <= {maks_bobot}B)")
    print(f"OK: Simulasi int8 vs f32 -> max_diff={max_prob_diff:.6f} (ambang {ambang_selisih}), beda_label={label_mismatch}/58")


if __name__ == "__main__":
    main()
