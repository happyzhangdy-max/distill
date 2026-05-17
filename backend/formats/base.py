"""
BaseOutputFormat — Abstract base for output format plugins (Garden HTML, Markdown, etc.)
"""
from abc import ABC, abstractmethod
from typing import Any


class BaseOutputFormat(ABC):
    """Plugin interface for rendering extraction results into output formats."""

    # Unique identifier, e.g. "garden_html"
    format_name: str = "unknown"
    # File extension, e.g. ".html"
    file_extension: str = ".txt"
    # Human-readable label, e.g. "Digital Garden HTML"
    label: str = "Unknown Format"

    @abstractmethod
    def render(self, concepts: list[dict], relations: list[dict],
               metadata: dict, transcript: dict, title: str | None = None) -> str:
        """
        Render extracted concepts into output string.

        Args:
            concepts: List of concept dicts (with name, summary, detail, group, quotes, etc.)
            relations: List of relation dicts (with source, target, label, etc.)
            metadata: Dict with source info (video_id, source, title, etc.)
            transcript: Raw transcript dict
            title: Optional display title override

        Returns:
            Rendered output as a string (HTML, Markdown, etc.)
        """
        ...

    @abstractmethod
    def render_preview(self, result_data: dict) -> str:
        """
        Return a short text preview/summary of the result (1-2 lines).
        Used for job status polling & frontend previews.
        """
        ...

    def save(self, content: str, output_dir: str, filename_base: str) -> str:
        """
        Save rendered content to file. Returns the full output path.
        Override for custom save behavior.
        """
        import os
        os.makedirs(output_dir, exist_ok=True)
        path = os.path.join(output_dir, f"{filename_base}{self.file_extension}")
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path


# ---------------------------------------------------------------------------
# Output format registry
# ---------------------------------------------------------------------------

_format_registry: dict[str, type[BaseOutputFormat]] = {}


def register_format(format_cls: type[BaseOutputFormat]) -> type[BaseOutputFormat]:
    """Decorator to register an output format plugin."""
    _format_registry[format_cls.format_name] = format_cls
    return format_cls


def get_format(format_name: str) -> type[BaseOutputFormat]:
    """Get a registered format class by name."""
    if format_name not in _format_registry:
        raise ValueError(f"Unknown output format: {format_name}. "
                         f"Available: {', '.join(list_formats())}")
    return _format_registry[format_name]


def list_formats() -> list[str]:
    """Return names of all registered output format plugins."""
    return list(_format_registry.keys())
