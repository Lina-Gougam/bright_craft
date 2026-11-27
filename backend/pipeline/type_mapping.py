import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_MAP_PATH = PROJECT_ROOT / "config" / "anomaly_type_map.json"


def _load_config() -> Dict[str, Any]:
    if CONFIG_MAP_PATH.exists():
        with open(CONFIG_MAP_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


_CFG = _load_config()
_SIMPLE_MAP = _CFG.get("simple", {"declined": "rejection_rise", "surge": "surge", "run": "gradual_decline"})
_SEPARATORS = _CFG.get("separators", ["+", ",", "/", "&", " "])
_PRIORITY = _CFG.get("priority", ["interruption", "rejection_rise", "gradual_decline", "sudden_drop", "surge"])

# Build separator regex
_SEP_PATTERN = re.compile("[" + re.escape("".join(_SEPARATORS)) + "]+")


def map_single_token(
    token: str,
    ratio: Optional[float] = None,
    zero_day: int = 0,
    txn_count: Optional[int] = None,
) -> Optional[str]:
    """Map a single atomic detector token according to spec rules."""
    t = token.strip().lower()
    if not t:
        return None

    # Check top-level legacy map first (e.g. DROP_VOLUME, etc.)
    if token in _CFG and not isinstance(_CFG[token], (dict, list)):
        return _CFG[token]

    # Simple dictionary map
    if t in _SIMPLE_MAP:
        return _SIMPLE_MAP[t]

    # Contextual rules:
    # 1. drop -> interruption when zero_day = 1 or txn_count = 0, else sudden_drop
    if t == "drop":
        if zero_day == 1 or (txn_count is not None and txn_count == 0):
            return "interruption"
        return "sudden_drop"

    # 2. amount -> surge when ratio > 1, else sudden_drop
    if t == "amount":
        if ratio is not None and ratio > 1.0:
            return "surge"
        return "sudden_drop"

    return None


def map_detector_type(
    raw: str,
    ratio: Optional[float] = None,
    zero_day: int = 0,
    txn_count: Optional[int] = None,
) -> str:
    """Map raw detector type string (single or combined) to canonical anomaly type.

    Fails loudly with ValueError listing distinct unmapped values if any part cannot be mapped.
    """
    raw_str = str(raw).strip()
    if not raw_str:
        raise ValueError("Empty detector type cannot be mapped")

    # If raw matches an exact key in config directly
    if raw_str in _CFG and isinstance(_CFG[raw_str], str):
        return _CFG[raw_str]

    # Split combined tokens
    tokens = [tok for tok in _SEP_PATTERN.split(raw_str) if tok]
    if not tokens:
        tokens = [raw_str]

    mapped_canonical: List[str] = []
    unmapped: List[str] = []

    for tok in tokens:
        canonical = map_single_token(tok, ratio=ratio, zero_day=zero_day, txn_count=txn_count)
        if canonical:
            mapped_canonical.append(canonical)
        else:
            unmapped.append(tok)

    if unmapped:
        raise ValueError(
            f"Unmapped detector type part(s) in '{raw_str}': {unmapped}. Cannot guess canonical anomaly type."
        )

    # Pick canonical type that comes first in priority order
    for p in _PRIORITY:
        if p in mapped_canonical:
            return p

    # Fallback to the first mapped token if priority didn't match (should not normally occur)
    return mapped_canonical[0]
