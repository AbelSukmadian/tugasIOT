"""Pra-pemrosesan data D1 (Gas Sensor Array Under Flow Modulation).

Aturan anti-kebocoran (T-VAL-03):
  Parameter penskalaan (rata-rata & simpangan baku) dihitung HANYA dari lipatan latih,
  lalu diterapkan ke lipatan uji.

Uji unit anti-kebocoran:
  python py/praproses.py --test
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any

import numpy as np

META_COLS = {"exp", "batch", "ace_conc", "eth_conc", "gas", "lab", "col"}


class FoldScaler:
    """StandardScaler deterministik yang dipasang hanya pada lipatan latih."""

    def __init__(self) -> None:
        self.mean_: np.ndarray | None = None
        self.scale_: np.ndarray | None = None

    def fit(self, x_train: np.ndarray) -> "FoldScaler":
        x = np.asarray(x_train, dtype=np.float64)
        mean = np.mean(x, axis=0)
        std = np.std(x, axis=0, ddof=0)
        std = np.where(std == 0.0, 1.0, std)
        self.mean_ = mean.astype(np.float32)
        self.scale_ = std.astype(np.float32)
        return self

    def transform(self, x: np.ndarray) -> np.ndarray:
        if self.mean_ is None or self.scale_ is None:
            raise RuntimeError("FoldScaler belum di-fit pada data latih.")
        return ((np.asarray(x, dtype=np.float32) - self.mean_) / self.scale_).astype(np.float32)

    def fit_transform(self, x_train: np.ndarray) -> np.ndarray:
        return self.fit(x_train).transform(x_train)


def load_dataset_d1(csv_path: Path) -> dict[str, Any]:
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames is not None
        feature_names = [c for c in reader.fieldnames if c not in META_COLS]
        rows = list(reader)

    labels_sorted = sorted({r["lab"].strip() for r in rows})
    label_to_idx = {lab: i for i, lab in enumerate(labels_sorted)}

    x = np.zeros((len(rows), len(feature_names)), dtype=np.float32)
    y = np.zeros(len(rows), dtype=np.int32)
    groups: list[str] = []
    exp_ids: list[int] = []

    for i, r in enumerate(rows):
        for j, col in enumerate(feature_names):
            x[i, j] = float(r[col].strip())
        y[i] = label_to_idx[r["lab"].strip()]
        groups.append(r["batch"].strip())
        exp_ids.append(int(r["exp"].strip()))

    return {
        "X": x,
        "y": y,
        "groups": np.array(groups),
        "exp_ids": np.array(exp_ids, dtype=np.int32),
        "feature_names": feature_names,
        "label_names": labels_sorted,
    }


def run_leakage_unit_test() -> None:
    """Bukti T-VAL-03: mengubah sisi uji secara ekstrem tidak mengubah parameter scaler."""
    rng = np.random.default_rng(20262027)
    x_train = rng.normal(loc=2.0, scale=0.5, size=(40, 16)).astype(np.float32)
    x_test_a = rng.normal(loc=2.0, scale=0.5, size=(10, 16)).astype(np.float32)
    x_test_b = x_test_a + np.float32(1e6)

    s1 = FoldScaler().fit(x_train)
    _ = s1.transform(x_test_a)

    s2 = FoldScaler().fit(x_train)
    _ = s2.transform(x_test_b)

    assert np.array_equal(s1.mean_, s2.mean_), "Mean berubah oleh data uji!"
    assert np.array_equal(s1.scale_, s2.scale_), "Scale berubah oleh data uji!"
    print("PASS T-VAL-03: FoldScaler hanya bergantung pada lipatan latih (0 kebocoran penskalaan).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true", help="Jalankan uji unit anti-kebocoran T-VAL-03")
    args = parser.parse_args()
    if args.test:
        run_leakage_unit_test()
