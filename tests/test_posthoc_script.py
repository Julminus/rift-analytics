"""The weighted fit in the S18i post hoc script (scripts/posthoc_s18i.py)."""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

_scripts = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(_scripts))  # it imports calibration_s18i, as when run as a script
_spec = importlib.util.spec_from_file_location("posthoc_s18i", _scripts / "posthoc_s18i.py")
assert _spec
assert _spec.loader
ph = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ph)


def test_weights_act_as_repeated_games() -> None:
    rng = np.random.default_rng(4)
    x = rng.normal(0, 1, 500)
    y = (rng.random(500) < 1 / (1 + np.exp(-1.4 * x))).astype(float)
    w = rng.integers(1, 4, 500).astype(float)
    weighted = ph.wfit(x, y, w)
    repeated = ph.wfit(np.repeat(x, w.astype(int)), np.repeat(y, w.astype(int)))
    assert weighted == pytest.approx(repeated, abs=1e-8)
    beta, _, _ = ph.s.logit_fit(np.column_stack([np.ones(500), x]), y)
    assert ph.wfit(x, y) == pytest.approx(beta, abs=1e-8)
