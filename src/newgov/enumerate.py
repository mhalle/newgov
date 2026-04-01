from __future__ import annotations

from collections.abc import Iterator

from newgov.client import NewGovClient
from newgov.models import Record

PREFIXES = {
    "special_permit": "SP",
    "accessory_apartment": "BAA",
    "adu_fire": "FADU",
    "historical_review": "HRA",
    "demolition": "BD",
    "zoning_review": "ZR",
    "zoning_permit": "ZPA",
    "building_permit": "BP",
    "electrical": "EL",
    "plumbing": "PL",
    "gas": "GF",
}


def enumerate_records(
    client: NewGovClient,
    prefix: str,
    year: int,
    *,
    start: int = 1,
    max_gap: int = 3,
) -> Iterator[Record]:
    """Yield all records matching {prefix}-{year}-{seq}.

    Increments seq from `start`, stopping after `max_gap` consecutive misses.
    """
    year = year % 100
    seq = start
    misses = 0
    while misses < max_gap:
        record_no = f"{prefix}-{year}-{seq}"
        record = client.find_record(record_no)
        if record is not None:
            misses = 0
            yield record
        else:
            misses += 1
        seq += 1
