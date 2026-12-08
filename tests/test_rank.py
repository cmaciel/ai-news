import math
from datetime import datetime, timedelta, timezone

from collector.models import Candidate, Cluster
from collector.rank import score

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
W = {"hn_points": 1.0, "reddit_score": 0.5}
HALF_LIFE = 24.0


def cl(source="Hacker News", signals=None, age_hours=0.0, extra=()):
    cands = [Candidate(source, "t", f"https://x.example/{source}", NOW - timedelta(hours=age_hours),
                       signals or {})]
    for s in extra:
        cands.append(Candidate(s, "t", f"https://x.example/{s}", NOW - timedelta(hours=age_hours), {}))
    return Cluster(id="abc", candidates=cands)


def sc(cluster, bonus=None, now=NOW):
    return score(cluster, W, bonus or {}, HALF_LIFE, now)


def test_more_signal_scores_higher():
    assert sc(cl(signals={"hn_points": 500})) > sc(cl(signals={"hn_points": 50}))


def test_multi_source_bonus():
    assert math.isclose(sc(cl(extra=("Reddit", "RSS"))) - sc(cl()), 1.0)


def test_older_decays():
    fresh = sc(cl(signals={"hn_points": 100}))
    old = sc(cl(signals={"hn_points": 100}, age_hours=HALF_LIFE))
    assert math.isclose(old, fresh / 2)


def test_source_bonus_lets_lab_post_pass_floor():
    lab = cl(source="Anthropic Blog")
    assert sc(lab) == 0
    assert sc(lab, bonus={"Anthropic Blog": 3.0}) >= 3.0


def test_empty_signals_scores_zero_without_bonus():
    assert sc(cl()) == 0.0
