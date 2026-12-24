r"""Satu file mandiri untuk memuat (atau melatih) model AI D2 dan langsung melihat hasil klasifikasi 6 gas.

Mendukung 2 sumber sampel otomatis:
  1. Dataset penuh UCI D2 (13.910 sampel di data/raw/d2/) jika tersedia secara lokal.
  2. Fallback otomatis ke 100 vektor uji acuan di src/vektor_acuan.rs jika baru di-clone dari GitHub
     tanpa perlu mengunduh data/raw/ terlebih dahulu!

Cara pakai langsung (tanpa argumen):
  .\.venv\Scripts\python.exe py\demo_klasifikasi_d2.py

Opsi tambahan:
  .\.venv\Scripts\python.exe py\demo_klasifikasi_d2.py --jumlah 12
  .\.venv\Scripts\python.exe py\demo_klasifikasi_d2.py --detail 10619
  .\.venv\Scripts\python.exe py\demo_klasifikasi_d2.py --interaktif
  .\.venv\Scripts\python.exe py\demo_klasifikasi_d2.py --latih-ulang
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from praproses_d2 import LABEL_NAMA_D2, load_dataset_d2

ROOT = Path(__file__).resolve().parent.parent
MODEL_NPZ = ROOT / "hasil" / "model_P2.npz"
D2_DIR = ROOT / "data" / "raw" / "d2"
VEKTOR_RS = ROOT / "src" / "vektor_acuan.rs"

GAS_EN = {
    "etanol": "Ethanol (C2H5OH)",
    "etilena": "Ethylene (C2H4)",
    "amonia": "Ammonia (NH3)",
    "asetaldehida": "Acetaldehyde (CH3CHO)",
    "aseton": "Acetone (C3H6O)",
    "toluena": "Toluene (C7H8)",
}


def softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exps = np.exp(shifted)
    return exps / np.sum(exps, axis=-1, keepdims=True)


def load_fallback_from_vektor_rs(rs_path: Path) -> dict:
    """Memuat 100 vektor uji D2 langsung dari src/vektor_acuan.rs jika data/raw/d2 belum diunduh."""
    txt = rs_path.read_text(encoding="utf-8")
    m_src = re.search(r"SUMBER_VEKTOR:[^=]+=\s*\[([^\]]+)\]", txt)
    m_lbl = re.search(r"ACUAN_LABEL_IDX:[^=]+=\s*\[([^\]]+)\]", txt)
    m_vec = re.search(r"VEKTOR_UJI:[^=]+=\s*\[(.*)\];", txt, flags=re.S)
    if not (m_src and m_lbl and m_vec):
        raise RuntimeError(f"Gagal mem-parsing vektor uji dari {rs_path}")

    sources = [s.strip().strip('"') for s in m_src.group(1).split(",") if s.strip()]
    y = np.array([int(v.strip()) for v in m_lbl.group(1).split(",") if v.strip()], dtype=np.int32)
    rows_raw = re.findall(r"\[([^\[\]]+)\]", m_vec.group(1))
    xs = [np.array([float(v) for v in row.split(",") if v.strip()], dtype=np.float32) for row in rows_raw]

    batches = []
    row_nums = []
    for s in sources:
        mb = re.search(r"batch(\d+):baris(\d+)", s)
        batches.append(int(mb.group(1)) if mb else 10)
        row_nums.append(int(mb.group(2)) if mb else 0)

    return {
        "X": np.stack(xs, axis=0),
        "y": y,
        "conc": np.zeros(len(y), dtype=np.float32),
        "batches": np.array(batches, dtype=np.int32),
        "row_in_batch": np.array(row_nums, dtype=np.int32),
        "label_names": LABEL_NAMA_D2,
        "is_fallback": True,
    }


class TinyMLGasModel:
    """Model AI Multinomial Logistic Regression (1-Layer Softmax) dalam Float32 & Kuantisasi Int8 ESP32-S3."""

    def __init__(self, npz_path: Path) -> None:
        data = np.load(npz_path, allow_pickle=False)
        self.coef_f32 = data["coef"].astype(np.float32)            # (6, 128)
        self.bias_f32 = data["intercept"].astype(np.float32)       # (6,)
        self.mean = data["scaler_mean"].astype(np.float32)         # (128,)
        self.scale = data["scaler_scale"].astype(np.float32)       # (128,)
        self.labels = [str(x) for x in data["label_names"].tolist()]

        # Kuantisasi simetris int8 persis seperti di ESP32-S3 (src/model.rs)
        max_abs = float(np.max(np.abs(self.coef_f32)))
        self.w_scale = np.float32(max_abs / 127.0 if max_abs > 0.0 else 1.0)
        self.coef_int8 = np.clip(np.round(self.coef_f32 / self.w_scale), -127, 127).astype(np.int8)

    def predict_one(self, x_raw_128: np.ndarray) -> dict:
        t0 = time.perf_counter_ns()
        x_norm = (x_raw_128.astype(np.float32) - self.mean) / self.scale

        # 1. Inferensi Float32 (Python asli)
        logits_f32 = x_norm @ self.coef_f32.T + self.bias_f32
        probs_f32 = softmax(logits_f32)

        # 2. Inferensi Int8 (Identik dengan TinyML di ESP32-S3)
        logits_int8 = (x_norm @ self.coef_int8.astype(np.float32).T) * self.w_scale + self.bias_f32
        probs_int8 = softmax(logits_int8)
        dt_us = (time.perf_counter_ns() - t0) / 1000.0

        idx_i8 = int(np.argmax(probs_int8))
        idx_f32 = int(np.argmax(probs_f32))
        return {
            "idx_int8": idx_i8,
            "label_int8": self.labels[idx_i8],
            "conf_int8": float(probs_int8[idx_i8]) * 100.0,
            "probs_int8": probs_int8,
            "idx_f32": idx_f32,
            "label_f32": self.labels[idx_f32],
            "conf_f32": float(probs_f32[idx_f32]) * 100.0,
            "probs_f32": probs_f32,
            "latency_us": dt_us,
        }


def cetak_detail_sampel(model: TinyMLGasModel, ds: dict, global_idx: int) -> None:
    x = ds["X"][global_idx]
    y_true_idx = int(ds["y"][global_idx])
    y_true_lbl = model.labels[y_true_idx]
    batch_no = int(ds["batches"][global_idx])
    row_no = int(ds["row_in_batch"][global_idx])
    conc = float(ds["conc"][global_idx])
    conc_str = f", Konsentrasi {conc:.1f} ppmv" if conc > 0 else ""

    res = model.predict_one(x)
    status = "BENAR (MATCH)" if res["idx_int8"] == y_true_idx else "MELESET (DRIFT)"

    print("\n" + "=" * 78)
    print(f"DETAIL KLASIFIKASI SAMPEL #{global_idx}  (Sumber: Batch {batch_no}, Baris {row_no}{conc_str})")
    print("=" * 78)
    print(f"  Gas Acuan / Aktual        : {GAS_EN.get(y_true_lbl, y_true_lbl)}")
    print(f"  Prediksi TinyML (Int8)    : {GAS_EN.get(res['label_int8'], res['label_int8'])}  [{res['conf_int8']:.2f}%] -> {status}")
    print(f"  Prediksi Python (Float32) : {GAS_EN.get(res['label_f32'], res['label_f32'])}  [{res['conf_f32']:.2f}%]")
    print("-" * 78)
    print("  Rincian Probabilitas 6 Kanal Gas (TinyML Int8 vs Float32):")
    for k, lbl in enumerate(model.labels):
        p_i8 = float(res["probs_int8"][k]) * 100.0
        p_f32 = float(res["probs_f32"][k]) * 100.0
        bar_len = int(round(p_i8 / 4.0))
        bar = "#" * bar_len + "." * (25 - bar_len)
        penanda = " <-- TERDETEKSI" if k == res["idx_int8"] else ""
        print(f"    [{k}] {GAS_EN.get(lbl, lbl):<22} |{bar}| {p_i8:6.2f}% (f32: {p_f32:6.2f}%){penanda}")
    print("=" * 78)


def main() -> None:
    p = argparse.ArgumentParser(description="Demo klasifikasi langsung model AI TinyML 6 Gas (Dataset D2)")
    p.add_argument("--jumlah", type=int, default=12, help="Jumlah sampel uji yang ditampilkan di tabel")
    p.add_argument("--detail", type=int, default=None, help="Indeks sampel untuk dilihat rincian 6 gasnya")
    p.add_argument("--interaktif", action="store_true", help="Masuk ke mode pilih sampel interaktif")
    p.add_argument("--latih-ulang", action="store_true", help="Jalankan training ulang sebelum klasifikasi")
    args = p.parse_args()

    if args.latih_ulang or not MODEL_NPZ.exists():
        print("[INFO] Melatih model terlebih dahulu via py/latih_d2.py ...")
        subprocess.run([sys.executable, str(ROOT / "py" / "latih_d2.py")], check=True)

    model = TinyMLGasModel(MODEL_NPZ)
    if (D2_DIR / "batch1.dat").exists():
        ds = load_dataset_d2(D2_DIR)
        ds["is_fallback"] = False
        sumber_info = f"Dataset penuh UCI D2 ({len(ds['y']):,} sampel di data/raw/d2/)"
    else:
        ds = load_fallback_from_vektor_rs(VEKTOR_RS)
        sumber_info = f"100 vektor uji acuan tertanam ({VEKTOR_RS.relative_to(ROOT)})"

    print("=" * 88)
    print(f"MODEL AI TINYML D2 SIAP — Berkas Model : {MODEL_NPZ.relative_to(ROOT)}")
    print("Algoritma  : Multinomial Logistic Regression (L2) / 1-Layer Softmax Classifier")
    print(f"Ukuran Int8: {model.coef_int8.nbytes} byte bobot (6 x 128) | Skala Kuantisasi: {float(model.w_scale):.6f}")
    print(f"Sumber Uji : {sumber_info}")
    print("=" * 88)

    te_indices = np.where(np.isin(ds["batches"], [8, 9, 10]))[0]
    if len(te_indices) == 0:
        te_indices = np.arange(len(ds["y"]))

    chosen: list[int] = []
    per_gas = max(1, args.jumlah // 6)
    rng = np.random.default_rng(20262027)
    for cls_idx in range(6):
        kandidat = te_indices[ds["y"][te_indices] == cls_idx]
        if len(kandidat) > 0:
            picks = rng.choice(kandidat, size=min(per_gas, len(kandidat)), replace=False)
            chosen.extend(int(i) for i in picks)

    kolom_acuan = "Prediksi Acuan" if ds.get("is_fallback") else "Gas Aktual"
    print(f"\nUJI KLASIFIKASI LANGSUNG PADA {len(chosen)} SAMPEL UJI (Batch 8-10):")
    print(f"{'Idx':>6} | {'Sumber':<14} | {kolom_acuan:<21} | {'Prediksi TinyML Int8':<21} | {'Conf.':>7} | {'Status'}")
    print("-" * 88)

    benar = 0
    for idx in chosen:
        res = model.predict_one(ds["X"][idx])
        aktual = model.labels[int(ds["y"][idx])]
        pred = res["label_int8"]
        ok = aktual == pred
        if ok:
            benar += 1
        sumber = f"B{int(ds['batches'][idx])}:row{int(ds['row_in_batch'][idx]):04d}"
        print(
            f"{idx:6d} | {sumber:<14} | {GAS_EN[aktual]:<21} | {GAS_EN[pred]:<21} | "
            f"{res['conf_int8']:6.1f}% | {'OK' if ok else 'DIFF'}"
        )
    print("-" * 88)
    print(f"Ringkasan Cuplikan: {benar}/{len(chosen)} cocok ({benar / max(1, len(chosen)) * 100:.1f}%)")

    max_idx = len(ds["y"]) - 1
    contoh_idx = args.detail if (args.detail is not None and 0 <= args.detail <= max_idx) else chosen[min(4, len(chosen) - 1)]
    cetak_detail_sampel(model, ds, contoh_idx)

    if args.interaktif:
        print(f"\n[MODE INTERAKTIF] Ketik nomor indeks sampel (0..{max_idx}), 'acak', atau 'q' untuk keluar.")
        while True:
            cmd = input("Pilih sampel > ").strip().lower()
            if cmd in ("q", "quit", "exit", ""):
                break
            if cmd == "acak":
                idx = int(np.random.choice(te_indices))
                cetak_detail_sampel(model, ds, idx)
            elif cmd.isdigit() and 0 <= int(cmd) <= max_idx:
                cetak_detail_sampel(model, ds, int(cmd))
            else:
                print(f"Masukkan angka antara 0 sampai {max_idx}, 'acak', atau 'q'.")


if __name__ == "__main__":
    main()
