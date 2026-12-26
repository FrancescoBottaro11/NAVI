"""The optimiser: gets close to the true optimum in few trials, stays within limits, advises no useless change."""

import numpy as np

from app.physics.optimizer import Constraint, Variable, optimize

VARS = [Variable("a", -10, 15, 0.5), Variable("b", -8, 8, 0.5), Variable("c", -5, 5, 0.5)]


def engine(seed):
    """A "true" engine the physics does not know exactly; the third setting does not matter at all."""
    r = np.random.default_rng(seed)
    k, oa, ob = r.uniform(0.7, 1.3, 2), r.uniform(6, 14), r.uniform(-3, 4)
    truth = lambda x: 170 + 0.018 * k[0] * (x[..., 0] - oa) ** 2 + 0.03 * k[1] * (x[..., 1] - ob) ** 2
    pressure = lambda x: 160 + 1.0 * x[..., 0] + 0.5 * x[..., 1]
    physics = lambda x: (170 + 0.018 * (x[:, 0] - 10) ** 2 + 0.03 * (x[:, 1] - 0.5) ** 2, {"p": 161 + 0.95 * x[:, 0] + 0.45 * x[:, 1]})
    evaluate = lambda x: (truth(x) + r.normal(0, 0.15), {"p": pressure(x) + r.normal(0, 0.3)})
    return truth, pressure, physics, evaluate


def _run(seed, limit):
    truth, pressure, physics, evaluate = engine(seed)
    constraints = [Constraint("p", limit, 0.3, 2.0)]
    res = optimize(VARS, constraints, physics, evaluate, np.zeros(3), noise=0.15, scale=1.0, seed=seed)
    grid = np.stack(np.meshgrid(*[np.arange(v.min, v.max + 0.1, 0.5) for v in VARS[:2]], [0.0]), -1).reshape(-1, 3)
    best = truth(grid[pressure(grid) <= limit]).min()
    return res, truth(res.recommended) - best, truth(np.zeros(3)) - truth(res.recommended), pressure


def test_near_the_optimum_and_within_limits():
    losses, outside, total = [], 0, 0
    for seed in range(12):
        res, loss, gain, pressure = _run(seed, 168.0)
        losses.append(loss)
        assert pressure(res.recommended) <= 168.0 + 0.2
        assert abs(gain - res.saving) < 4 * max(res.uncertainty, 0.1)  # the promise is honest
        outside += sum(pressure(p.x) > 168.0 + 0.2 for p in res.trials)
        total += len(res.trials)
        assert len(res.trials) <= 14
    assert np.median(losses) < 0.15 and max(losses) < 0.6
    assert outside / total < 0.05


def test_leaves_alone_what_does_not_matter():
    assert sum(_run(s, 175.0)[0].recommended[2] == 0 for s in range(8)) >= 7
