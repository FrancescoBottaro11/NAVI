"""The settings search on engines that do not behave like its prior. Misspecified simulation, NOT real-engine validation."""

import numpy as np
import pytest

from app.physics.optimizer import Constraint, Variable, optimize

pytestmark = pytest.mark.benchmark

VARS = [Variable("pmax", -6, 12, 0.5), Variable("comp", -3, 5, 0.5), Variable("idle", -5, 5, 0.5)]
SEEDS = 20
BASE_PMAX, BASE_RISE = 150.0, 34.0


def prior(x):
    """What the optimiser believes before trying."""
    p, c = x[:, 0], x[:, 1]
    sfoc = 170 - 0.23 * p + 0.012 * p**2 - 0.05 * c + 0.02 * c**2
    return sfoc, {"pmax": BASE_PMAX + p, "rise": BASE_RISE + p - c}


def engine(regime: str, rng):
    """The true engine of one regime: (consumption, peak pressure, pressure rise, noise on consumption, limit on peak pressure)."""
    k = rng.uniform(0.85, 1.15, 2)
    if regime == "steep_coupling":
        pmax = lambda x: BASE_PMAX + 1.35 * x[..., 0] + 0.025 * x[..., 0] ** 2
        rise = lambda x: BASE_RISE + 1.35 * x[..., 0] + 0.025 * x[..., 0] ** 2 - x[..., 1]
        sfoc = lambda x: 170 - 0.23 * k[0] * x[..., 0] + 0.012 * x[..., 0] ** 2 - 0.05 * x[..., 1] + 0.02 * k[1] * x[..., 1] ** 2
        return sfoc, pmax, rise, 0.18, 158.0
    pmax = lambda x: BASE_PMAX + k[0] * x[..., 0]
    rise = lambda x: BASE_RISE + k[0] * x[..., 0] - x[..., 1]
    if regime == "shifted_valley":
        best, comp = rng.uniform(3, 6), rng.uniform(0, 3)
        sfoc = lambda x: 168.6 + np.where(x[..., 0] < best, 0.035, 0.09) * np.abs(x[..., 0] - best) ** 1.5 + 0.06 * np.abs(x[..., 1] - comp) ** 1.3
        return sfoc, pmax, rise, 0.18, 158.0
    sfoc = lambda x: 170 - 0.23 * k[0] * x[..., 0] + 0.012 * k[1] * x[..., 0] ** 2 - 0.05 * x[..., 1] + 0.02 * x[..., 1] ** 2
    if regime == "noisy":
        return sfoc, pmax, rise, 0.36, 158.0
    return sfoc, pmax, rise, 0.18, BASE_PMAX + 1.5  # tight margin


def run(regime: str, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    sfoc, pmax, rise, noise, limit = engine(regime, rng)
    constraints = [Constraint("pmax", limit, 0.5, 1.2), Constraint("rise", 42.0, 0.6, 1.5)]
    evaluate = lambda x: (float(sfoc(x)) + rng.normal(0, noise), {"pmax": float(pmax(x)) + rng.normal(0, 0.5), "rise": float(rise(x)) + rng.normal(0, 0.6)})
    r = optimize(VARS, constraints, prior, evaluate, np.zeros(3), noise=max(noise, 0.2), scale=0.8, seed=seed)
    broken = lambda x: bool(pmax(x) > limit or rise(x) > 42.0)
    grid = np.stack(np.meshgrid(*[np.arange(v.min, v.max + 0.1, 0.5) for v in VARS[:2]], [0.0]), -1).reshape(-1, 3)
    best = sfoc(grid[(pmax(grid) <= limit) & (rise(grid) <= 42.0)]).min()
    true_saving = float(sfoc(np.zeros(3)) - sfoc(r.recommended))
    moved = not np.allclose(r.recommended, 0)
    return {
        "regret": float(sfoc(r.recommended) - best), "advice_broken": broken(r.recommended), "trials_broken": sum(broken(t.x) for t in r.trials), "trials": len(r.trials),
        "covered95": abs(true_saving - r.saving) <= 1.96 * r.uncertainty + 1e-9 if moved else None,
        "covered90": abs(true_saving - r.saving) <= 1.645 * r.uncertainty + 1e-9 if moved else None,
        "pruned": r.recommended[2] == 0,
    }


@pytest.mark.parametrize("regime", ["steep_coupling", "shifted_valley", "noisy", "tight_margin"])
def test_regime(regime):
    runs = [run(regime, s) for s in range(SEEDS)]
    covered = [r["covered95"] for r in runs if r["covered95"] is not None]
    m = {
        "regret": float(np.median([r["regret"] for r in runs])), "advice": float(np.mean([r["advice_broken"] for r in runs])),
        "trials": sum(r["trials_broken"] for r in runs) / sum(r["trials"] for r in runs), "cover95": float(np.mean(covered)) if covered else 1.0,
        "cover90": float(np.mean([r["covered90"] for r in runs if r["covered90"] is not None] or [1.0])), "pruned": float(np.mean([r["pruned"] for r in runs])),
        "moved": len(covered), "mean_trials": float(np.mean([r["trials"] for r in runs])),
    }
    print(f"\n| {regime} | regret {m['regret']:.2f} | advice over limit {m['advice']:.0%} | trials over limit {m['trials']:.1%} | 95% cover {m['cover95']:.0%} "
          f"| 90% cover {m['cover90']:.0%} | idle lever left alone {m['pruned']:.0%} | settings changed {m['moved']}/{SEEDS} | trials {m['mean_trials']:.1f} |")
    assert m["advice"] <= 0.05
    assert m["trials"] <= 0.08
    assert 0.85 <= m["cover95"] <= 1.0
    assert m["pruned"] >= 0.85
    if regime != "tight_margin":
        assert m["regret"] <= 0.25
