"""Pelatihan & Evaluasi Model D2 (Tugas P2 — Klasifikasi 6 Gas, Tahan Pergeseran)
dengan protokol arah maju menurut bulan (Leave-One-Batch-Out maju & expanding-window).

Keluaran:
  - hasil/metrik_baseline_D2.json
  - hasil/metrik_utama_D2.json
  - hasil/skor_per_lipatan_D2.csv (kinerja vs jarak batch & jarak bulan, sumber gnuplot)
  - hasil/matriks_kerancuan_D2.csv (6x6 pada himpunan uji beku B8-B10)
  - hasil/model_P2.npz (+ SHA-256)
"""

from __future__ import annotations

import csv
import hashlib
import json
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
import yaml
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support

from praproses_d2 import BATCH_REP_MONTH, FoldScaler, load_dataset_d2

warnings.filterwarnings("ignore", category=FutureWarning)

ROOT = Path(__file__).resolve().parent.parent
CFG_PATH = ROOT / "py" / "konfigurasi_d2.yaml"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_manifest(cfg: dict) -> dict:
    m_path = ROOT / cfg["dataset"]["berkas_manifes"]
    h_path = ROOT / cfg["dataset"]["berkas_manifes_sha256"]
    expected = h_path.read_text(encoding="utf-8-sig").strip().split()[0]
    actual = sha256_file(m_path)
    if actual != expected:
        raise SystemExit(f"GAGAL: hash manifes D2 tidak cocok! expected={expected}, actual={actual}")
    return json.loads(m_path.read_text(encoding="utf-8"))


def eval_scores(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    present = sorted(set(y_true.tolist()))
    return {
        "n_uji": int(len(y_true)),
        "n_kelas_hadir": len(present),
        "macro_f1": float(f1_score(y_true, y_pred, labels=present, average="macro", zero_division=0)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "akurasi": float(accuracy_score(y_true, y_pred)),
    }


def tune_inner_forward(
    X: np.ndarray,
    y: np.ndarray,
    batches: np.ndarray,
    train_batches: list[int],
    grid_c: list[float],
    grid_cw: list[str | None],
    max_iter: int,
    seed: int,
) -> tuple[float, str | None, float]:
    """Nested forward validation di dalam train_batches: selalu latih di batch lebih lama, validasi di batch lebih baru."""
    if len(train_batches) < 2:
        return float(grid_c[0]), grid_cw[0], 0.0

    val_b = train_batches[-1]
    tr_bs = train_batches[:-1]
    tr_mask = np.isin(batches, tr_bs)
    val_mask = batches == val_b

    scaler = FoldScaler().fit(X[tr_mask])
    x_tr = scaler.transform(X[tr_mask])
    x_val = scaler.transform(X[val_mask])
    y_tr, y_val = y[tr_mask], y[val_mask]

    best_score = -1.0
    best_c = float(grid_c[0])
    best_cw = grid_cw[0]
    present = sorted(set(y_val.tolist()))

    for c_val in grid_c:
        for cw_val in grid_cw:
            clf = LogisticRegression(C=float(c_val), class_weight=cw_val, max_iter=max_iter, random_state=seed)
            clf.fit(x_tr, y_tr)
            preds = clf.predict(x_val)
            score = float(f1_score(y_val, preds, labels=present, average="macro", zero_division=0))
            if score > best_score:
                best_score = score
                best_c = float(c_val)
                best_cw = cw_val
    return best_c, best_cw, best_score


def main() -> None:
    cfg = yaml.safe_load(CFG_PATH.read_text(encoding="utf-8"))
    manifest = verify_manifest(cfg)
    seed = int(cfg["validasi"]["seed"])
    max_iter = int(cfg["tuning"]["max_iter"])

    ds = load_dataset_d2(ROOT / cfg["dataset"]["direktori_batch"])
    X, y, batches, label_names = ds["X"], ds["y"], ds["batches"], ds["label_names"]

    n_classes = len(label_names)
    n_features = X.shape[1]
    est_weight_bytes = n_classes * n_features  # int8: 6 * 128 = 768 byte
    est_work_bytes = (n_features * 4) + (n_classes * 4)
    maks_bobot = int(cfg["anggaran_memori"]["maks_bobot_byte"])
    maks_kerja = int(cfg["anggaran_memori"]["maks_penyangga_kerja_byte"])
    if est_weight_bytes > maks_bobot or est_work_bytes > maks_kerja:
        raise SystemExit("GERBANG G3 GAGAL: melampaui anggaran memori")

    # 1. Evaluasi arah maju expanding-window (B1..Bk -> B(k+1)) untuk k = 1..9
    expanding_base = []
    expanding_main = []
    selected_hparams = []

    for k in range(1, 10):
        tr_bs = list(range(1, k + 1))
        te_b = k + 1
        tr_mask = np.isin(batches, tr_bs)
        te_mask = batches == te_b
        assert set(batches[tr_mask].tolist()).isdisjoint({te_b})

        scaler = FoldScaler().fit(X[tr_mask])
        x_tr, x_te = scaler.transform(X[tr_mask]), scaler.transform(X[te_mask])
        y_tr, y_te = y[tr_mask], y[te_mask]

        # Baseline (C=1.0, class_weight=None)
        b_clf = LogisticRegression(C=float(cfg["baseline"]["C"]), class_weight=None, max_iter=max_iter, random_state=seed)
        b_clf.fit(x_tr, y_tr)
        bm = eval_scores(y_te, b_clf.predict(x_te))
        bm.update({
            "lipatan": k,
            "batch_latih": f"B1-B{k}",
            "batch_uji": f"B{te_b}",
            "jarak_batch_dari_B1": te_b - 1,
            "jarak_bulan_dari_B1": BATCH_REP_MONTH[te_b] - BATCH_REP_MONTH[1],
            "jarak_bulan_dari_latih_akhir": BATCH_REP_MONTH[te_b] - BATCH_REP_MONTH[k],
        })
        expanding_base.append(bm)

        # Utama (Nested forward tuning pada B1..Bk)
        if k >= 2:
            best_c, best_cw, inner_f1 = tune_inner_forward(
                X, y, batches, tr_bs, cfg["tuning"]["grid_C"], cfg["tuning"]["grid_class_weight"], max_iter, seed
            )
        else:
            best_c, best_cw, inner_f1 = 1.0, "balanced", 0.0
        selected_hparams.append((best_c, best_cw))
        m_clf = LogisticRegression(C=best_c, class_weight=best_cw, max_iter=max_iter, random_state=seed)
        m_clf.fit(x_tr, y_tr)
        mm = eval_scores(y_te, m_clf.predict(x_te))
        mm.update({
            "lipatan": k,
            "batch_latih": f"B1-B{k}",
            "batch_uji": f"B{te_b}",
            "jarak_batch_dari_B1": te_b - 1,
            "jarak_bulan_dari_B1": BATCH_REP_MONTH[te_b] - BATCH_REP_MONTH[1],
            "jarak_bulan_dari_latih_akhir": BATCH_REP_MONTH[te_b] - BATCH_REP_MONTH[k],
            "best_C": best_c,
            "best_class_weight": best_cw,
            "inner_macro_f1": inner_f1,
        })
        expanding_main.append(mm)

    # 2. Kurva pergeseran dari B1 saja (latih B1 -> uji B2..B10) untuk menjawab efek drift murni
    b1_mask = batches == 1
    b1_scaler = FoldScaler().fit(X[b1_mask])
    b1_clf = LogisticRegression(C=1.0, class_weight="balanced", max_iter=max_iter, random_state=seed)
    b1_clf.fit(b1_scaler.transform(X[b1_mask]), y[b1_mask])
    drift_from_b1 = []
    for te_b in range(2, 11):
        te_mask = batches == te_b
        dm = eval_scores(y[te_mask], b1_clf.predict(b1_scaler.transform(X[te_mask])))
        dm.update({
            "batch_uji": f"B{te_b}",
            "jarak_batch": te_b - 1,
            "jarak_bulan": BATCH_REP_MONTH[te_b] - BATCH_REP_MONTH[1],
        })
        drift_from_b1.append(dm)

    # 3. Evaluasi Himpunan Uji Beku (Manifes: batch_latih=[1..7], batch_uji=[8,9,10]) & model deployable
    tr_bs_beku = manifest["batch_latih"]
    te_bs_beku = manifest["batch_uji"]
    tr_mask_f = np.isin(batches, tr_bs_beku)
    te_mask_f = np.isin(batches, te_bs_beku)

    final_c, final_cw, _ = tune_inner_forward(
        X, y, batches, tr_bs_beku, cfg["tuning"]["grid_C"], cfg["tuning"]["grid_class_weight"], max_iter, seed
    )
    final_scaler = FoldScaler().fit(X[tr_mask_f])
    final_clf = LogisticRegression(C=final_c, class_weight=final_cw, max_iter=max_iter, random_state=seed)
    final_clf.fit(final_scaler.transform(X[tr_mask_f]), y[tr_mask_f])

    y_te_beku = y[te_mask_f]
    y_pred_beku = final_clf.predict(final_scaler.transform(X[te_mask_f]))
    holdout_metrics = eval_scores(y_te_beku, y_pred_beku)
    prec, rec, f1_c, supp = precision_recall_fscore_support(y_te_beku, y_pred_beku, labels=list(range(n_classes)), zero_division=0)
    per_class = {
        label_names[i]: {
            "precision": float(prec[i]), "recall": float(rec[i]), "f1": float(f1_c[i]), "support": int(supp[i])
        }
        for i in range(n_classes)
    }

    hasil_dir = ROOT / "hasil"
    model_path = hasil_dir / "model_P2.npz"
    np.savez(
        model_path,
        coef=final_clf.coef_.astype(np.float32),
        intercept=final_clf.intercept_.astype(np.float32),
        scaler_mean=final_scaler.mean_.astype(np.float32),
        scaler_scale=final_scaler.scale_.astype(np.float32),
        label_names=np.array(label_names),
    )
    model_sha = sha256_file(model_path)
    (hasil_dir / "model_P2.npz.sha256").write_text(f"{model_sha}  hasil/model_P2.npz\n", encoding="utf-8", newline="\n")

    base_summary = {
        "seed": seed,
        "dataset": "D2",
        "protokol": manifest["protokol"],
        "macro_f1_mean": float(np.mean([r["macro_f1"] for r in expanding_base])),
        "macro_f1_std": float(np.std([r["macro_f1"] for r in expanding_base], ddof=0)),
        "balanced_acc_mean": float(np.mean([r["balanced_accuracy"] for r in expanding_base])),
        "balanced_acc_std": float(np.std([r["balanced_accuracy"] for r in expanding_base], ddof=0)),
        "per_lipatan": expanding_base,
    }
    main_summary = {
        "seed": seed,
        "dataset": "D2",
        "protokol": manifest["protokol"],
        "macro_f1_mean": float(np.mean([r["macro_f1"] for r in expanding_main])),
        "macro_f1_std": float(np.std([r["macro_f1"] for r in expanding_main], ddof=0)),
        "balanced_acc_mean": float(np.mean([r["balanced_accuracy"] for r in expanding_main])),
        "balanced_acc_std": float(np.std([r["balanced_accuracy"] for r in expanding_main], ddof=0)),
        "per_lipatan": expanding_main,
        "drift_dari_B1": drift_from_b1,
        "uji_beku_B8_B10": {**holdout_metrics, "per_kelas": per_class},
        "model_final": {
            "berkas": "hasil/model_P2.npz",
            "sha256": model_sha,
            "dilatih_pada_batch": tr_bs_beku,
            "diuji_pada_batch": te_bs_beku,
            "best_C_terpilih": final_c,
            "best_class_weight_terpilih": final_cw,
            "estimasi_bobot_int8_byte": est_weight_bytes,
            "estimasi_penyangga_kerja_byte": est_work_bytes,
        },
    }

    (hasil_dir / "metrik_baseline_D2.json").write_text(json.dumps(base_summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    (hasil_dir / "metrik_utama_D2.json").write_text(json.dumps(main_summary, indent=2) + "\n", encoding="utf-8", newline="\n")

    with (hasil_dir / "skor_per_lipatan_D2.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "lipatan", "batch_latih", "batch_uji", "jarak_batch_dari_B1", "jarak_bulan_dari_B1",
            "jarak_bulan_step", "n_uji", "macro_f1_utama", "balanced_acc_utama",
            "macro_f1_baseline", "balanced_acc_baseline", "macro_f1_drift_B1", "best_C", "best_class_weight",
        ])
        for bf, mf, df in zip(expanding_base, expanding_main, drift_from_b1):
            w.writerow([
                mf["lipatan"], mf["batch_latih"], mf["batch_uji"], mf["jarak_batch_dari_B1"],
                mf["jarak_bulan_dari_B1"], mf["jarak_bulan_dari_latih_akhir"], mf["n_uji"],
                f"{mf['macro_f1']:.6f}", f"{mf['balanced_accuracy']:.6f}",
                f"{bf['macro_f1']:.6f}", f"{bf['balanced_accuracy']:.6f}",
                f"{df['macro_f1']:.6f}", mf["best_C"], mf["best_class_weight"] or "none",
            ])

    cm = confusion_matrix(y_te_beku, y_pred_beku, labels=list(range(n_classes)))
    with (hasil_dir / "matriks_kerancuan_D2.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["aktual\\prediksi"] + label_names)
        for i, lab in enumerate(label_names):
            w.writerow([lab] + cm[i].tolist())

    print(f"OK D2 Baseline (B1..Bk->B(k+1)): Macro-F1={base_summary['macro_f1_mean']:.4f} +/- {base_summary['macro_f1_std']:.4f}")
    print(f"OK D2 Utama    (B1..Bk->B(k+1)): Macro-F1={main_summary['macro_f1_mean']:.4f} +/- {main_summary['macro_f1_std']:.4f}")
    print(f"OK D2 Holdout Beku (B1-B7 -> B8-B10): Macro-F1={holdout_metrics['macro_f1']:.4f}, BalAcc={holdout_metrics['balanced_accuracy']:.4f}, best_C={final_c}, cw={final_cw}")
    print(f"OK Model P2: hasil/model_P2.npz (sha256={model_sha[:16]}..., int8={est_weight_bytes}B <= {maks_bobot}B)")


if __name__ == "__main__":
    main()
