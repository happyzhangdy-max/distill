"""
BaseSource — Abstract base for source plugins (YouTube, Bilibili, etc.)
"""
from abc import ABC, abstractmethod
from typing import Any


class BaseSource(ABC):
    """Plugin interface for a video/content source (e.g. YouTube, Bilibili)."""

    # Human-readable name, e.g. "YouTube"
    name: str = "unknown"

    @classmethod
    @abstractmethod
    def match_url(cls, url: str) -> str | None:
        """
        Check if *url* belongs to this source.
        Return a canonical resource ID (e.g. video_id) if matched, else None.
        """
        ...

    @abstractmethod
    def fetch_transcript(self, resource_id: str, lang_pref: list[str] | None = None,
                         status_update: callable = None) -> dict:
        """
        Fetch the transcript/subtitle for the given *resource_id*.

        Returns dict with keys:
          - video_id / resource_id
          - language
          - language_code
          - snippets: list of {start, text, duration}
          - full_text: concatenated plain text
          - snippet_count
        """
        ...

    @abstractmethod
    def get_metadata(self, resource_id: str) -> dict:
        """
        Fetch basic metadata (title, description, duration, thumbnail, etc.)
        for the resource. Returns a dict.

        Optional — implement if the source provides rich metadata.
        """
        ...


# ---------------------------------------------------------------------------
# Plugin registry (simple dict-based)
# ---------------------------------------------------------------------------

_source_registry: dict[str, type[BaseSource]] = {}


import re


def _extract_url(text: str) -> str:
    """Extract the first http:// or https:// URL from text (handles mobile copy with prepended title)."""
    m = re.search(r"https?://[^\s]+", text)
    if m:
        return m.group(0)
    return text


def register_source(source_cls: type[BaseSource]) -> type[BaseSource]:
    """Decorator to register a source plugin."""
    _source_registry[source_cls.name.lower()] = source_cls
    return source_cls


def identify_source(url: str) -> tuple[str, str, type[BaseSource]]:
    """
    Identify which source plugin handles *url*.

    Returns (source_name, resource_id, source_class).
    Raises ValueError if no plugin matches.
    """
    # Clean URL: strip any text before the first http:// or https://
    clean_url = _extract_url(url)

    for name, cls in _source_registry.items():
        rid = cls.match_url(clean_url)
        if rid is not None:
            return name, rid, cls
    raise ValueError(
        f"不支持的视频链接。目前支持：YouTube (youtube.com, youtu.be) "
        f"和 B站 (bilibili.com, b23.tv)。\nURL: {url}"
    )


def list_sources() -> list[str]:
    """Return names of all registered source plugins."""
    return list(_source_registry.keys())
