"""Pra-pemrosesan data D2 (Gas Sensor Array Drift Dataset — format libsvm, 128 fitur, 6 gas).

Aturan anti-kebocoran (T-VAL-03):
  Parameter penskalaan (rata-rata & simpangan baku) dihitung HANYA dari lipatan latih,
  lalu diterapkan ke lipatan uji.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import numpy as np

LABEL_NAMA_D2 = ["etanol", "etilena", "amonia", "asetaldehida", "aseton", "toluena"]
BATCH_REP_MONTH = {1: 2, 2: 10, 3: 13, 4: 15, 5: 16, 6: 20, 7: 21, 8: 23, 9: 30, 10: 36}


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


def load_dataset_d2(d2_dir: Path) -> dict[str, Any]:
    xs: list[np.ndarray] = []
    ys: list[int] = []
    concs: list[float] = []
    batches: list[int] = []
    row_in_batch: list[int] = []

    for b in range(1, 11):
        bf = d2_dir / f"batch{b}.dat"
        with bf.open("r", encoding="utf-8") as f:
            for r_idx, raw in enumerate(f):
                line = raw.strip()
                if not line:
                    continue
                parts = line.split()
                head = parts[0]
                if ";" in head:
                    c_s, conc_s = head.split(";", 1)
                    cls = int(c_s) - 1  # 0..5
                    conc = float(conc_s)
                else:
                    cls = int(head) - 1
                    conc = 0.0
                vec = np.zeros(128, dtype=np.float32)
                for tok in parts[1:]:
                    k_s, v_s = tok.split(":", 1)
                    vec[int(k_s) - 1] = float(v_s)
                xs.append(vec)
                ys.append(cls)
                concs.append(conc)
                batches.append(b)
                row_in_batch.append(r_idx)

    return {
        "X": np.stack(xs, axis=0),
        "y": np.array(ys, dtype=np.int32),
        "conc": np.array(concs, dtype=np.float32),
        "batches": np.array(batches, dtype=np.int32),
        "row_in_batch": np.array(row_in_batch, dtype=np.int32),
        "label_names": LABEL_NAMA_D2,
    }


def run_leakage_unit_test() -> None:
    rng = np.random.default_rng(20262027)
    x_tr = rng.normal(0.0, 1.0, size=(100, 128)).astype(np.float32)
    x_te1 = rng.normal(0.0, 1.0, size=(30, 128)).astype(np.float32)
    x_te2 = x_te1 + np.float32(1e6)

    s1 = FoldScaler().fit(x_tr)
    _ = s1.transform(x_te1)
    s2 = FoldScaler().fit(x_tr)
    _ = s2.transform(x_te2)

    assert np.array_equal(s1.mean_, s2.mean_) and np.array_equal(s1.scale_, s2.scale_)
    print("PASS T-VAL-03 (D2): FoldScaler hanya bergantung pada lipatan latih (0 kebocoran).")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--test", action="store_true")
    if p.parse_args().test:
        run_leakage_unit_test()
