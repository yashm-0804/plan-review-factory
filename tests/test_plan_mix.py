"""The plan mix: remote, FS1 and lock plans are spread evenly, so the mix holds on seeds nobody tuned on."""

import pytest

from factory.config import Config
from factory.pipeline import _fs1_twin_draws, _plan_roles, _roles, make_plan
from factory.questions.pairs import plan_pairs

D = dict(remote=0.4, fs1=0.15, lock=0.8, count=96)


@pytest.mark.parametrize("seed", [1, 7, 22, 31, 40, 50, 63, 1234])
def test_each_kind_of_plan_gets_its_share_on_every_seed(seed):
    roles = _plan_roles(seed, D["remote"], D["fs1"], D["lock"], D["count"])
    remote = sum(r[0] for r in roles)
    ordinary = [r for r in roles if not r[0]]
    fs1 = sum(r[1] for r in ordinary)
    plain = [r for r in ordinary if not r[1]]
    locks = sum(r[3] for r in plain)
    assert abs(remote - 0.4 * 96) <= 1.5
    assert abs(fs1 - 0.15 * len(ordinary)) <= 1.5
    assert abs(locks - 0.8 * len(plain)) <= 2.5  # dice would be off by 4 or more on a quarter of seeds
    assert all(not (r[1] and r[3]) and not (r[0] and (r[1] or r[3])) for r in roles)  # the kinds never overlap
    assert [r[2] for r in roles] == [sum(x[0] for x in roles[:i]) for i in range(96)]  # the running remote count, in one pass


def test_fs1_plan_has_no_locks_and_outward_exits_and_a_twin_that_draws():
    cfg = Config.model_validate({"seed": 5, "count": 40, "dials": {"fs1_plan_prob": 0.5, "bad_exit_swing_prob": 0.9, "lock_plan_prob": 1.0}, "questions": {"fs1_pair_prob": 1.0}})
    idx = [i for i in range(40) if _roles(cfg, i)[1]][:3]
    assert idx
    for i in idx:
        scene = make_plan(cfg, i)[0]
        assert not any(d.locked for d in scene.doors) and scene.plan.remote_room is None
        exits = [d for d in scene.doors if d.is_exit]
        assert exits and all(d.swings_into == "OUTSIDE" for d in exits)
        assert _fs1_twin_draws(scene)
        cands = list(plan_pairs(scene, cfg, i))
        assert len(cands) == len(exits) and all(c[1]["type"] == "fs1_swing" for c in cands)  # one candidate per exit, the first is the random pick
