"""
GardenHTMLFormat — Digital garden HTML renderer plugin.
Three sort modes: narrative (default), timeline (first-occurrence), importance (group).
"""
import json
import os

from .base import BaseOutputFormat, register_format


# ── Keyword extraction ─────────────────────────────────────────────────

def _extract_keywords(text, min_len=2, max_len=4):
    """Generate overlapping n-gram keywords from text."""
    seen = set()
    for n in range(max_len, min_len - 1, -1):
        for i in range(0, max(1, len(text) - n + 1)):
            gram = text[i:i+n]
            if len(gram) >= min_len:
                seen.add(gram)
    return seen


def _score_snippet(st, keywords, full_text):
    """Score a snippet against concept keywords (n-grams)."""
    score = 0
    for kw in keywords:
        if kw in st:
            score += len(kw) * 4
    if score == 0 and full_text and len(full_text) > 4:
        if full_text in st:
            score += len(full_text) * 3
    return score


# ── Two matching strategies ──────────────────────────────────────────
#
# 1. **Narrative (best‑match)** — for each concept, find the snippet
#    with the highest keyword‑match score.  Best captures "where this
#    concept is most substantially discussed" → narrative flow.
#
# 2. **Timeline (first‑occurrence)** — scan snippets chronologically,
#    accept the first snippet above a threshold.  Best captures "when
#    this concept first appeared" → video timeline.

def _compute_narrative(concepts, snips):
    """Return timestamps via best‑match scoring (narrative order)."""
    timeline = []
    for c in concepts:
        name = c.get("name", "")
        summary_text = c.get("summary", "")
        keywords = _extract_keywords(name, 2, 4)

        best_snip = None
        best_score = 0

        # Priority 1: quotes
        for q in c.get("quotes", []):
            q_clean = q.strip()
            for ch in "\u201c\u201d\u2018\u2019":
                q_clean = q_clean.replace(ch, "")
            q_keywords = _extract_keywords(q_clean, 4, 8)
            if not q_keywords:
                q_keywords = {q_clean[:20]}
            for s in snips:
                sc = _score_snippet(s["text"], q_keywords, q_clean)
                if sc > best_score:
                    best_score = sc
                    best_snip = s

        # Priority 2: name keywords
        if not best_snip:
            for s in snips:
                sc = _score_snippet(s["text"], keywords, name)
                if sc > best_score:
                    best_score = sc
                    best_snip = s

        # Priority 3: summary keywords
        if not best_snip and summary_text:
            sum_keywords = _extract_keywords(summary_text, 2, 4)
            for s in snips:
                sc = _score_snippet(s["text"], sum_keywords, summary_text)
                if sc > best_score:
                    best_score = sc
                    best_snip = s

        timeline.append(best_snip["start"] if best_snip else None)
    return timeline


def _compute_timeline(concepts, snips):
    """Return timestamps via first‑occurrence matching (video timeline)."""
    THRESHOLD = 10
    timeline = []
    for c in concepts:
        name = c.get("name", "")
        summary_text = c.get("summary", "")
        keywords = _extract_keywords(name, 2, 4)

        def _first_match(needle_keywords, full_text=""):
            for s in snips:
                sc = _score_snippet(s["text"], needle_keywords, full_text)
                if sc >= THRESHOLD:
                    return s
            return None

        best_snip = None
        for q in c.get("quotes", []):
            q_clean = q.strip()
            for ch in "\u201c\u201d\u2018\u2019":
                q_clean = q_clean.replace(ch, "")
            q_keywords = _extract_keywords(q_clean, 4, 8)
            if not q_keywords:
                q_keywords = {q_clean[:20]}
            s = _first_match(q_keywords, q_clean)
            if s:
                best_snip = s
                break

        if not best_snip:
            best_snip = _first_match(keywords, name)

        if not best_snip and summary_text:
            sum_keywords = _extract_keywords(summary_text, 2, 4)
            best_snip = _first_match(sum_keywords, summary_text)

        timeline.append(best_snip["start"] if best_snip else None)
    return timeline


# ── Sort-block builder ────────────────────────────────────────────────

I18N = {
    "zh": {
        "narrative": "\U0001f4d6 \u53d9\u4e8b\u6392\u5e8f",
        "timeline": "\u23f1 \u6309\u65f6\u95f4\u7ebf",
        "group": "\U0001f4ca \u6309\u91cd\u8981\u6027",
        "top": "\u2b06 \u9876\u90e8",
        "related": "Related:",
        "lang-zh": "\u4e2d",
        "lang-en": "EN",
        # Template i18n
        "subtitle": "\u57fa\u4e8e\u89c6\u9891\u5185\u5bb9\u81ea\u52a8\u6784\u5efa\u7684\u6570\u5b57\u77e5\u8bc6\u82b1\u56ed",
        "vid-label": "\u89c6\u9891 ID",
        "num-concepts": "\u4e2a\u6982\u5ff5",
        "num-timeline": "\u6761\u65f6\u95f4\u7ebf",
        "stat-concepts": "\u6838\u5fc3\u6982\u5ff5",
        "stat-relations": "\u5173\u8054\u5173\u7cfb",
        "stat-timeline": "\u65f6\u95f4\u7247\u6bb5",
        "stat-chars": "\u603b\u5b57\u7b26\u6570",
        "tab-graph": "\u77e5\u8bc6\u56fe\u8c31",
        "tab-concepts": "\u6982\u5ff5",
        "tab-timeline": "\u65f6\u95f4\u7ebf",
        "tab-fulltext": "\u5168\u6587",
        "graph-hint": "\U0001f4a1 \u62d6\u62fd\u8282\u70b9\u67e5\u770b\u5173\u8054 \u00b7 \u6eda\u8f6e\u7f29\u653e \u00b7 \u60ac\u505c\u67e5\u770b\u6982\u8981",
        "theme-dusk": "\u66ae\u8272\u82b1\u56ed",
        "theme-dawn": "\u6668\u66e6\u4e66\u658b",
        "theme-aurora": "\u6df1\u7a7a\u6781\u5149",
    },
    "en": {
        "narrative": "\U0001f4d6 Narrative",
        "timeline": "\u23f1 Timeline",
        "group": "\U0001f4ca Importance",
        "top": "\u2b06 Top",
        "related": "Related:",
        "lang-zh": "ZH",
        "lang-en": "EN",
        # Template i18n
        "subtitle": "AI-generated knowledge garden from video content",
        "vid-label": "Video ID",
        "num-concepts": "concepts",
        "num-timeline": "moments",
        "stat-concepts": "Concepts",
        "stat-relations": "Relations",
        "stat-timeline": "Moments",
        "stat-chars": "Characters",
        "tab-graph": "Knowledge Graph",
        "tab-concepts": "Concepts",
        "tab-timeline": "Timeline",
        "tab-fulltext": "Full Text",
        "graph-hint": "\U0001f4a1 Drag nodes \u00b7 Scroll to zoom \u00b7 Hover for details",
        "theme-dusk": "Dusk Garden",
        "theme-dawn": "Dawn Study",
        "theme-aurora": "Aurora Void",
    },
}

def _build_sort_block(concepts, narrative_order, timeline_ts, cards_html, is_bilingual=False):
    """Build sort controls + card container + embedded data + JS.
    
    Cards_html is in narrative order (sorted by best‑match timestamps).
    If is_bilingual=True, adds language toggle for Chinese/English UI + content.
    """
    concepts_json = json.dumps(concepts, ensure_ascii=False)
    tl_in_narrative = [timeline_ts[i] for i in narrative_order]
    timeline_json = json.dumps(tl_in_narrative, ensure_ascii=False)

    lang_css = ""
    lang_btn = ""
    lang_js = ""
    if is_bilingual:
        lang_css = (
            '.lang-btn-group { display: flex; gap: 4px; margin-left: 4px; }\n'
            '.lang-btn { padding: 6px 10px; border: 1px solid var(--border-soft); '
            'border-radius: 20px; background: var(--card-bg); color: var(--text-secondary); '
            'cursor: pointer; font-size: 0.78em; transition: all 0.2s; min-width: 40px; }\n'
            '.lang-btn:hover { border-color: var(--accent-primary); color: var(--text-primary); }\n'
            '.lang-btn.active { background: var(--accent-primary); border-color: '
            'var(--accent-primary); color: #fff; }\n'
            '/* Language visibility — l-en / l-zh / l-sep classes */\n'
            '.l-zh, .l-en, .l-sep { display: inline; }\n'
            '[data-lang="zh"] .l-zh, [data-lang="zh"] .l-en { display: inline; }\n'
            '[data-lang="en"] .l-zh, [data-lang="en"] .l-sep { display: none; }\n'
        )
        lang_btn = (
            '<span class="lang-btn-group">\n'
            '<button class="lang-btn" onclick="setLang(\'zh\')" id="lb-zh">'
            + I18N["zh"]["lang-zh"] + '</button>\n'
            '<button class="lang-btn" onclick="setLang(\'en\')" id="lb-en">'
            + I18N["zh"]["lang-en"] + '</button>\n'
            '</span>\n'
        )
        lang_js = (
            'window.setLang=function(l){'
            'document.body.dataset.lang=l;'
            'var a=document.querySelectorAll(".lang-btn");'
            'for(var i=0;i<a.length;i++)a[i].classList.remove("active");'
            'document.getElementById("lb-"+l).classList.add("active");'
            'document.querySelectorAll("[data-i18n]").forEach(function(e){'
            'var t=window.I18N[l];'
            'if(t&&t[e.dataset.i18n])e.textContent=t[e.dataset.i18n];});};'
            'window.I18N=' + json.dumps(I18N, ensure_ascii=False) + ';'
            'setLang("zh");'
        )

    css_style = (
        '<style>\n'
        '.sort-controls { display: flex; gap: 8px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }\n'
        '.sort-btn { padding: 6px 16px; border: 1px solid var(--border-soft); '
        'border-radius: 20px; background: var(--card-bg); color: var(--text-secondary); '
        'cursor: pointer; font-size: 0.85em; transition: all 0.2s; }\n'
        '.sort-btn:hover { border-color: var(--accent-primary); color: var(--text-primary); }\n'
        '.sort-btn.active { background: var(--accent-primary); border-color: '
        'var(--accent-primary); color: #fff; }\n'
        '.sort-controls .top-btn { margin-left: auto; font-size: 0.78em; '
        'border-color: var(--border-subtle); opacity: 0.7; }\n'
        '.sort-controls .top-btn:hover { opacity: 1; border-color: var(--accent-gold); color: var(--accent-gold); }\n'
        + lang_css
        + '</style>\n'
    )

    buttons = (
        '<div class="sort-controls">\n'
        '<button class="sort-btn active" '
        'onclick="window.sortCards(\'narrative\')">'
        '<span data-i18n="narrative">' + I18N["zh"]["narrative"] + '</span></button>\n'
        '<button class="sort-btn" '
        'onclick="window.sortCards(\'timeline\')">'
        '<span data-i18n="timeline">' + I18N["zh"]["timeline"] + '</span></button>\n'
        '<button class="sort-btn" '
        'onclick="window.sortCards(\'group\')">'
        '<span data-i18n="group">' + I18N["zh"]["group"] + '</span></button>\n'
        + lang_btn
        + '<button class="sort-btn top-btn" '
        'title="返回顶部" '
        'onclick="window.scrollTo({top:0,behavior:\'smooth\'})">'
        '<span data-i18n="top">' + I18N["zh"]["top"] + '</span></button>\n'
        '</div>\n'
    )

    data_scripts = (
        '<script id="sd" type="application/json">' + concepts_json + '</script>\n'
        '<script id="st" type="application/json">' + timeline_json + '</script>\n'
    )

    js_code = (
        '<script>\n'
        + lang_js
        + '(function(){'
        'var a=JSON.parse(document.getElementById("sd").textContent);'
        'var b=JSON.parse(document.getElementById("st").textContent);'
        'var _orig=Array.from(document.getElementById("cc").children);'
        'window.sortCards=function(m){'
        'var d=document.getElementById("cc");'
        'if(m==="narrative"){'
        'for(var i=0;i<_orig.length;i++){d.appendChild(_orig[i]);}'
        '}else if(m==="timeline"){'
        'var f=a.map(function(_,i){return i}).sort(function(x,y){return (b[x]||999999)-(b[y]||999999)});'
        'for(var i=0;i<f.length;i++){d.appendChild(_orig[f[i]]);}'
        '}else if(m==="group"){'
        'var cards=Array.from(d.children).sort(function(x,y){'
        'return (parseInt(x.getAttribute("data-group"))||3)-(parseInt(y.getAttribute("data-group"))||3);});'
        'for(var i=0;i<cards.length;i++){d.appendChild(cards[i]);}'
        '}'
        'Array.from(d.children).forEach(function(card,i){'
        'card.setAttribute("data-id",String(i+1));'
        'var badge=card.querySelector(".cc-badge");'
        'if(badge)badge.textContent="#"+(i+1);});'
        'document.querySelectorAll(".sort-btn").forEach(function(b){b.classList.remove("active");});'
        'document.querySelector(\'.sort-btn[onclick*="\'+m+\'"]\').classList.add("active");'
        '}})();'
        '</script>\n'
    )

    return (
        css_style
        + buttons
        + '<div id="cc">\n'
        + cards_html
        + '</div>\n'
        + data_scripts
        + js_code
    )


@register_format
class GardenHTMLFormat(BaseOutputFormat):
    format_name = "garden_html"
    file_extension = ".html"
    label = "Digital Garden HTML"

    _builtin_template: str | None = None

    def _load_template(self) -> str:
        if self._builtin_template:
            return self._builtin_template
        tp = os.path.join(os.path.dirname(__file__), "..", "template.html")
        with open(tp, encoding="utf-8") as f:
            GardenHTMLFormat._builtin_template = f.read()
        return self._builtin_template

    def render(self, concepts: list[dict], relations: list[dict],
               metadata: dict, transcript: dict, title: str | None = None) -> str:
        if title is None:
            title = metadata.get("title", f"Digital Garden - {transcript.get('video_id', 'unknown')}")
        vid = transcript.get("video_id", "unknown")
        full = transcript.get("full_text", "")
        snips = transcript.get("snippets", [])

        # Check if bilingual (concepts have name_zh)
        is_bilingual = any(c.get("name_zh") for c in concepts)

        # Compute both sort dimensions
        narrative_ts = _compute_narrative(concepts, snips)
        timeline_ts = _compute_timeline(concepts, snips)

        # Sort by narrative_ts for default display
        narrative_order = sorted(
            range(len(concepts)),
            key=lambda i: narrative_ts[i] if narrative_ts[i] is not None else float('inf')
        )

        # Build cards in narrative order (bilingual if applicable)
        def _tx(orig, zh, css_class=""):
            """Wrap bilingual text pair or single text."""
            if not zh:
                return orig
            return ('<span class="l-en">' + orig + '</span>'
                    '<span class="l-sep"> \u00b7 </span>'
                    '<span class="l-zh">' + zh + '</span>')

        cards_lines = []
        for pos, idx in enumerate(narrative_order):
            c = concepts[idx]
            name_html = _tx(c["name"], c.get("name_zh", ""))
            summary_html = _tx(c.get("summary", ""), c.get("summary_zh", ""))
            detail_html = _tx(c.get("detail", ""), c.get("detail_zh", ""))

            rels = " ".join(
                '<a href="#" class="tag-rel" data-id="' + r + '">' + r + '</a>'
                for r in c.get("relations", [])
            )
            qs = "".join(
                '<div class="quote">&ldquo;' + q + '&rdquo;</div>'
                for q in c.get("quotes", [])
            )
            card = (
                '<div class="concept-card" data-id="' + str(pos+1) + '" data-group="' + str(c.get("group", 3)) + '">'
                '<div class="cc-header"><span class="cc-badge">#' + str(pos+1) + '</span>'
                '<h2>' + name_html + '</h2></div>'
                '<div class="cc-summary">' + summary_html + '</div>'
                '<div class="cc-detail">' + detail_html + '</div>'
                + qs
                + '<div class="cc-tags"><span class="tag-label" data-i18n="related">'
                + I18N["zh"]["related"] + '</span> ' + rels + '</div>'
                '</div>'
            )
            cards_lines.append(card)
        cards_html = "\n".join(cards_lines)

        # Nodes/edges in narrative order
        nodes = [
            {"id": pos + 1, "label": concepts[idx]["name"],
             "title": concepts[idx].get("summary", ""),
             "group": concepts[idx].get("group", 1)}
            for pos, idx in enumerate(narrative_order)
        ]
        names_in_order = [concepts[idx]["name"] for idx in narrative_order]
        edges = []
        for pos, idx in enumerate(narrative_order):
            c = concepts[idx]
            for rel in c.get("relations", []):
                if rel in names_in_order:
                    t = names_in_order.index(rel)
                    edges.append({"from": pos + 1, "to": t + 1})

        sort_block = _build_sort_block(concepts, narrative_order, timeline_ts,
                                        cards_html, is_bilingual)

        # Timeline HTML
        timeline_html = "\n".join(
            '<div class="tl-item"><div class="tl-time">'
            + '{:02d}:{:02d}'.format(int(s["start"]//60), int(s["start"]%60))
            + '</div><div class="tl-text">' + s["text"] + '</div></div>'
            for s in snips
        )

        html = self._load_template()
        replacements = {
            "{{TITLE}}": title,
            "{{VIDEO_ID}}": vid,
            "{{CONCEPT_COUNT}}": str(len(concepts)),
            "{{TIMELINE_COUNT}}": str(len(snips)),
            "{{EDGE_COUNT}}": str(len(edges)),
            "{{CHAR_COUNT}}": str(len(full)),
            "{{CONCEPT_CARDS}}": sort_block,
            "{{TIMELINE_HTML}}": timeline_html,
            "{{FULL_TEXT}}": full,
            "{{NODES_JSON}}": json.dumps(nodes, ensure_ascii=False),
            "{{EDGES_JSON}}": json.dumps(edges, ensure_ascii=False),
        }
        for k, v in replacements.items():
            html = html.replace(k, v)
        return html

    def render_preview(self, result_data: dict) -> str:
        concepts = result_data.get("concepts", [])
        return f"Garden with {len(concepts)} concepts — {result_data.get('title', 'untitled')}"
