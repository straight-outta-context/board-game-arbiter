"""Local-first document ingestion for Board Game Arbiter."""

from .processor import ProcessingResult, process_document

__version__ = "0.1.0"

__all__ = ["ProcessingResult", "process_document", "__version__"]
