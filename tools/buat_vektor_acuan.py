"""Pembangkit >= 100 vektor uji acuan (hasil/vektor_acuan.csv & src/vektor_acuan.rs).

Memenuhi T-INF-01 dan T-INF-02:
  - 58 vektor asli dari D1 features.csv (mencakup seluruh kelas termasuk kelas paling jarang
    seperti air, ace-0.1-eth-1, ace-1, ace-1-eth-0.1)
  - 42 vektor kasus batas deterministik (nilai ekstrem min/max dan perturbasi kecil atas
    sampel kelas paling jarang) sehingga total = 100 vektor acuan.

Menjalankan:
  .venv/Scripts/python.exe tools/buat_vektor_acuan.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "py"))
from praproses import load_dataset_d1

ROOT = Path(__file__).resolve().parent.parent
CFG_PATH = ROOT / "py" / "konfigurasi.yaml"
MODEL_NPZ = ROOT / "hasil" / "model_P1.npz"
OUT_CSV = ROOT / "hasil" / "vektor_acuan.csv"
OUT_RS = ROOT / "src" / "vektor_acuan.rs"


def softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exps = np.exp(shifted)
    return exps / np.sum(exps, axis=-1, keepdims=True)


def main() -> None:
    cfg = yaml.safe_load(CFG_PATH.read_text(encoding="utf-8"))
    seed = int(cfg["validasi"]["seed"])
    rng = np.random.default_rng(seed)

    ds = load_dataset_d1(ROOT / cfg["dataset"]["berkas_fitur"])
    X, y, groups, exp_ids, labels = (
        ds["X"],
        ds["y"],
        ds["groups"],
        ds["exp_ids"],
        ds["label_names"],
    )

    m = np.load(MODEL_NPZ, allow_pickle=False)
    coef = m["coef"].astype(np.float32)
    intercept = m["intercept"].astype(np.float32)
    mean = m["scaler_mean"].astype(np.float32)
    scale = m["scaler_scale"].astype(np.float32)

    vectors: list[np.ndarray] = []
    sources: list[str] = []
    true_labels: list[int] = []

    # 1. Seluruh 58 sampel asli D1
    for i in range(len(X)):
        vectors.append(X[i].astype(np.float32))
        sources.append(f"D1:{groups[i]}:exp{exp_ids[i]}")
        true_labels.append(int(y[i]))

    # 2. Dua vektor kasus batas ekstrem (semua fitur min & semua fitur max)
    vectors.append(np.min(X, axis=0).astype(np.float32))
    sources.append("batas:min_ekstrem")
    true_labels.append(-1)

    vectors.append(np.max(X, axis=0).astype(np.float32))
    sources.append("batas:max_ekstrem")
    true_labels.append(-1)

    # 3. 40 vektor kasus batas deterministik dari kelas paling jarang (support <= 4 + air)
    rare_classes = [i for i, lab in enumerate(labels) if int(np.sum(y == i)) <= 4 or lab == "air"]
    rare_indices = [i for i in range(len(X)) if int(y[i]) in rare_classes]
    for k in range(40):
        base_idx = rare_indices[k % len(rare_indices)]
        noise = rng.normal(loc=0.0, scale=0.01, size=X.shape[1]).astype(np.float32)
        v = (X[base_idx] + noise).astype(np.float32)
        vectors.append(v)
        sources.append(f"batas:jarang_{labels[int(y[base_idx])]}_{k:02d}")
        true_labels.append(int(y[base_idx]))

    assert len(vectors) == 100, f"Harus 100 vektor, dapat {len(vectors)}"

    x_all = np.stack(vectors, axis=0)
    x_norm = ((x_all - mean) / scale).astype(np.float32)
    probs_f32 = softmax(x_norm @ coef.T + intercept)
    pred_idx = np.argmax(probs_f32, axis=1)
    pred_conf = np.max(probs_f32, axis=1)

    # Simpan hasil/vektor_acuan.csv
    with OUT_CSV.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            ["idx", "sumber", "label_asli_idx", "python_f32_label_idx", "python_f32_label", "python_f32_skor_maks"]
            + [f"skor_{i}" for i in range(len(labels))]
        )
        for i in range(len(vectors)):
            w.writerow(
                [i, sources[i], true_labels[i], int(pred_idx[i]), labels[int(pred_idx[i])], f"{float(pred_conf[i]):.8f}"]
                + [f"{float(p):.8f}" for p in probs_f32[i]]
            )

    # Bangkitkan src/vektor_acuan.rs (100 vektor + keluaran acuan Python f32)
    vec_rows = []
    for i, v in enumerate(vectors):
        vals = ", ".join(f"{float(x):.6e}" for x in v)
        vec_rows.append(f"    [{vals}],")
    src_rows = ", ".join(f'"{s}"' for s in sources)
    acuan_idx_rows = ", ".join(str(int(i)) for i in pred_idx)
    acuan_skor_rows = []
    for i in range(len(vectors)):
        pvals = ", ".join(f"{float(p):.6e}" for p in probs_f32[i])
        acuan_skor_rows.append(f"    [{pvals}],")

    rs_code = f"""// DIBANGKITKAN OTOMATIS OLEH tools/buat_vektor_acuan.py -- JANGAN DIEDIT MANUAL.
// 100 vektor uji acuan (58 sampel D1 asli + 42 kasus batas ekstrem & kelas jarang).

use crate::model::{{JUMLAH_FITUR, JUMLAH_KELAS}};

pub const JUMLAH_VEKTOR_UJI: usize = {len(vectors)};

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
    print(f"OK: {OUT_CSV.relative_to(ROOT)} & {OUT_RS.relative_to(ROOT)} dibangkitkan (100 vektor acuan).")


if __name__ == "__main__":
    main()
