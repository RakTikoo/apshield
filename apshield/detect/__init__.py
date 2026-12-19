"""Detection classes DET-1..DET-7. One module per class; classes are
independent - a class's abstain never silences another class."""

from ..model import ClassResult, ScanData
from ..resolve import Resolution
from . import (
    anomalies,
    bank_change,
    bec_signals,
    exact_dup,
    fuzzy_dup,
    split_invoice,
    vendor_master,
)

_RUNNERS = [
    ("DET-1", exact_dup.run),
    ("DET-2", fuzzy_dup.run),
    ("DET-3", split_invoice.run),
    ("DET-4", bank_change.run),
    ("DET-5", vendor_master.run),
    ("DET-6", anomalies.run),
    ("DET-7", bec_signals.run),
]


def run_all(data: ScanData, resolution: Resolution) -> list[ClassResult]:
    return [runner(data, resolution) for _, runner in _RUNNERS]
