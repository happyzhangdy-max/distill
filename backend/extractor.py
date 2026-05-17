#!/usr/bin/env python3
"""
infogarden-core — Core extraction engine v2.0
Extracts concepts from YouTube/Bilibili (plugin-based) using DeepSeek AI.
Outputs digital garden HTML (and future formats via plugin system).
"""
import json
import os
import time
from urllib.parse import parse_qs, urlparse

from openai import OpenAI

# Import plugin system — this registers all sources and formats automatically
from sources.base import identify_source, list_sources
from sources.youtube import YouTubeSource
from sources.bilibili import BilibiliSource
from formats.base import get_format, list_formats  # formats auto-discovered via __init__

# ---------------------------------------------------------------------------
# Retry decorator for API robustness
# ---------------------------------------------------------------------------

def with_retry(max_retries=3, delay=2.0, backoff=2.0, exceptions=(Exception,)):
    """Decorator: retry on failure with exponential backoff."""
    def decorator(func):
        def wrapper(*args, **kwargs):
            last_exc = None
            wait = delay
            for attempt in range(1, max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exc = e
                    if attempt < max_retries:
                        time.sleep(wait)
                        wait *= backoff
            raise RuntimeError(
                f"{func.__name__} failed after {max_retries} retries: {last_exc}"
            ) from last_exc
        return wrapper
    return decorator

# ---------------------------------------------------------------------------
# DeepSeek client
# ---------------------------------------------------------------------------

def _get_deepseek_client():
    from dotenv import load_dotenv
    load_dotenv()
    k = os.getenv("DEEPSEEK_API_KEY")
    if not k:
        raise RuntimeError("DEEPSEEK_API_KEY not set")
    return OpenAI(api_key=k, base_url="https://api.deepseek.com/v1")

@with_retry(max_retries=3, delay=2.0, backoff=2.0)
def _deepseek_chat_completion(client, prompt, system_msg="You are a knowledge extraction expert. Output ONLY valid JSON."):
    """Call DeepSeek API with retry logic."""
    kwargs = dict(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": prompt},
        ],
        max_tokens=4096,
        temperature=0.3,
    )
    # response_format requires system prompt to mention "JSON"
    if "json" in system_msg.lower() or "json" in prompt.lower():
        kwargs["response_format"] = {"type": "json_object"}
    return client.chat.completions.create(**kwargs)


def _safe_parse_json(content: str) -> list | dict:
    """Parse JSON with fallbacks for common DeepSeek output issues."""
    # Strip markdown code fences
    s = content.strip()
    if s.startswith("```"):
        parts = s.split("```", 2)
        if len(parts) >= 3:
            s = parts[1]
            if s.startswith("json"):
                s = s[4:]
        s = s.strip()

    if not s:
        raise RuntimeError("Empty response from DeepSeek")

    # Try standard parse first
    try:
        return json.loads(s)
    except json.JSONDecodeError as e:
        pass

    # Fallback: try to find a complete JSON object/array
    # DeepSeek with response_format wraps in ```
    for opener, closer in [("{", "}"), ("[", "]")]:
        start = s.find(opener)
        if start == -1:
            continue
        # Find the matching closer from the right
        end = s.rfind(closer)
        if end > start:
            candidate = s[start:end + 1]
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                continue

    raise RuntimeError(
        f"Failed to parse DeepSeek response as JSON: {s[:300]}"
    )

# ---------------------------------------------------------------------------
# Transcript fetching — delegated to source plugins (YouTubeSource.fetch_transcript etc.)
# via process_url() below.

# ---------------------------------------------------------------------------
# DeepSeek concept extraction
# ---------------------------------------------------------------------------

@with_retry(max_retries=2, delay=1.0, backoff=2.0)
def _translate_concepts(concepts, language_code):
    """Translate concepts to Chinese (adds name_zh/summary_zh/detail_zh).
    Handles: English→Chinese, Japanese→Chinese.
    Chinese videos are skipped (already in Chinese).
    """
    # Detect language
    lang = (language_code or "").strip()
    ENG = {"en", "en-US", "en-GB", "en-AU", "en-CA"}
    JPN = {"ja", "ja-JP"}

    is_eng = lang in ENG or lang.startswith("en")
    is_jpn = lang in JPN or lang.startswith("ja")

    if not is_eng and not is_jpn:
        return  # Chinese or other language → no translation needed

    if all(c.get("name_zh") for c in concepts):
        return  # already translated

    clean = []
    for c in concepts:
        clean.append({
            "name": c.get("name", ""),
            "summary": c.get("summary", ""),
            "detail": c.get("detail", ""),
        })

    source_lang = "Japanese" if is_jpn else "English"
    prompt = (
        f"Translate these knowledge concepts from {source_lang} to Chinese. "
        "For each concept, produce a Chinese translation 'name_zh', 'summary_zh', 'detail_zh'.\n"
        "Output a JSON array with the same length and order. "
        "Each object MUST have: name_zh, summary_zh, detail_zh. "
        "Output ONLY valid JSON, no other text.\n\n"
        + json.dumps(clean, ensure_ascii=False)
    )

    client = _get_deepseek_client()
    r = _deepseek_chat_completion(
        client, prompt,
        system_msg="You are a professional translator. Output ONLY valid JSON.",
    )
    content = r.choices[0].message.content.strip()
    translated = _safe_parse_json(content)

    for i, tc in enumerate(translated):
        if i < len(concepts):
            for key in ("name_zh", "summary_zh", "detail_zh"):
                if key in tc:
                    concepts[i][key] = tc[key]


def analyze_concepts(transcript):
    """Send transcript to DeepSeek and return structured concepts."""
    txt = transcript["full_text"][:8000]
    snips = transcript["snippets"]
    tl = [
        f"[{int(s['start']//60):02d}:{int(s['start']%60):02d}] {s['text']}"
        for s in snips[:50]
    ]

    prompt = (
        "Analyze this video transcript. Extract 8-25 core concepts with relations. "
        "For each: name (short), summary (1-2 sentences), detail (2-4 sentences), "
        "related concepts, key quotes (verbatim from transcript). "
        "Group: 1=core, 2=important, 3=example/detail. "
        "Timeline:\n" + "\n".join(tl) +
        "\nTranscript:\n" + txt +
        "\nOutput ONLY valid JSON array, no other text."
    )

    client = _get_deepseek_client()
    r = _deepseek_chat_completion(client, prompt)
    content = r.choices[0].message.content.strip()
    concepts = _safe_parse_json(content)
    return {
        "concepts": concepts,
        "total_tokens": r.usage.total_tokens,
        "prompt_tokens": r.usage.prompt_tokens,
        "completion_tokens": r.usage.completion_tokens,
    }

# ---------------------------------------------------------------------------
# Digital garden HTML renderer (backward-compat wrapper)
# ---------------------------------------------------------------------------

def render_garden(transcript, concepts, title=None):
    """Render garden HTML. Delegates to GardenHTMLFormat plugin."""
    fmt = get_format("garden_html")()
    return fmt.render(
        concepts=concepts,
        relations=[],  # derived from concept.relations internally
        metadata={"title": title or f"Digital Garden - {transcript['video_id']}"},
        transcript=transcript,
        title=title,
    )


# ---------------------------------------------------------------------------
# Pipeline orchestration — multi-format
# ---------------------------------------------------------------------------

def process_url(url, title=None, lang_pref=None, status_update=None):
    """
    Full pipeline: URL → transcript → concepts → ALL format renderings.

    Performs a single DeepSeek extraction, then renders every registered
    output format.  Returns a dict with a ``formats`` key mapping format
    names to their rendered content strings.

    Each registered format gets its own ``.render()`` call with the same
    concept data, so the formats array always matches ``list_formats()``.

    *status_update*: optional callable(status: str, message: str) to report
    progress back to the caller (e.g. "transcribing" → "正在下载音频并转写...")
    """
    source_name, resource_id, source_cls = identify_source(url)
    source = source_cls()

    # Fetch metadata and transcript via source plugin
    try:
        metadata = source.get_metadata(resource_id)
    except Exception:
        metadata = {}

    transcript = source.fetch_transcript(resource_id, lang_pref, status_update)

    # AI concept extraction (ONE call to DeepSeek, shared by all formats)
    result = analyze_concepts(transcript)

    # Translate concepts to Chinese if video is in English
    lang_code = transcript.get("language_code", "")
    _translate_concepts(result["concepts"], lang_code)

    # Render ALL registered output formats with the same extraction result
    formats_result = {}
    for fmt_name in list_formats():
        try:
            fmt_cls = get_format(fmt_name)
            fmt = fmt_cls()
            rendered = fmt.render(
                concepts=result["concepts"],
                relations=[],
                metadata=metadata,
                transcript=transcript,
                title=title,
            )
            formats_result[fmt_name] = rendered
        except Exception as e:
            formats_result[fmt_name] = f"<!-- Error rendering {fmt_name}: {e} -->"

    return {
        "video_id": resource_id,
        "source": source_name,
        "title": title or metadata.get("title", f"Digital Garden - {resource_id}"),
        "transcript": transcript,
        "concepts": result["concepts"],
        "tokens": {
            k: result[k]
            for k in ("total_tokens", "prompt_tokens", "completion_tokens")
        },
        "formats": formats_result,
    }
