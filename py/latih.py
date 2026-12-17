"""Pelatihan & Evaluasi Model D1 (Tugas P1 — Klasifikasi 12 Kelas) dengan Nested GroupKFold CV.

Keluaran:
  - hasil/metrik_baseline.json
  - hasil/metrik_utama.json
  - hasil/skor_per_lipatan.csv
  - hasil/matriks_kerancuan.csv
  - hasil/model_P1.npz (+ SHA-256)
  - hasil/lingkungan.txt
"""

from __future__ import annotations

import csv
import hashlib
import json
import platform
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import yaml
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support

from praproses import FoldScaler, load_dataset_d1

ROOT = Path(__file__).resolve().parent.parent
CFG_PATH = ROOT / "py" / "konfigurasi.yaml"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_frozen_manifest(cfg: dict) -> dict:
    m_path = ROOT / cfg["dataset"]["berkas_manifes"]
    h_path = ROOT / cfg["dataset"]["berkas_manifes_sha256"]
    expected = h_path.read_text(encoding="utf-8-sig").strip().split()[0]
    actual = sha256_file(m_path)
    if actual != expected:
        raise SystemExit(f"GAGAL: hash manifes uji tidak cocok! expected={expected}, actual={actual}")
    return json.loads(m_path.read_text(encoding="utf-8"))


def compute_fold_metrics(y_true: np.ndarray, y_pred: np.ndarray, all_labels: list[str]) -> dict:
    present = sorted(set(y_true.tolist()))
    absent = [all_labels[i] for i in range(len(all_labels)) if i not in present]
    macro_f1 = float(f1_score(y_true, y_pred, labels=present, average="macro", zero_division=0))
    bal_acc = float(balanced_accuracy_score(y_true, y_pred))
    acc = float(accuracy_score(y_true, y_pred))
    return {
        "n_uji": int(len(y_true)),
        "n_kelas_hadir": len(present),
        "kelas_absen": absent,
        "macro_f1": macro_f1,
        "balanced_accuracy": bal_acc,
        "akurasi": acc,
    }


def nested_tune_inner(
    x_train: np.ndarray,
    y_train: np.ndarray,
    g_train: np.ndarray,
    grid_c: list[float],
    grid_cw: list[str | None],
    max_iter: int,
    seed: int,
) -> tuple[float, str | None, float]:
    inner_batches = sorted(set(g_train.tolist()))
    best_score = -1.0
    best_c = grid_c[0]
    best_cw = grid_cw[0]

    for c_val in grid_c:
        for cw_val in grid_cw:
            fold_scores = []
            for val_b in inner_batches:
                val_mask = g_train == val_b
                tr_mask = ~val_mask
                if len(set(y_train[tr_mask].tolist())) < 2:
                    continue
                scaler = FoldScaler().fit(x_train[tr_mask])
                x_tr_s = scaler.transform(x_train[tr_mask])
                x_val_s = scaler.transform(x_train[val_mask])

                clf = LogisticRegression(
                    C=float(c_val),
                    class_weight=cw_val,
                    max_iter=max_iter,
                    random_state=seed,
                )
                clf.fit(x_tr_s, y_train[tr_mask])
                preds = clf.predict(x_val_s)
                present = sorted(set(y_train[val_mask].tolist()))
                score = float(f1_score(y_train[val_mask], preds, labels=present, average="macro", zero_division=0))
                fold_scores.append(score)

            mean_score = float(np.mean(fold_scores)) if fold_scores else 0.0
            if mean_score > best_score:
                best_score = mean_score
                best_c = float(c_val)
                best_cw = cw_val

    return best_c, best_cw, best_score


def write_environment_txt(out_path: Path) -> None:
    pip_out = subprocess.check_output([sys.executable, "-m", "pip", "freeze"], text=True)
    header = (
        f"Python: {platform.python_version()}\n"
        f"Platform: {platform.platform()}\n"
        f"Dicatat pada (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}\n"
        f"--- pip freeze ---\n"
    )
    out_path.write_text(header + pip_out, encoding="utf-8", newline="\n")


def main() -> None:
    cfg = yaml.safe_load(CFG_PATH.read_text(encoding="utf-8"))
    manifest = verify_frozen_manifest(cfg)
    seed = int(cfg["validasi"]["seed"])
    max_iter = int(cfg["tuning"]["max_iter"])

    ds = load_dataset_d1(ROOT / cfg["dataset"]["berkas_fitur"])
    X, y, groups, label_names = ds["X"], ds["y"], ds["groups"], ds["label_names"]
    n_classes = len(label_names)
    n_features = X.shape[1]

    # Cek anggaran memori sebelum pelatihan (int8 bobot + bias f32 + scaler f32)
    est_weight_bytes = n_classes * n_features  # int8: 1 byte per bobot
    est_work_bytes = (n_features * 4) + (n_classes * 4)
    maks_bobot = int(cfg["anggaran_memori"]["maks_bobot_byte"])
    maks_kerja = int(cfg["anggaran_memori"]["maks_penyangga_kerja_byte"])
    if est_weight_bytes > maks_bobot or est_work_bytes > maks_kerja:
        raise SystemExit(
            f"GERBANG G3 GAGAL: estimasi bobot={est_weight_bytes}B (maks {maks_bobot}B), "
            f"penyangga={est_work_bytes}B (maks {maks_kerja}B)"
        )

    baseline_folds = []
    main_folds = []
    all_y_true_main: list[int] = []
    all_y_pred_main: list[int] = []
    all_y_true_base: list[int] = []
    all_y_pred_base: list[int] = []
    selected_hparams: list[tuple[float, str | None]] = []

    for fold_spec in manifest["lipatan_luar"]:
        lipatan = int(fold_spec["lipatan"])
        test_batch = fold_spec["batch_uji"][0]
        test_mask = groups == test_batch
        train_mask = ~test_mask

        # Pastikan nol kebocoran kelompok (T-VAL-01)
        assert set(groups[train_mask].tolist()).isdisjoint(set(groups[test_mask].tolist()))

        scaler = FoldScaler().fit(X[train_mask])
        x_tr = scaler.transform(X[train_mask])
        x_te = scaler.transform(X[test_mask])
        y_tr, y_te = y[train_mask], y[test_mask]

        # 1. Model garis dasar (Regresi Logistik C=1.0, tanpa tuning)
        base_clf = LogisticRegression(
            C=float(cfg["baseline"]["C"]),
            class_weight=cfg["baseline"]["class_weight"],
            max_iter=int(cfg["baseline"]["max_iter"]),
            random_state=seed,
        )
        base_clf.fit(x_tr, y_tr)
        base_pred = base_clf.predict(x_te)
        bm = compute_fold_metrics(y_te, base_pred, label_names)
        bm["lipatan"] = lipatan
        bm["batch_uji"] = test_batch
        baseline_folds.append(bm)
        all_y_true_base.extend(y_te.tolist())
        all_y_pred_base.extend(base_pred.tolist())

        # 2. Model utama (Nested GroupKFold CV di lingkar dalam)
        best_c, best_cw, inner_f1 = nested_tune_inner(
            X[train_mask],
            y_tr,
            groups[train_mask],
            cfg["tuning"]["grid_C"],
            cfg["tuning"]["grid_class_weight"],
            max_iter,
            seed,
        )
        selected_hparams.append((best_c, best_cw))
        main_clf = LogisticRegression(
            C=best_c,
            class_weight=best_cw,
            max_iter=max_iter,
            random_state=seed,
        )
        main_clf.fit(x_tr, y_tr)
        main_pred = main_clf.predict(x_te)
        mm = compute_fold_metrics(y_te, main_pred, label_names)
        mm["lipatan"] = lipatan
        mm["batch_uji"] = test_batch
        mm["best_C"] = best_c
        mm["best_class_weight"] = best_cw
        mm["inner_macro_f1"] = inner_f1
        main_folds.append(mm)
        all_y_true_main.extend(y_te.tolist())
        all_y_pred_main.extend(main_pred.tolist())

    def summarize(folds: list[dict], y_t: list[int], y_p: list[int]) -> dict:
        f1s = [f["macro_f1"] for f in folds]
        bas = [f["balanced_accuracy"] for f in folds]
        accs = [f["akurasi"] for f in folds]
        prec, rec, f1_c, supp = precision_recall_fscore_support(
            y_t, y_p, labels=list(range(n_classes)), zero_division=0
        )
        per_class = {
            label_names[i]: {
                "precision": float(prec[i]),
                "recall": float(rec[i]),
                "f1": float(f1_c[i]),
                "support": int(supp[i]),
            }
            for i in range(n_classes)
        }
        return {
            "seed": seed,
            "protokol": manifest["protokol"],
            "macro_f1_mean": float(np.mean(f1s)),
            "macro_f1_std": float(np.std(f1s, ddof=0)),
            "balanced_acc_mean": float(np.mean(bas)),
            "balanced_acc_std": float(np.std(bas, ddof=0)),
            "akurasi_mean": float(np.mean(accs)),
            "akurasi_std": float(np.std(accs, ddof=0)),
            "per_lipatan": folds,
            "per_kelas_agregat": per_class,
        }

    base_summary = summarize(baseline_folds, all_y_true_base, all_y_pred_base)
    main_summary = summarize(main_folds, all_y_true_main, all_y_pred_main)

    # Latih model final (untuk ekspor ke papan di M4) dengan hiperparameter paling sering terpilih
    final_c, final_cw = Counter(selected_hparams).most_common(1)[0][0]
    final_scaler = FoldScaler().fit(X)
    final_clf = LogisticRegression(C=final_c, class_weight=final_cw, max_iter=max_iter, random_state=seed)
    final_clf.fit(final_scaler.transform(X), y)

    hasil_dir = ROOT / "hasil"
    hasil_dir.mkdir(exist_ok=True)

    model_path = hasil_dir / "model_P1.npz"
    np.savez(
        model_path,
        coef=final_clf.coef_.astype(np.float32),
        intercept=final_clf.intercept_.astype(np.float32),
        scaler_mean=final_scaler.mean_.astype(np.float32),
        scaler_scale=final_scaler.scale_.astype(np.float32),
        label_names=np.array(label_names),
        feature_names=np.array(ds["feature_names"]),
    )
    model_sha = sha256_file(model_path)
    (hasil_dir / "model_P1.npz.sha256").write_text(f"{model_sha}  hasil/model_P1.npz\n", encoding="utf-8", newline="\n")

    main_summary["model_final"] = {
        "berkas": "hasil/model_P1.npz",
        "sha256": model_sha,
        "best_C_terpilih": final_c,
        "best_class_weight_terpilih": final_cw,
        "estimasi_bobot_int8_byte": est_weight_bytes,
        "estimasi_penyangga_kerja_byte": est_work_bytes,
    }

    (hasil_dir / "metrik_baseline.json").write_text(json.dumps(base_summary, indent=2), encoding="utf-8", newline="\n")
    (hasil_dir / "metrik_utama.json").write_text(json.dumps(main_summary, indent=2), encoding="utf-8", newline="\n")

    # Tulis hasil/skor_per_lipatan.csv (sumber data grafik gnuplot)
    with (hasil_dir / "skor_per_lipatan.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "lipatan", "batch_uji", "n_uji", "n_kelas_hadir",
            "macro_f1_utama", "balanced_acc_utama", "akurasi_utama",
            "macro_f1_baseline", "balanced_acc_baseline", "best_C", "best_class_weight",
        ])
        for bf, mf in zip(baseline_folds, main_folds):
            w.writerow([
                mf["lipatan"], mf["batch_uji"], mf["n_uji"], mf["n_kelas_hadir"],
                f"{mf['macro_f1']:.6f}", f"{mf['balanced_accuracy']:.6f}", f"{mf['akurasi']:.6f}",
                f"{bf['macro_f1']:.6f}", f"{bf['balanced_accuracy']:.6f}",
                mf["best_C"], mf["best_class_weight"] or "none",
            ])

    # Tulis hasil/matriks_kerancuan.csv (penuh 12x12)
    cm = confusion_matrix(all_y_true_main, all_y_pred_main, labels=list(range(n_classes)))
    with (hasil_dir / "matriks_kerancuan.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["aktual\\prediksi"] + label_names)
        for i, lab in enumerate(label_names):
            w.writerow([lab] + cm[i].tolist())

    write_environment_txt(hasil_dir / "lingkungan.txt")

    print(
        f"OK Baseline : Macro-F1={base_summary['macro_f1_mean']:.4f} +/- {base_summary['macro_f1_std']:.4f}, "
        f"BalAcc={base_summary['balanced_acc_mean']:.4f} +/- {base_summary['balanced_acc_std']:.4f}"
    )
    print(
        f"OK Utama    : Macro-F1={main_summary['macro_f1_mean']:.4f} +/- {main_summary['macro_f1_std']:.4f}, "
        f"BalAcc={main_summary['balanced_acc_mean']:.4f} +/- {main_summary['balanced_acc_std']:.4f}"
    )
    print(f"OK Model    : hasil/model_P1.npz (sha256={model_sha[:16]}..., int8={est_weight_bytes}B <= {maks_bobot}B)")


if __name__ == "__main__":
    main()
