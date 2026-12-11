"""Which market dates get a score: new sessions, and the latest one again when the score rules changed."""
from datetime import date

from pipeline import runner

OLD, NEW = {"as_of_date": date(2026, 12, 7)}, {"as_of_date": date(2026, 12, 8)}
SESSION = date(2026, 12, 8)


def test_only_new_dates_are_scored():
    assert runner.score_targets("score-v2", "score-v2", [NEW], [OLD, NEW], SESSION) == [NEW]
    assert runner.score_targets("score-v2", "score-v2", [], [OLD], SESSION) == []


def test_changed_rules_rescore_the_latest_date():
    assert runner.score_targets("score-v1", "score-v2", [], [OLD, NEW], SESSION) == [NEW]
    assert runner.score_targets("score-v1", "score-v2", [NEW], [OLD, NEW], SESSION) == [NEW]


def test_first_scoring_takes_the_latest_date_only():
    assert runner.score_targets(None, "score-v2", [OLD, NEW], [OLD, NEW], SESSION) == [NEW]
    assert runner.score_targets(None, "score-v2", [], [], SESSION) == [{"as_of_date": SESSION}]
