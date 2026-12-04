"""Small helpers shared by the pipeline modules."""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Optional


def snake_case(label: str) -> str:
    """'Cash Flowsfromusedin Operating Activities Direct' -> 'cash_flowsfromusedin_operating_activities_direct'."""
    key = re.sub(r"[^0-9a-zA-Z]+", "_", str(label)).strip("_").lower()
    return key or "unnamed"


def to_float(value: Any) -> Optional[float]:
    """Convert to float; None for missing, NaN or infinite values."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def safe_div(numerator: Optional[float], denominator: Optional[float]) -> Optional[float]:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False)


def payload_hash(obj: Any) -> str:
    """MD5 of the canonical JSON form: same data -> same hash, independent of key order."""
    return hashlib.md5(canonical_json(obj).encode("utf-8")).hexdigest()


def flag(code: str, severity: str, message: str) -> dict[str, str]:
    return {"code": code, "severity": severity, "message": message}
