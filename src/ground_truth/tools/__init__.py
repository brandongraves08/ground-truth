"""Agent tool layer for Ground Truth.

Provides a small registry with scope/confirmation gates and library/KG/radio tools.
"""

from .kg_tools import kg_lookup
from .library_tools import DocumentNotFound, read_document, search_library
from .radio_tools import RadioUnavailable, radio_status, send_radio_message
from .registry import (
    ConfirmationRequired,
    Registry,
    Tool,
    ToolError,
    UnknownTool,
    default_registry,
)

__all__ = [
    "ConfirmationRequired",
    "DocumentNotFound",
    "RadioUnavailable",
    "Registry",
    "Tool",
    "ToolError",
    "UnknownTool",
    "default_registry",
    "kg_lookup",
    "read_document",
    "radio_status",
    "search_library",
    "send_radio_message",
]
