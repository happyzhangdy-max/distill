"""
InfoGraphicHTMLFormat — OG card infographic as a displayable OutputFormat.
Renders concepts as a shareable 1200×630 infographic card (no Playwright needed).
"""
import json
import os

from .base import BaseOutputFormat, register_format


@register_format
class InfoGraphicHTMLFormat(BaseOutputFormat):
    format_name = "infographic_html"
    file_extension = ".html"
    label = "Infographic"

    def render(self, concepts: list[dict], relations: list[dict],
               metadata: dict, transcript: dict, title: str | None = None) -> str:
        if title is None:
            title = metadata.get("title", "Infographic")

        # Load OG template
        tp = os.path.join(os.path.dirname(__file__), "..", "templates", "infographic", "og.html")
        with open(tp, encoding="utf-8") as f:
            html = f.read()

        # Build concepts HTML (up to 6 items for OG card)
        concepts_html = ""
        for i, c in enumerate(concepts[:6]):
            concepts_html += (
                f'<div class="concept-item">'
                f'<div class="concept-badge">{str(i+1).zfill(2)}</div>'
                f'<div class="concept-body">'
                f'<div class="concept-name">{c["name"]}</div>'
                f'<div class="concept-summary">{c.get("summary", "")}</div>'
                f'</div>'
                f'</div>'
            )
        if len(concepts) > 6:
            concepts_html += (
                f'<div class="concept-item">'
                f'<div class="concept-body" style="text-align:center;opacity:0.6;">'
                f'+{len(concepts) - 6} 个概念 · 见数字花园'
                f'</div></div>'
            )

        # Build tags from concept names as keywords
        tags = " ".join(
            f'<span class="tag">#{c["name"]}</span>'
            for c in concepts[:8]
        )

        # Determine category from source
        source = metadata.get("source", transcript.get("source", "video"))
        cat = source.replace("youtube", "YouTube").replace("bilibili", "Bilibili").upper()

        replacements = {
            "{{COLOR_THEME}}": "dusk",
            "{{TITLE}}": title,
            "{{SUBTITLE}}": f"{len(concepts)} 个核心概念 · {metadata.get('source', transcript.get('source', '视频'))}",
            "{{CATEGORY}}": cat,
            "{{CONCEPTS_HTML}}": concepts_html,
            "{{TAGS_HTML}}": tags,
            "{{RELATIONS_SVG}}": "",
        }
        for k, v in replacements.items():
            html = html.replace(k, v)
        return html

    def render_preview(self, result_data: dict) -> str:
        concepts = result_data.get("concepts", [])
        return f"Infographic with {len(concepts)} concepts — {result_data.get('title', 'untitled')}"
