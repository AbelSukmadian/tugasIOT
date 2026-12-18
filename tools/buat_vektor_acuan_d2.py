"""Pembangkit 100 vektor uji acuan dari himpunan uji beku D2 (B8-B10).

Memenuhi T-INF-01 dan T-INF-02:
  - Diambil dari sisi uji beku B8, B9, B10 (tidak pernah dilihat saat pelatihan!)
  - Mencakup semua 6 kelas gas (termasuk kelas paling jarang toluena),
    serta kasus batas nilai ekstrem (norma terkecil & terbesar di sisi uji).
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "py"))
from praproses_d2 import load_dataset_d2

ROOT = Path(__file__).resolve().parent.parent
CFG_PATH = ROOT / "py" / "konfigurasi_d2.yaml"
MODEL_NPZ = ROOT / "hasil" / "model_P2.npz"
OUT_CSV = ROOT / "hasil" / "vektor_acuan_D2.csv"
OUT_RS = ROOT / "src" / "vektor_acuan.rs"


def softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exps = np.exp(shifted)
    return exps / np.sum(exps, axis=-1, keepdims=True)


def main() -> None:
    cfg = yaml.safe_load(CFG_PATH.read_text(encoding="utf-8"))
    seed = int(cfg["validasi"]["seed"])
    rng = np.random.default_rng(seed)

    ds = load_dataset_d2(ROOT / cfg["dataset"]["direktori_batch"])
    te_mask = np.isin(ds["batches"], cfg["validasi"]["batch_uji_beku"])
    X_te = ds["X"][te_mask]
    y_te = ds["y"][te_mask]
    b_te = ds["batches"][te_mask]
    r_te = ds["row_in_batch"][te_mask]
    labels = ds["label_names"]

    m = np.load(MODEL_NPZ, allow_pickle=False)
    coef = m["coef"].astype(np.float32)
    intercept = m["intercept"].astype(np.float32)
    mean = m["scaler_mean"].astype(np.float32)
    scale = m["scaler_scale"].astype(np.float32)

    chosen: list[int] = []
    # 1. Kasus batas ekstrem (norma L2 terkecil & terbesar di sisi uji B8-B10)
    norms = np.linalg.norm(X_te, axis=1)
    for idx in [int(np.argmin(norms)), int(np.argmax(norms))]:
        if idx not in chosen:
            chosen.append(idx)

    # 2. Sampel seimbang dari setiap 6 kelas (termasuk kelas paling jarang toluena = idx 5)
    for cls in range(len(labels)):
        cls_indices = np.where(y_te == cls)[0]
        take = min(15, len(cls_indices))
        picked = rng.choice(cls_indices, size=take, replace=False)
        for idx in picked.tolist():
            if idx not in chosen:
                chosen.append(idx)

    # 3. Lengkapi tepat sampai 100 vektor dari sisi uji B8-B10
    remaining = [i for i in range(len(X_te)) if i not in set(chosen)]
    need = 100 - len(chosen)
    if need > 0:
        chosen.extend(rng.choice(remaining, size=need, replace=False).tolist())
    chosen = chosen[:100]

    x_sel = X_te[chosen]
    y_sel = y_te[chosen]
    sources = [f"D2:batch{int(b_te[i]):02d}:baris{int(r_te[i]):05d}" for i in chosen]

    x_norm = ((x_sel - mean) / scale).astype(np.float32)
    probs_f32 = softmax(x_norm @ coef.T + intercept)
    pred_idx = np.argmax(probs_f32, axis=1)
    pred_conf = np.max(probs_f32, axis=1)

    with OUT_CSV.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            ["idx", "sumber", "label_asli_idx", "python_f32_label_idx", "python_f32_label", "python_f32_skor_maks"]
            + [f"skor_{i}" for i in range(len(labels))]
        )
        for i in range(100):
            w.writerow(
                [i, sources[i], int(y_sel[i]), int(pred_idx[i]), labels[int(pred_idx[i])], f"{float(pred_conf[i]):.8f}"]
                + [f"{float(p):.8f}" for p in probs_f32[i]]
            )

    vec_rows = ["    [" + ", ".join(f"{float(x):.6e}" for x in x_sel[i]) + "]," for i in range(100)]
    src_rows = ", ".join(f'"{s}"' for s in sources)
    acuan_idx_rows = ", ".join(str(int(i)) for i in pred_idx)
    acuan_skor_rows = ["    [" + ", ".join(f"{float(p):.6e}" for p in probs_f32[i]) + "]," for i in range(100)]

    rs_code = f"""// DIBANGKITKAN OTOMATIS OLEH tools/buat_vektor_acuan_d2.py -- JANGAN DIEDIT MANUAL.
// 100 vektor uji acuan dari sisi uji beku D2 (batch 8, 9, 10) termasuk kasus ekstrem & kelas jarang.

use crate::model::{{JUMLAH_FITUR, JUMLAH_KELAS}};

pub const JUMLAH_VEKTOR_UJI: usize = 100;

pub const SUMBER_VEKTOR: [&str; JUMLAH_VEKTOR_UJI] = [{src_rows}];

pub const ACUAN_LABEL_IDX: [usize; JUMLAH_VEKTOR_UJI] = [{acuan_idx_rows}];

pub const ACUAN_SKOR: [[f32; JUMLAH_KELAS]; JUMLAH_VEKTOR_UJI] = [
{chr(10).join(acuan_skor_rows)}
];

pub const VEKTOR_UJI: [[f32; JUMLAH_FITUR]; JUMLAH_VEKTOR_UJI] = [
{chr(10).join(vec_rows)}
];
"""
    OUT_RS.write_text(rs_code, encoding="utf-8", newline="\n")
    print(f"OK: {OUT_CSV.relative_to(ROOT)} & {OUT_RS.relative_to(ROOT)} dibangkitkan (100 vektor uji D2 B8-B10).")


if __name__ == "__main__":
    main()
