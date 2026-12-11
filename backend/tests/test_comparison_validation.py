"""Neutrality checks on the comparison narrative (implementation/comparison_design.md §5)."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from comparisons import validate_narrative
from json_fence import FENCED_PATHS
from schemas import ComparisonNarrativeOut


def sheet():
    def fact(ticker, key, value, label="Arus kas", critical=False):
        return {"id": f"{ticker}.{key}", "ticker": ticker, "key": key, "label": label, "value": value,
                "critical": critical}

    return {"companies": [{"ticker": "A.JK"}, {"ticker": "B.JK"}], "facts": [
        fact("A.JK", "cash_flow", "70"),
        fact("A.JK", "total_score", "72,45", label="Skor total"),
        fact("A.JK", "checklist.debt_due_12m", "Utang Rp1.250 miliar", label="Utang jatuh tempo 12 bulan"),
        fact("B.JK", "cash_flow", "40"),
        fact("B.JK", "going_concern", "ada keraguan", label="Kelangsungan usaha", critical=True),
    ]}


def claim(text, *ids):
    return {"text": text, "fact_ids": list(ids)}


def narrative(a_strength=("Arus kas 70", ["A.JK.cash_flow"]),
              b_weakness=("Ada keraguan kelangsungan usaha", ["B.JK.going_concern"]),
              need_fit="Perlu dilihat arus kasnya", difference="Arus kas 70 dibanding 40", companies=None):
    def company(ticker, strengths, weaknesses):
        return {"ticker": ticker, "strengths": strengths, "weaknesses": weaknesses,
                "tradeoff": claim("Arus kas berbeda", "A.JK.cash_flow", "B.JK.cash_flow"),
                "need_fit": [claim(need_fit, f"{ticker}.cash_flow")]}

    built = {
        "A.JK": company("A.JK", [claim(a_strength[0], *a_strength[1])],
                        [claim("Dokumen belum menjelaskan sumbernya", "A.JK.cash_flow")]),
        "B.JK": company("B.JK", [], [claim(b_weakness[0], *b_weakness[1])]),
    }
    return ComparisonNarrativeOut.model_validate({
        "companies": [built[t] if t in built else company(t, [], [claim("x", "A.JK.cash_flow")])
                      for t in (companies or ["A.JK", "B.JK"])],
        "key_differences": [claim(difference, "A.JK.cash_flow", "B.JK.cash_flow")],
    })


def errors(**changes):
    return validate_narrative(narrative(**changes), sheet())


def test_valid_narrative_passes():
    assert errors() == []


@pytest.mark.parametrize("companies", [["A.JK"], ["A.JK", "B.JK", "C.JK"], ["A.JK", "A.JK", "B.JK"]])
def test_exactly_the_compared_companies(companies):
    assert any("exactly once" in e for e in errors(companies=companies))


def test_unknown_fact_id():
    assert any("A.JK.nope" in e for e in errors(a_strength=("Arus kas kuat", ["A.JK.nope"])))


@pytest.mark.parametrize("text", ["Skor arus kas 95", "Arus kas 40", "Arus kas 70%, naik 3 kali"])
def test_invented_number(text):
    assert any("number" in e for e in errors(a_strength=(text, ["A.JK.cash_flow"])))


def test_invented_number_in_a_difference():
    assert errors(difference="Selisih 30 poin")


@pytest.mark.parametrize("text, ids", [
    ("Skor total 72.45", ["A.JK.total_score"]),                       # point and comma are the same number
    ("Sejak 2025, L3 mencatat arus kas 70", ["A.JK.cash_flow"]),      # years and module names are not claims
    ("Utang Rp1.250 miliar jatuh tempo 12 bulan", ["A.JK.checklist.debt_due_12m"]),   # value and label count
])
def test_numbers_that_come_from_the_facts(text, ids):
    assert errors(a_strength=(text, ids)) == []


@pytest.mark.parametrize("text", ["Pilihan terbaik", "Paling Unggul di arus kas", "Sebaiknya pilih A", "Clear WINNER"])
def test_ranking_wording(text):
    assert any("ranking" in e for e in errors(a_strength=(text, ["A.JK.cash_flow"])))
    assert any("ranking" in e for e in errors(need_fit=text))


def test_banned_words_match_whole_words_only():
    assert errors(a_strength=("Bestari dan juaranya", ["A.JK.cash_flow"])) == []


def test_critical_fact_must_be_a_weakness():
    found = errors(b_weakness=("Arus kas lebih rendah", ["B.JK.cash_flow"]))
    assert any("B.JK.going_concern" in e for e in found)


def test_company_cannot_borrow_a_fact():
    assert any("another company" in e for e in errors(a_strength=("Arus kas 40", ["B.JK.cash_flow"])))


def test_a_claim_needs_a_fact_and_a_company_needs_a_weakness():
    with pytest.raises(ValidationError):
        narrative(a_strength=("Tanpa bukti", []))
    data = narrative().model_dump()
    data["companies"][0]["weaknesses"] = []
    with pytest.raises(ValidationError):
        ComparisonNarrativeOut.model_validate(data)


def test_agent_output_may_be_fenced():
    assert FENCED_PATHS.match("/comparisons/5f1c/narrative")
    assert not FENCED_PATHS.match("/comparisons")
