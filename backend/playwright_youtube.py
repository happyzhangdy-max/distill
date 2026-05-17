"""
Playwright-based YouTube data extraction — bypass yt-dlp sign-in restrictions.
Extracts subtitles (or audio URLs) directly from YouTube page via full browser.
"""
import asyncio
import json
import logging
import os
import re
import urllib.request

logger = logging.getLogger(__name__)

# Regex to extract ytInitialPlayerResponse from page HTML
_PLAYER_RESPONSE_RE = re.compile(r"ytInitialPlayerResponse\s*=\s*({.*?});")

_COOKIES_FILE = "/app/cookies.txt"


def _load_netscape_cookies(filepath: str) -> list[dict]:
    """Load Netscape-format cookies.txt into Playwright cookie format."""
    cookies = []
    if not os.path.exists(filepath):
        logger.warning("Cookies file not found: %s", filepath)
        return cookies
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) >= 7:
                domain, _, path, secure_str, expires, name, value = parts[:7]
                secure = secure_str.lower() == "true"
                cookies.append({
                    "name": name,
                    "value": value,
                    "domain": domain,
                    "path": path,
                    "httpOnly": False,
                    "secure": secure,
                    "expires": int(expires) if expires.isdigit() else 0,
                })
    logger.info("Loaded %d cookies from %s", len(cookies), filepath)
    return cookies


async def _extract_player_response(page) -> dict | None:
    """Extract ytInitialPlayerResponse JSON from page via Playwright JS eval."""
    try:
        data = await page.evaluate("""
            () => {
                const scripts = document.querySelectorAll('script');
                for (const s of scripts) {
                    if (s.textContent.includes('ytInitialPlayerResponse')) {
                        const m = s.textContent.match(/ytInitialPlayerResponse\\s*=\\s*({.*?});/);
                        if (m) {
                            try { return JSON.parse(m[1]); }
                            catch(e) { return null; }
                        }
                    }
                }
                return null;
            }
        """)
        return data
    except Exception as e:
        logger.warning("Failed to extract player response: %s", e)
        return None


async def _extract_data(url: str, headless: bool = True) -> dict:
    """
    Open YouTube video page via Playwright and extract:
    - subtitles: list of {languageCode, name, url} (timedtext API)
    - audio_urls: list of {url, mimeType, bitrate} (direct CDN)
    """
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
        )
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/125.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 720},
            locale="zh-CN",
        )
        # Load cookies for authenticated YouTube access
        pw_cookies = _load_netscape_cookies(_COOKIES_FILE)
        if pw_cookies:
            await context.add_cookies(pw_cookies)
        page = await context.new_page()

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(1)  # Let JS render

            player = await _extract_player_response(page)
            if not player:
                return {"error": "Failed to extract player response from page"}

            result = {"video_id": "", "subtitles": [], "audio_urls": []}

            # Extract video ID
            result["video_id"] = player.get("videoDetails", {}).get("videoId", "")

            # Extract captions/subtitles
            captions = player.get("captions", {})
            tracks = (
                captions.get("playerCaptionsTracklistRenderer", {})
                .get("captionTracks", [])
            )
            for t in tracks:
                result["subtitles"].append({
                    "languageCode": t.get("languageCode", ""),
                    "name": t.get("name", {}).get("simpleText", ""),
                    "url": t.get("baseUrl", ""),
                    "kind": t.get("kind", ""),  # "asr" = auto-generated
                })

            # Extract audio URLs (for transcription fallback)
            streaming = player.get("streamingData", {})
            formats = streaming.get("formats", []) + streaming.get("adaptiveFormats", [])
            for f in formats:
                mime = f.get("mimeType", "")
                if "audio" in mime:
                    url_str = f.get("url", "") or f.get("contentLength", "")
                    if f.get("url"):
                        result["audio_urls"].append({
                            "url": f["url"],
                            "mimeType": mime,
                            "bitrate": f.get("bitrate", 0),
                            "contentLength": f.get("contentLength", 0),
                        })

            return result

        except Exception as e:
            logger.error("Playwright YouTube extraction failed: %s", e)
            return {"error": str(e)}
        finally:
            await browser.close()


def get_subtitles(url: str) -> list[dict]:
    """
    Synchronous wrapper: use Playwright to extract subtitles from a YouTube video.
    Returns list of {languageCode, name, url, kind}.
    On failure, returns empty list.
    """
    try:
        data = asyncio.run(_extract_data(url))
        if "error" in data:
            logger.warning("Playwright subtitle extraction error: %s", data["error"])
            return []
        return data.get("subtitles", [])
    except Exception as e:
        logger.error("get_subtitles failed: %s", e)
        return []


def download_subtitle(subtitle_url: str, fmt: str = "vtt") -> str | None:
    """Download subtitle content from timedtext URL. Returns plain text or None.
    
    Args:
        subtitle_url: The baseUrl from YouTube player response.
        fmt: Format - 'vtt', 'srv1', 'json3', or '' for default (XML).
    """
    try:
        url = subtitle_url
        if fmt:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}fmt={fmt}"
        with urllib.request.urlopen(url, timeout=15) as resp:
            content = resp.read().decode("utf-8")
        return content
    except Exception as e:
        logger.warning("Failed to download subtitle: %s", e)
        return None


def get_audio_urls(url: str) -> list[dict]:
    """
    Synchronous wrapper: use Playwright to extract audio URLs from a YouTube video.
    Returns list of {url, mimeType, bitrate, contentLength}.
    """
    try:
        data = asyncio.run(_extract_data(url))
        if "error" in data:
            return []
        return data.get("audio_urls", [])
    except Exception as e:
        logger.error("get_audio_urls failed: %s", e)
        return []
