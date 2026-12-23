"""Ground Truth local library core.

Public surface:
- db.connect / db.init_schema
- manifest.Manifest / manifest.Citation
- ingest.ingest_file
- search.search
"""

from .manifest import Citation, Manifest
from .ingest import ingest_file
from .search import search

__all__ = ["Citation", "Manifest", "ingest_file", "search"]
