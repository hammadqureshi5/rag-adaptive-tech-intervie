"""Raw similarity -> 0-1 expert scale. Fit on TRAINING data only."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal, Sequence

import numpy as np


@dataclass
class Calibrator:
    kind: Literal["identity", "linear", "isotonic"] = "identity"
    x: list[float] = field(default_factory=list)  # isotonic knots
    y: list[float] = field(default_factory=list)
    slope: float = 1.0
    intercept: float = 0.0
    n_train: int = 0

    def apply(self, raw: float) -> float:
        if self.kind == "isotonic":
            value = float(np.interp(raw, self.x, self.y))
        else:
            value = self.slope * raw + self.intercept
        return min(1.0, max(0.0, value))

    @classmethod
    def fit(cls, raw: Sequence[float], expert: Sequence[float],
            kind: Literal["linear", "isotonic"] = "isotonic") -> "Calibrator":
        if len(raw) != len(expert) or len(raw) < 2:
            raise ValueError("need at least two paired observations")
        if min(expert) < 0 or max(expert) > 1:
            raise ValueError("expert scores must be on the 0-1 scale")
        if kind == "linear":
            slope, intercept = np.polyfit(raw, expert, 1)
            return cls("linear", slope=float(slope), intercept=float(intercept), n_train=len(raw))
        from sklearn.isotonic import IsotonicRegression

        model = IsotonicRegression(y_min=0, y_max=1, out_of_bounds="clip").fit(raw, expert)
        return cls("isotonic", x=[float(v) for v in model.X_thresholds_],
                   y=[float(v) for v in model.y_thresholds_], n_train=len(raw))

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(asdict(self), indent=2), "utf-8")

    @classmethod
    def load(cls, path: Path) -> "Calibrator":
        return cls(**json.loads(path.read_text("utf-8"))) if path.exists() else cls()
