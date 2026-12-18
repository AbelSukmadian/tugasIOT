"""Ekspor bobot model Python D2 (hasil/model_P2.npz) ke Rust const int8 (src/model.rs).

Menjalankan:
  .venv/Scripts/python.exe tools/ekspor_bobot_d2.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "py"))
from praproses_d2 import load_dataset_d2

ROOT = Path(__file__).resolve().parent.parent
CFG_PATH = ROOT / "py" / "konfigurasi_d2.yaml"
MODEL_NPZ = ROOT / "hasil" / "model_P2.npz"
OUT_RS = ROOT / "src" / "model.rs"
OUT_RS_SHA = ROOT / "hasil" / "model_rs.sha256"
OUT_QUANT = ROOT / "hasil" / "dampak_kuantisasi_D2.json"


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
    return "\n".join("    " + ", ".join(items[i : i + per_line]) + "," for i in range(0, len(items), per_line))


def fmt_i8_matrix(mat: np.ndarray, per_line: int = 16) -> str:
    rows = []
    for row in mat:
        items = [str(int(x)) for x in row]
        sub = ["        " + ", ".join(items[i : i + per_line]) + "," for i in range(0, len(items), per_line)]
        rows.append("    [\n" + "\n".join(sub) + "\n    ],")
    return "\n".join(rows)


def main() -> None:
    cfg = yaml.safe_load(CFG_PATH.read_text(encoding="utf-8"))
    seed = int(cfg["validasi"]["seed"])
    maks_bobot = int(cfg["anggaran_memori"]["maks_bobot_byte"])
    maks_kerja = int(cfg["anggaran_memori"]["maks_penyangga_kerja_byte"])
    ambang = float(cfg["anggaran_memori"]["ambang_selisih_papan_vs_python"])

    model_sha = hashlib.sha256(MODEL_NPZ.read_bytes()).hexdigest()
    data = np.load(MODEL_NPZ, allow_pickle=False)
    coef = data["coef"].astype(np.float32)           # (6, 128)
    intercept = data["intercept"].astype(np.float32) # (6,)
    mean = data["scaler_mean"].astype(np.float32)    # (128,)
    scale = data["scaler_scale"].astype(np.float32)  # (128,)
    labels = [str(x) for x in data["label_names"].tolist()]

    n_classes, n_features = coef.shape
    bobot_q, bobot_skala = quantize_symmetric_int8(coef)

    weight_bytes = int(bobot_q.nbytes)  # 768 bytes!
    total_flash_const = weight_bytes + int(mean.nbytes + scale.nbytes + intercept.nbytes + 4)
    work_buf_bytes = (n_features * 4) + (n_classes * 4)

    if weight_bytes > maks_bobot or work_buf_bytes > maks_kerja:
        raise SystemExit("GERBANG G3 GAGAL: melampaui anggaran memori")

    # Simulasi dampak kuantisasi pada himpunan uji beku B8-B10
    ds = load_dataset_d2(ROOT / cfg["dataset"]["direktori_batch"])
    te_mask = np.isin(ds["batches"], cfg["validasi"]["batch_uji_beku"])
    X_te, y_te = ds["X"][te_mask], ds["y"][te_mask]
    x_norm = ((X_te - mean) / scale).astype(np.float32)

    probs_f32 = softmax(x_norm @ coef.T + intercept)
    preds_f32 = np.argmax(probs_f32, axis=1)

    coef_deq = bobot_q.astype(np.float32) * np.float32(bobot_skala)
    probs_q = softmax(x_norm @ coef_deq.T + intercept)
    preds_q = np.argmax(probs_q, axis=1)

    max_diff = float(np.max(np.abs(probs_f32 - probs_q)))
    mean_diff = float(np.mean(np.abs(probs_f32 - probs_q)))
    label_mismatch = int(np.sum(preds_f32 != preds_q))

    if max_diff > ambang:
        raise SystemExit(f"GERBANG G3 GAGAL: max_diff={max_diff:.6f} > ambang={ambang}")

    labels_rs = ", ".join(f'"{lab}"' for lab in labels)
    rs_code = f"""// DIBANGKITKAN OTOMATIS OLEH tools/ekspor_bobot_d2.py -- JANGAN DIEDIT MANUAL.
// sumber_model : hasil/model_P2.npz
// sha256_model : {model_sha}
// seed         : {seed}
// skema        : int8 simetris, satu skala per lapis (D2 — 6 Gas, 128 Fitur)

pub const MODEL_ID: &str = "P2-D2-v1";
pub const MODEL_SHA256: &str = "{model_sha}";
pub const JUMLAH_FITUR: usize = {n_features};
pub const JUMLAH_KELAS: usize = {n_classes};

pub const LABEL_NAMA: [&str; JUMLAH_KELAS] = [{labels_rs}];

// Parameter penskalaan fitur (dihitung HANYA dari batch latih B1-B7)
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

    report = {
        "model_id": "P2-D2-v1",
        "sha256_model_npz": model_sha,
        "sha256_model_rs": rs_sha,
        "skema_kuantisasi": "int8_simetris_per_lapis",
        "jumlah_fitur": n_features,
        "jumlah_kelas": n_classes,
        "ukuran_bobot_int8_byte": weight_bytes,
        "ukuran_total_const_flash_byte": total_flash_const,
        "ukuran_penyangga_kerja_byte": work_buf_bytes,
        "anggaran_maks_bobot_byte": maks_bobot,
        "anggaran_maks_penyangga_byte": maks_kerja,
        "ambang_selisih_dinyatakan": ambang,
        "simulasi_int8_vs_f32_uji_beku_B8_B10": {
            "n_sampel": int(len(y_te)),
            "selisih_prob_maks": max_diff,
            "selisih_prob_rata": mean_diff,
            "jumlah_beda_label": label_mismatch,
            "akurasi_f32": float(np.mean(preds_f32 == y_te)),
            "akurasi_int8": float(np.mean(preds_q == y_te)),
        },
    }
    OUT_QUANT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"OK D2 src/model.rs (sha256={rs_sha[:16]}..., bobot_int8={weight_bytes}B <= {maks_bobot}B)")
    print(f"OK D2 Simulasi int8 vs f32 (B8-B10, n={len(y_te)}): max_diff={max_diff:.6f}, beda_label={label_mismatch}/{len(y_te)}")


if __name__ == "__main__":
    main()
