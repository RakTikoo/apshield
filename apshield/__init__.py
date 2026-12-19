"""AP Shield — offline, deterministic accounts-payable scanner.

The core never pays, approves, or releases anything; it flags
patterns with evidence and a human decides. No network code exists
in this package.
"""

__version__ = "0.1.0"

CLAIM_LINE = (
    "A clean result means no patterns were found in what was "
    "scanned - it is not a statement that no fraud exists."
)
