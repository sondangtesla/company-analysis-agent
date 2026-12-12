"""Evaluation report of cost and duration per module (no database or n8n needed)."""
from datetime import datetime, timezone

import usage_report as ur


def _call(step, provider, model, tokens_in, tokens_out=0, cost=None):
    return {"step": step, "provider": provider, "model": model, "input_tokens": tokens_in,
            "output_tokens": tokens_out, "cost_usd": cost}


def _item(review_id, calls, status="completed", reused_from=None, modules=("L1", "L3")):
    return {"review_id": review_id, "status": status, "modules": list(modules),
            "document_analysis_reused_from": reused_from,
            "llm_usage": {"calls": calls} if calls else None}


PRICES = {"gemini": (1.0, 4.0), "openai": (2.0, 8.0), "embedding": (0.1, 0.0)}


def test_cost_is_recomputed_from_tokens_with_the_given_prices():
    rows = [_item("a", [_call("document_analysis", "gemini", "g-flash", 1_000_000, 500_000, cost=99.0)])]
    (line,) = ur.summarise_usage(rows, PRICES)
    assert (line.step, line.model, line.calls, line.input_tokens, line.output_tokens) == (
        "document_analysis", "g-flash", 1, 1_000_000, 500_000)
    assert line.cost_usd == 3.0          # 1.0 + 0.5 * 4.0, not the stored 99.0


def test_cost_is_unknown_when_the_price_is_missing():
    rows = [_item("a", [_call("document_analysis", "gemini", "g-flash", 1000, 10)])]
    (line,) = ur.summarise_usage(rows, {"gemini": (None, None)})
    assert line.cost_usd is None


def test_calls_are_grouped_by_step_and_model_and_counted_per_review():
    rows = [
        _item("a", [_call("document_analysis", "gemini", "g-flash", 100, 10),
                    _call("embedding", "embedding", "emb", 50)]),
        _item("b", [_call("document_analysis", "gemini", "g-flash", 300, 30),
                    _call("document_analysis", "gemini", "g-lite", 10, 1)]),
    ]
    lines = {(l.step, l.model): l for l in ur.summarise_usage(rows, PRICES)}
    flash = lines[("document_analysis", "g-flash")]
    assert (flash.calls, flash.reviews, flash.input_tokens, flash.output_tokens) == (2, 2, 400, 40)
    assert lines[("document_analysis", "g-lite")].reviews == 1
    assert lines[("embedding", "emb")].output_tokens == 0


def test_items_without_usage_are_ignored():
    assert ur.summarise_usage([_item("a", []), _item("b", None)], PRICES) == []


def test_step_belongs_to_a_module_and_unknown_steps_are_labelled():
    assert ur.module_of("page_selection") == "L3"
    assert ur.module_of("document_analysis") == "L3"
    assert ur.module_of("embedding") == "L2/L3 insights"
    assert ur.module_of("web_research") == "L2"
    assert ur.module_of("synthesis") == "synthesis"
    assert ur.module_of("something_new") == "other"


def test_reused_reviews_are_counted_once_each_and_cost_nothing():
    rows = [_item("a", [_call("document_analysis", "gemini", "g", 100, 10)]),
            _item("b", [], reused_from="a"),
            _item("c", [], reused_from="a", status="failed")]
    assert ur.reused_count(rows) == 1     # only completed reviews count


def _run(workflow, start_minute, seconds, status="success", last="Return stored"):
    start = datetime(2026, 12, 11, 10, start_minute, 0, tzinfo=timezone.utc)
    return {"workflow": workflow, "status": status, "last_node": last, "started": start,
            "seconds": seconds}


def test_durations_use_successful_runs_and_count_the_failed_ones_apart():
    runs = [_run("C2 Document analysis", 0, 60), _run("C2 Document analysis", 1, 120),
            _run("C2 Document analysis", 2, 180), _run("C2 Document analysis", 3, 900, status="error")]
    (row,) = ur.summarise_durations(runs)
    assert (row.workflow, row.runs, row.failed) == ("C2 Document analysis", 3, 1)
    assert (row.median, row.fastest, row.slowest) == (120, 60, 180)


def test_reused_c2_runs_are_reported_apart_from_the_runs_that_called_gemini():
    runs = [_run("C2 Document analysis", 0, 300), _run("C2 Document analysis", 1, 2, last="Return reused"),
            _run("C2 Document analysis", 2, 4, last="Return reused")]
    rows = {r.workflow: r for r in ur.summarise_durations(runs)}
    assert rows["C2 Document analysis"].runs == 1
    assert rows["C2 Document analysis (reused result)"].runs == 2
    assert rows["C2 Document analysis (reused result)"].median == 3


def test_c2_runs_that_ended_without_a_stored_analysis_are_not_timed_as_analyses():
    runs = [_run("C2 Document analysis", 0, 200),
            _run("C2 Document analysis", 1, 40, last="Return failed"),          # n8n calls it a success
            _run("C2 Document analysis", 2, 10, last="Return awaiting approval"),
            _run("C2 Document analysis", 3, 5, last="Return no report")]
    (row,) = ur.summarise_durations(runs)
    assert (row.runs, row.failed, row.median) == (1, 1, 200)


def test_median_of_an_even_number_of_runs_is_the_midpoint():
    runs = [_run("C1 Web research", 0, 10), _run("C1 Web research", 1, 30)]
    assert ur.summarise_durations(runs)[0].median == 20


def test_only_the_module_workflows_are_reported_in_a_fixed_order():
    runs = [_run("C3 Synthesis", 0, 30), _run("WF-B Daily pipeline", 1, 500), _run("C1 Web research", 2, 50)]
    assert [r.workflow for r in ur.summarise_durations(runs)] == ["C1 Web research", "C3 Synthesis"]


def test_run_seconds_come_from_the_n8n_timestamps():
    execution = {"startedAt": "2026-12-11T10:12:00.000Z", "stoppedAt": "2026-12-11T10:13:30.500Z"}
    assert ur.seconds_between(execution) == 90.5
    assert ur.seconds_between({"startedAt": "2026-12-11T10:12:00.000Z", "stoppedAt": None}) is None


def test_report_says_which_figures_are_not_measured():
    text = ur.render([], [], PRICES, reused=0, reviews=0)
    assert "OpenAI" in text and "not recorded" in text
    assert "no data" in text.lower()


def test_report_shows_cost_totals_and_a_missing_price_as_not_available():
    rows = [_item("a", [_call("document_analysis", "gemini", "g-flash", 1_000_000, 500_000)])]
    text = ur.render(ur.summarise_usage(rows, PRICES), [], PRICES, reused=2, reviews=1)
    assert "g-flash" in text and "3.00" in text
    assert "2 reviews reused" in text
    no_price = ur.render(ur.summarise_usage(rows, {"gemini": (None, None)}), [], {"gemini": (None, None)},
                         reused=0, reviews=1)
    assert "n/a" in no_price
