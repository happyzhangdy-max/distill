#!/usr/bin/env python3
"""
Distill Infographic Engine — HTML+CSS → PNG via Playwright

Render beautifully styled HTML (from Vincent's CSS templates) to high-DPI PNG
images using headless Chromium. Zero additional API cost — just Playwright.

Usage:
    from infographic import render_infographic_sync

    png_path = render_infographic_sync(html_str, "output.png")
"""

import asyncio
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Default viewport presets
# ---------------------------------------------------------------------------

VIEWPORT_PRESETS = {
    "square":     (1080, 1080),   # Instagram square
    "portrait":   (1080, 1920),   # Instagram/IG story
    "landscape":  (1920, 1080),   # Twitter card
    "wide":       (1200, 630),    # OG image / social share
    "slides":     (1920, 1280),   # Presentation slide
    "a4":         (794, 1123),    # A4 portrait @ 96dpi
}


def _resolve_viewport(preset_or_size) -> tuple[int, int]:
    """Resolve viewport preset name or (w, h) tuple."""
    if isinstance(preset_or_size, str):
        preset = preset_or_size.lower()
        if preset in VIEWPORT_PRESETS:
            return VIEWPORT_PRESETS[preset]
        raise ValueError(f"Unknown viewport preset '{preset}'. "
                         f"Available: {', '.join(VIEWPORT_PRESETS.keys())}")
    if isinstance(preset_or_size, (tuple, list)) and len(preset_or_size) == 2:
        return tuple(preset_or_size)
    raise TypeError(f"viewport must be a preset name or (width, height) tuple, "
                    f"got {type(preset_or_size).__name__}")


# ---------------------------------------------------------------------------
# Core async renderer
# ---------------------------------------------------------------------------

async def render_infographic(
    html_content: str,
    output_path: str | Path,
    viewport: str | tuple[int, int] = "landscape",
    full_page: bool = False,
    device_scale_factor: float = 2.0,
    wait_until: str = "networkidle",
    wait_timeout: int = 30000,
    wait_selector: Optional[str] = None,
    quality: Optional[int] = None,
    background_color: str = "transparent",
    extra_viewport_height: int = 0,
) -> str:
    """
    Render HTML content to PNG via Playwright.

    Args:
        html_content: Complete HTML document (inline CSS/JS/fonts).
        output_path: Save path for PNG output.
        viewport: Preset name (e.g. "landscape", "square") or (width, height).
        full_page: Capture scrollable full page (ignores viewport height).
        device_scale_factor: 2.0 = Retina @2x (sharp text/edges).
        wait_until: Playwright load event: "load" | "domcontentloaded" |
                    "networkidle" | "commit".
        wait_timeout: Max wait in ms before timeout.
        wait_selector: Optional CSS selector — screenshot waits for it to appear.
        quality: JPEG quality (1-100) for JPEG output; None for lossless PNG.
        background_color: CSS background override ("transparent" = keep HTML bg).
        extra_viewport_height: Extra pixels added to viewport height (for
                               hero sections that need breathing room).

    Returns:
        Absolute path to saved PNG/JPEG file.
    """
    from playwright.async_api import async_playwright

    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    vw, vh = _resolve_viewport(viewport)
    if extra_viewport_height:
        vh += extra_viewport_height

    logger.info(
        "Rendering infographic → %s (viewport=%dx%d, full_page=%s, scale=%.1f)",
        output_path, vw, vh, full_page, device_scale_factor,
    )

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)

        context = await browser.new_context(
            viewport={"width": vw, "height": vh},
            device_scale_factor=device_scale_factor,
            # Allow local file access if needed (fonts, images via data URI)
            bypass_csp=True,
        )

        page = await context.new_page()

        # Render HTML
        await page.set_content(html_content, wait_until=wait_until, timeout=wait_timeout)

        # Wait for optional selector (e.g. an animation to finish)
        if wait_selector:
            await page.wait_for_selector(wait_selector, timeout=wait_timeout)
            # Extra settle time after selector appears (for CSS transitions)
            await page.wait_for_timeout(500)

        # Set background color
        if background_color and background_color != "transparent":
            await page.add_style_tag(
                content=f"html {{ background: {background_color} !important; }}"
            )

        # Infer file type from extension
        ext = output_path.suffix.lower()
        screenshot_kwargs = {
            "path": str(output_path),
            "full_page": full_page,
        }
        if ext == ".jpeg" or ext == ".jpg":
            screenshot_kwargs["type"] = "jpeg"
            if quality is not None:
                screenshot_kwargs["quality"] = quality
        else:
            screenshot_kwargs["type"] = "png"

        await page.screenshot(**screenshot_kwargs)

        await browser.close()

    actual_size = output_path.stat().st_size
    logger.info("Infographic saved (%s, %d bytes)", output_path, actual_size)
    return str(output_path)


# ---------------------------------------------------------------------------
# Synchronous wrapper (for scripts, not for async API handlers)
# ---------------------------------------------------------------------------

def render_infographic_sync(
    html_content: str,
    output_path: str | Path,
    **kwargs,
) -> str:
    """Synchronous wrapper — call from scripts or CLI tools."""
    return asyncio.run(render_infographic(html_content, output_path, **kwargs))


# ---------------------------------------------------------------------------
# CLI usage
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Render HTML infographic to PNG")
    parser.add_argument("input", help="Path to input HTML file")
    parser.add_argument("-o", "--output", default="output.png", help="Output PNG path")
    parser.add_argument("--viewport", default="landscape",
                        help=f"Preset or WxH (e.g. 1200x630). Presets: "
                             f"{', '.join(VIEWPORT_PRESETS.keys())}")
    parser.add_argument("--full-page", action="store_true", help="Capture full page")
    parser.add_argument("--scale", type=float, default=2.0, help="Device scale factor")
    parser.add_argument("--wait", type=int, default=30, help="Wait timeout (seconds)")

    args = parser.parse_args()

    # Parse viewport
    vp = args.viewport
    if vp not in VIEWPORT_PRESETS and "x" in vp:
        parts = vp.split("x")
        vp = (int(parts[0]), int(parts[1]))

    try:
        html = Path(args.input).read_text(encoding="utf-8")
        result = render_infographic_sync(
            html, args.output,
            viewport=vp,
            full_page=args.full_page,
            device_scale_factor=args.scale,
            wait_timeout=args.wait * 1000,
        )
        print(f"✅ Saved: {result}")
    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)
