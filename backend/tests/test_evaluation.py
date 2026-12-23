from __future__ import annotations

from evaluation.simulate import POLICIES, World, play, summarise


def test_worlds_are_repeatable_and_policies_share_them() -> None:
    a, b = World(5), World(5)
    assert a.events == b.events and a.changes == b.changes
    assert play(a, "copy_latest") == play(b, "copy_latest")


def test_memory_beats_none_and_nothing_beats_perfect_knowledge() -> None:
    world = World(1000)
    runs = {name: play(world, name) for name in ("no_memory", "aftermath", "oracle")}
    attempts = [runs[n]["attempts"] for n in ("oracle", "aftermath", "no_memory")]
    assert attempts == sorted(attempts)
    table = summarise([{name: runs["aftermath"] for name in POLICIES}])
    assert table["policies"]["aftermath"]["extra_attempts_vs_full"] == 0
