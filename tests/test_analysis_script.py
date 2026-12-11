"""The statistics helpers in scripts/analysis_s18.py, which every ANALYSIS.md number goes through."""

import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression

_path = Path(__file__).parents[1] / "scripts" / "analysis_s18.py"
_spec = importlib.util.spec_from_file_location("analysis_s18", _path)
assert _spec
assert _spec.loader
a = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(a)


def test_wilson_known_values() -> None:
    # 0 of 10: the textbook upper bound is 0.2775; 5 of 10 is symmetric around 0.5.
    lo, hi = a.wilson(0, 10)
    assert lo == pytest.approx(0, abs=1e-12)
    assert hi == pytest.approx(0.2775, abs=1e-4)
    lo, hi = a.wilson(5, 10)
    assert lo + hi == pytest.approx(1)
    assert all(math.isnan(x) for x in a.wilson(0, 0))


def test_logit_fit_matches_sklearn_and_recovers_the_slope() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(size=20_000)
    y = (rng.random(20_000) < 1 / (1 + np.exp(-(0.3 + 0.8 * x)))).astype(float)
    beta, se, ll = a.logit_fit(np.column_stack([np.ones_like(x), x]), y)
    ref = LogisticRegression(penalty=None).fit(x[:, None], y)
    assert beta[0] == pytest.approx(ref.intercept_[0], abs=1e-4)  # lbfgs stops at tol=1e-4
    assert beta[1] == pytest.approx(ref.coef_[0, 0], abs=1e-4)  # lbfgs stops at tol=1e-4
    assert abs(beta[1] - 0.8) < 3 * se[1]  # the true slope is inside a 3-SE band
    assert ll < 0


def test_calibration_flags_bins_outside_their_interval() -> None:
    model = {
        "chosen": "m",
        "test_games": 200,
        "models": {
            "m": {
                "calibration": [
                    {"bin": "0.0-0.5", "games": 100, "mean_predicted": 0.30, "observed": 0.31},
                    {"bin": "0.5-1.0", "games": 100, "mean_predicted": 0.90, "observed": 0.60},
                ]
            }
        },
    }
    out = a.calibration(model)
    assert [b["outside"] for b in out["bins"]] == [False, True]
    assert out["bins_outside"] == 1
