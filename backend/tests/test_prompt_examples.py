"""Step 3.1: the example output of each prompt in n8n/prompts/ passes the strict validation of its endpoint."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from schemas import AssessmentOut, ComparisonNarrativeOut, DocumentAnalysisOut, SelectionChoices, WebResearchOut
from json_fence import strip_json_fence

PROMPTS = Path(__file__).resolve().parents[2] / "n8n" / "prompts"
EXAMPLE = re.compile(r"## Example output.*?```json\n(?P<body>.*?)\n```", re.DOTALL)

pytestmark = pytest.mark.skipif(not PROMPTS.is_dir(), reason="n8n/prompts is not available (e.g. inside Docker)")


def example(name: str) -> dict:
    text = (PROMPTS / name).read_text(encoding="utf-8")
    match = EXAMPLE.search(text)
    assert match, f"{name} has no example output"
    return json.loads(match.group("body"))


@pytest.mark.parametrize("name, model", [
    ("web_research.md", WebResearchOut),
    ("document_analysis.md", DocumentAnalysisOut),
    ("synthesis.md", AssessmentOut),
    ("page_selection.md", SelectionChoices),
    ("comparison.md", ComparisonNarrativeOut),
])
def test_example_output_is_valid(name, model):
    model.model_validate(example(name))


def test_fenced_example_still_parses():
    raw = "```json\n" + json.dumps(example("synthesis.md")) + "\n```"
    AssessmentOut.model_validate(json.loads(strip_json_fence(raw.encode())))


def test_comparison_workflow_carries_the_prompt():
    """WF-E must send the system message written in the prompt file, and name no word the validator rejects as allowed."""
    prompt = (PROMPTS / "comparison.md").read_text(encoding="utf-8")
    system = re.search(r"## System message\n\n```text\n(?P<body>.*?)\n```", prompt, re.DOTALL).group("body")
    workflow = json.loads((PROMPTS.parent / "workflows" / "wf_e_comparison.json").read_text(encoding="utf-8"))
    agent = next(n for n in workflow["nodes"] if n["type"].endswith(".agent"))
    assert agent["parameters"]["options"]["systemMessage"] == system
    assert "llm_usage" not in example("comparison.md")

