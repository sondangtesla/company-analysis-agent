"""D3.13: Markdown code fences around agent output."""
from __future__ import annotations

import pytest

from json_fence import FENCED_PATHS, strip_json_fence


@pytest.mark.parametrize("raw", [
    '```json\n{"a": 1}\n```',
    '```\n{"a": 1}\n```',
    '  ```JSON\r\n{"a": 1}\r\n```  \n',
    '{"a": 1}',
])
def test_fence_removed(raw):
    assert strip_json_fence(raw.encode()).strip() == b'{"a": 1}'


@pytest.mark.parametrize("raw", ['Berikut hasilnya:\n```json\n{"a": 1}\n```', '{"a": "```"}', "\xff"])
def test_other_text_unchanged(raw):
    data = raw.encode("latin-1") if raw == "\xff" else raw.encode()
    assert strip_json_fence(data) == data


def test_paths():
    assert FENCED_PATHS.match("/reviews/items/abc/web-research")
    assert FENCED_PATHS.match("/reviews/items/abc/assessment")
    assert not FENCED_PATHS.match("/reviews/items/abc/failure")
    assert not FENCED_PATHS.match("/reviews/abc/decisions")


def test_fence_sent_by_n8n_as_a_json_string():
    """n8n's HTTP client encodes a body that is not valid JSON as one JSON string when the type is application/json."""
    import json as _json

    from json_fence import strip_json_fence

    inner = '{"a": "baris\\nbaru", "b": "kutip \\"ini\\""}'
    wrapped = _json.dumps("```json\n" + inner + "\n```").encode()
    assert strip_json_fence(wrapped) == inner.encode()
    prose = _json.dumps("Here is the result").encode()
    assert strip_json_fence(prose) == prose            # not a fence: the validator still sees the real error

