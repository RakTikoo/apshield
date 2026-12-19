"""Clean, user-facing errors. The CLI turns these into a plain
message and exit code 3 - never a traceback."""


class IngestError(Exception):
    """Input is missing, unreadable, or does not carry the columns
    the scanner needs. Raised before any detection runs."""
