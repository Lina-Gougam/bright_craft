import re
from fastapi import HTTPException

_ANOMALY_RE = re.compile(r"^a_(\d+)$")
_INCIDENT_RE = re.compile(r"^i_(\d+)$")


def format_anomaly_id(num_id: int) -> str:
    """Format integer anomaly ID as 'a_' + zero-padded to at least 4 digits."""
    return f"a_{int(num_id):04d}"


def format_incident_id(num_id: int) -> str:
    """Format integer incident ID as 'i_' + zero-padded to at least 3 digits."""
    return f"i_{int(num_id):03d}"


def parse_anomaly_id(raw_id: str) -> int:
    """Parse 'a_0412', 'a_412' into integer ID; raise 422 on invalid format."""
    val = raw_id.strip()
    m = _ANOMALY_RE.match(val)
    if not m:
        raise HTTPException(status_code=422, detail="Invalid anomaly id format")
    num = int(m.group(1))
    if num <= 0:
        raise HTTPException(status_code=422, detail="Invalid anomaly id format")
    return num


def parse_incident_id(raw_id: str) -> int:
    """Parse 'i_031', 'i_31' into integer ID; raise 422 on invalid format."""
    val = raw_id.strip()
    m = _INCIDENT_RE.match(val)
    if not m:
        raise HTTPException(status_code=422, detail="Invalid incident id format")
    num = int(m.group(1))
    if num <= 0:
        raise HTTPException(status_code=422, detail="Invalid incident id format")
    return num
