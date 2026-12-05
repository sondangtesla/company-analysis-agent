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
