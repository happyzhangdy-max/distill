#!/usr/bin/env python3
"""
infogarden-api v2.0 — FastAPI webapp with async task queue, retry & plugins.
"""
import asyncio
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from extractor import process_url
from formats.base import list_formats, get_format

# ── Format filename helpers ───────────────────────────────────────────────

FORMAT_PREFIX_MAP = {
    "garden_html": "garden",
    "article_html": "article",
    "mindmap_html": "mindmap",
}


def _format_filename(format_name: str, video_id: str) -> str:
    """Map format_name to output filename like garden_{vid}.html ."""
    prefix = FORMAT_PREFIX_MAP.get(format_name, format_name.replace("_html", ""))
    return f"{prefix}_{video_id}.html"

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

app = FastAPI(title="Distill", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/app", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")

OUTPUT_DIR = Path(__file__).parent.parent / "outputs"
OUTPUT_DIR.mkdir(exist_ok=True)

# In-memory job store (swap to Redis later)
jobs: dict[str, dict] = {}

# Extract timeout (seconds)
EXTRACT_TIMEOUT = 360  # generous for transcription + DeepSeek

# ---------------------------------------------------------------------------
# Models with validation
# ---------------------------------------------------------------------------

class ExtractRequest(BaseModel):
    url: str = Field(..., min_length=5, max_length=2048, description="Video URL to extract")
    title: str | None = Field(None, max_length=256, description="Optional display title")
    lang: list[str] | None = Field(None, description="Language preference order, e.g. ['zh-TW', 'en']")

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        v = v.strip()
        parsed = urlparse(v)
        if not parsed.scheme or not parsed.netloc:
            raise ValueError("Invalid URL — must include scheme and host (e.g. https://...)")
        return v


# ---------------------------------------------------------------------------
# Frontend
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
async def frontend():
    idx = FRONTEND_DIR / "index.html"
    if idx.exists():
        return idx.read_text(encoding="utf-8")
    return "<h1>Distill</h1><p>Frontend not built yet.</p>"

# ---------------------------------------------------------------------------
# API status
# ---------------------------------------------------------------------------

@app.get("/api")
async def root():
    from sources.base import list_sources
    from formats.base import list_formats
    return {
        "name": "Distill API",
        "version": "0.2.0",
        "status": "running",
        "sources": list_sources(),
        "formats": list_formats(),
    }

# ---------------------------------------------------------------------------
# Async extraction worker
# ---------------------------------------------------------------------------

async def _run_extraction(job_id: str, url: str, title: str | None, lang: list[str] | None):
    """Background worker: runs extraction, saves all formats, updates job store."""
    try:
        # Set initial status
        jobs[job_id]["status"] = "processing"

        # Progress callback (thread-safe: CPython GIL protects dict ops)
        def status_update(status: str, message: str):
            if job_id in jobs:
                jobs[job_id]["status"] = status
                jobs[job_id]["message"] = message

        # Run CPU/IO-bound process_url in thread pool
        result = await asyncio.wait_for(
            asyncio.to_thread(
                process_url, url=url, title=title,
                lang_pref=lang, status_update=status_update
            ),
            timeout=EXTRACT_TIMEOUT,
        )

        vid = result["video_id"]

        # Save each format to its own file
        formats_info = []
        for fmt_name, html_content in result["formats"].items():
            filename = _format_filename(fmt_name, vid)
            out_path = OUTPUT_DIR / filename
            out_path.write_text(html_content, encoding="utf-8")
            formats_info.append({
                "name": fmt_name,
                "label": get_format(fmt_name).label,
                "url": f"/api/format/{vid}/{fmt_name}",
            })

        # Save metadata JSON (contains full extraction result sans rendered HTML)
        meta = {
            k: v for k, v in result.items() if k != "formats"
        }
        meta["formats"] = formats_info
        meta["time"] = datetime.now(timezone.utc).isoformat()
        meta_path = OUTPUT_DIR / f"{vid}.json"
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

        jobs[job_id] = {
            "status": "done",
            "job_id": job_id,
            "video_id": vid,
            "source": result.get("source", "unknown"),
            "title": result.get("title", vid),
            "concepts": len(result["concepts"]),
            "tokens": result["tokens"],
            "formats": formats_info,
        }

    except asyncio.TimeoutError:
        jobs[job_id] = {
            "status": "error",
            "job_id": job_id,
            "error": f"Extraction timed out after {EXTRACT_TIMEOUT}s",
            "video_id": None,
        }
    except Exception as e:
        jobs[job_id] = {
            "status": "error",
            "job_id": job_id,
            "error": str(e),
            "video_id": None,
        }

# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------

@app.post("/api/extract", status_code=202)
async def extract(req: ExtractRequest, background_tasks: BackgroundTasks):
    """
    Submit a URL for extraction.

    Returns immediately with a job_id (HTTP 202 Accepted).
    Poll /api/status/{job_id} for completion.
    """
    job_id = uuid.uuid4().hex[:12]
    jobs[job_id] = {
        "status": "pending",
        "job_id": job_id,
        "video_id": None,
        "error": None,
    }

    # Schedule background extraction
    background_tasks.add_task(
        _run_extraction,
        job_id=job_id,
        url=req.url,
        title=req.title,
        lang=req.lang,
    )

    return {
        "job_id": job_id,
        "status": "pending",
        "poll_url": f"/api/status/{job_id}",
    }


@app.get("/api/status/{job_id}")
async def get_status(job_id: str):
    """Poll extraction job status."""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    return jobs[job_id]


@app.get("/api/format/{video_id}/{format_name}", response_class=HTMLResponse)
async def get_format_output(video_id: str, format_name: str):
    """
    Get rendered output for a specific format.

    Args:
        video_id: The YouTube/Bilibili video ID.
        format_name: One of the registered format names (e.g. 'garden_html',
                     'article_html', 'mindmap_html').

    Returns the rendered HTML content for that format.
    """
    # Validate format name
    available = list_formats()
    if format_name not in available:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown format '{format_name}'. Available: {available}",
        )
    # Build filename and find it
    filename = _format_filename(format_name, video_id)
    path = OUTPUT_DIR / filename
    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Output not found for video '{video_id}' format '{format_name}'. "
                   f"Run extraction first.",
        )
    return path.read_text(encoding="utf-8")


# ── Backward-compat aliases ───────────────────────────────────────────────

@app.get("/api/garden/{video_id}", response_class=HTMLResponse)
async def get_garden(video_id: str):
    """[DEPRECATED] Use /api/format/{video_id}/garden_html instead."""
    return await get_format_output(video_id, "garden_html")


@app.get("/api/meta/{video_id}")
async def get_meta(video_id: str):
    """Get extraction metadata JSON for a completed extraction."""
    path = OUTPUT_DIR / f"{video_id}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Metadata not found")
    return JSONResponse(content=json.loads(path.read_text(encoding="utf-8")))


# ── Discovery ─────────────────────────────────────────────────────────────

@app.get("/api/history")
async def list_history(limit: int = 20):
    """List recent extractions (newest first)."""
    files = sorted(OUTPUT_DIR.glob("*.json"), reverse=True)[:limit]
    items = []
    for f in files:
        # Skip non-meta JSON files
        if f.name.count("_") > 0:
            continue
        try:
            meta = json.loads(f.read_text(encoding="utf-8"))
            items.append({
                "video_id": meta.get("video_id"),
                "source": meta.get("source", "unknown"),
                "title": meta.get("title"),
                "concepts": meta.get("concepts", 0),
                "time": meta.get("time", ""),
                "formats": meta.get("formats", []),
            })
        except (json.JSONDecodeError, OSError):
            continue
    return items


@app.get("/api/formats")
async def list_output_formats():
    """List available output formats."""
    return {"formats": list_formats()}


@app.get("/api/sources")
async def list_sources_api():
    """List available source plugins."""
    from sources.base import list_sources
    return {"sources": list_sources()}


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

@app.get("/api/health")
async def health():
    """Simple health check endpoint."""
    return {
        "status": "ok",
        "active_jobs": sum(1 for j in jobs.values() if j["status"] in ("pending", "processing")),
        "total_jobs": len(jobs),
    }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
