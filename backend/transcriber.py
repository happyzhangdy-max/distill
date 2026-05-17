"""
transcriber.py — Audio transcription fallback using faster-whisper.

When a video has no subtitles, this module downloads the audio and transcribes
it locally using a Whisper model via faster-whisper (CTranslate2 engine, no PyTorch).

Supports:
  - YouTube: audio downloaded via yt-dlp
  - Bilibili: audio downloaded via bilibili-api-python (bypasses yt-dlp 412 issue)

Model: tiny (39M params, ~500MB RAM, excellent for 2C2G servers)
"""
import asyncio
import logging
import os
import re
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

_MODEL = None

# ── Bilibili helpers ──────────────────────────────────────────────────────

_BV_PATTERN = re.compile(r'[Bb][Vv][0-9A-Za-z]{10,}')


def _is_bilibili_url(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return any(d in host for d in ["bilibili.com", "b23.tv"])


def _extract_bvid(url: str) -> str:
    """Extract BV id from a Bilibili URL."""
    m = _BV_PATTERN.search(url)
    if m:
        return m.group()
    # b23.tv short URL: resolve redirect to find the BV
    if "b23.tv" in urlparse(url).netloc:
        try:
            req = urllib.request.Request(url, method="HEAD")
            req.add_header("User-Agent", "Mozilla/5.0")
            resp = urllib.request.urlopen(req, timeout=10)
            resolved = resp.url
            m = _BV_PATTERN.search(resolved)
            if m:
                return m.group()
        except Exception:
            pass
    raise ValueError(f"Could not extract Bilibili video ID from: {url}")


def _download_bilibili_audio(url: str, output_path: str) -> str:
    """
    Download audio from a Bilibili video using bilibili-api-python.
    Returns the path to the downloaded audio file (AAC in .m4s container).
    """
    import asyncio
    from bilibili_api import video as bili_video

    bvid = _extract_bvid(url)
    logger.info(f"Downloading Bilibili audio: {bvid}")

    async def _dl():
        v = bili_video.Video(bvid=bvid)
        info = await v.get_info()
        pages = info.get("pages", [])
        if not pages:
            raise RuntimeError(f"No playable pages for {bvid}")
        cid = pages[0]["cid"]
        play_info = await v.get_download_url(cid=cid)

        audio_list = play_info.get("dash", {}).get("audio", [])
        if not audio_list:
            raise RuntimeError(f"No audio streams available for {bvid}")

        # Pick the highest bandwidth stream (best quality)
        best = max(audio_list, key=lambda a: a.get("bandwidth", 0))
        audio_url = best.get("url") or best.get("base_url", "")
        if not audio_url and best.get("backup_url"):
            audio_url = best["backup_url"][0]
        if not audio_url:
            raise RuntimeError(f"No downloadable URL for {bvid}")

        logger.info(f"Downloading audio stream (id={best.get('id')}, "
                    f"bandwidth={best.get('bandwidth')})")
        return audio_url, bvid

    audio_url, bvid = asyncio.run(_dl())

    # Download via curl (much faster than urllib for large files)
    raw_path = output_path.rsplit(".", 1)[0] + ".m4a"
    curl_cmd = [
        "curl", "-sS", "-L",
        "-A", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "-e", "https://www.bilibili.com",
        "-o", raw_path,
        audio_url,
    ]
    subprocess.run(curl_cmd, capture_output=True, text=True, timeout=120)
    if not os.path.exists(raw_path) or os.path.getsize(raw_path) == 0:
        raise RuntimeError(f"Failed to download audio for {bvid}")

    # Convert to 16kHz mono MP3 for faster Whisper processing
    _convert_start = time.time()
    mp3_path = output_path
    subprocess.run(
        ["ffmpeg", "-y", "-i", raw_path, "-ac", "1", "-ar", "16000",
         "-b:a", "64k", mp3_path],
        capture_output=True, text=True, timeout=30,
    )

    size_mb = os.path.getsize(mp3_path) / 1024 / 1024
    logger.info(f"Downloaded {bvid} audio -> {mp3_path} ({size_mb:.1f}MB), "
                f"converted in {time.time()-_convert_start:.1f}s")

    # Clean up raw file
    try:
        os.remove(raw_path)
    except Exception:
        pass

    return mp3_path
    return raw_path


# ── YouTube downloader ────────────────────────────────────────────────────

def _download_youtube_audio(url: str, output_path: str, max_duration: int | None = None) -> str:
    """Download audio from a YouTube video using yt-dlp."""
    cmd = [
        "yt-dlp", "-x", "--audio-format", "mp3",
        "--cookies", "/app/cookies.txt",
        "--remote-components", "ejs:github",
        "--js-runtimes", "node",
        "-o", output_path,
    ]
    if max_duration:
        cmd.extend(["--download-sections", f"*0:{max_duration}"])
    cmd.append(url)

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        err = result.stderr
        # User-friendly error for bot/sign-in blocking
        if "sign in" in err.lower() or "bot" in err.lower():
            raise RuntimeError(
                "该YouTube视频需要登录验证，服务器 IP 被 YouTube 限制访问。"
                "请尝试其他视频或联系管理员。"
            )
        raise RuntimeError(f"Failed to download audio from {url}: {err[:500]}")

    base = output_path.rsplit(".", 1)[0]
    for ext in (".mp3", ".m4a", ".webm", ".wav"):
        p = f"{base}{ext}"
        if os.path.exists(p):
            os.rename(p, output_path)
            return output_path
    if os.path.exists(output_path):
        return output_path
    raise RuntimeError(f"Downloaded audio not found (tried {output_path})")


# ── Main dispatch ─────────────────────────────────────────────────────────

def download_audio(url: str, output_path: str, max_duration: int | None = None) -> str:
    """
    Download audio from a video URL.
    Dispatches to the appropriate downloader based on the source.
    Returns path to the MP3 file.
    """
    if _is_bilibili_url(url):
        return _download_bilibili_audio(url, output_path)
    else:
        return _download_youtube_audio(url, output_path, max_duration)


# ── Whisper transcription ─────────────────────────────────────────────────

def _get_model():
    """Lazy-load the Whisper model (loaded once, reused across calls)."""
    global _MODEL
    if _MODEL is None:
        from faster_whisper import WhisperModel
        t0 = time.time()
        logger.info("Loading Whisper tiny model...")
        _MODEL = WhisperModel("tiny", device="cpu", compute_type="int8")
        logger.info(f"Whisper model loaded in {time.time()-t0:.1f}s")
    return _MODEL


def transcribe(audio_path: str, language: str | None = None) -> dict:
    """
    Transcribe an audio file using the Whisper model.
    
    Returns:
        dict with:
          - full_text: concatenated plain text
          - snippets: list of {start, text, duration}
          - language: detected/specified language code
          - language_probability: confidence of language detection
    """
    model = _get_model()

    t0 = time.time()
    segments, info = model.transcribe(
        audio_path,
        beam_size=1,  # faster, less accurate but fine for concept extraction
        language=language,
    )

    snips = []
    full_text_parts = []

    for seg in segments:
        text = seg.text.strip()
        if not text:
            continue
        duration = seg.end - seg.start
        snips.append({
            "start": round(seg.start, 2),
            "text": text,
            "duration": round(duration, 2),
        })
        full_text_parts.append(text)

    logger.info(f"Transcribed {audio_path} in {time.time()-t0:.1f}s, "
                f"{len(snips)} segments, "
                f"language={info.language} (p={info.language_probability:.2f})")

    return {
        "full_text": " ".join(full_text_parts),
        "snippets": snips,
        "language": info.language,
        "language_probability": info.language_probability,
        "snippet_count": len(snips),
    }


# ── End-to-end ────────────────────────────────────────────────────────────

def transcribe_url(url: str, language: str | None = None, max_duration: int | None = None) -> dict:
    """
    End-to-end: download audio from URL + transcribe.
    Returns the same dict as transcribe().
    """
    temp_dir = tempfile.mkdtemp(prefix="distill_")
    try:
        output_path = os.path.join(temp_dir, "audio.mp3")
        audio_path = download_audio(url, output_path, max_duration)
        result = transcribe(audio_path, language)
        return result
    finally:
        import shutil
        try:
            shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception:
            pass
