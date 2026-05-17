"""
Bilibili source plugin — transcript via bilibili-api-python.
"""
import json
import logging
import os
import re
import urllib.request
from urllib.parse import urlparse, parse_qs

from .base import BaseSource, register_source

logger = logging.getLogger(__name__)

# Optional: transcriber fallback for videos without subtitles
try:
    from transcriber import transcribe_url
    HAS_TRANSCRIBER = True
except ImportError:
    HAS_TRANSCRIBER = False
try:
    import bilibili_api
    from bilibili_api import video as bili_video
    HAS_BILIBILI_API = True
except ImportError:
    HAS_BILIBILI_API = False


@register_source
class BilibiliSource(BaseSource):
    name = "bilibili"

    # BV / AV number patterns
    BV_PATTERN = re.compile(r"BV[0-9A-Za-z]{10,}")
    AV_PATTERN = re.compile(r"av(\d+)")

    @classmethod
    def match_url(cls, url: str) -> str | None:
        p = urlparse(url)
        host = (p.hostname or "").lower()
        if "bilibili.com" not in host and "b23.tv" not in host:
            return None

        # Check for BV id
        bv_match = cls.BV_PATTERN.search(url)
        if bv_match:
            return bv_match.group(0)

        # Check for AV number
        av_match = cls.AV_PATTERN.search(url)
        if av_match:
            return av_match.group(0)

        # b23.tv short URL → resolve the 302 redirect to get real BV/AV
        if "b23.tv" in host:
            return cls._resolve_b23_tv(url)

        return None

    @classmethod
    def _resolve_b23_tv(cls, url: str) -> str | None:
        """Follow the 302 redirect from a b23.tv short URL to extract the real BV/AV id."""
        try:
            req = urllib.request.Request(url, method="HEAD")
            from urllib.request import HTTPRedirectHandler, build_opener, HTTPError

            class NoRedirect(HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, headers, newurl):
                    return None  # stop at the first redirect

            opener = build_opener(NoRedirect)
            with opener.open(req, timeout=10) as resp:
                target = resp.headers.get("Location", "")

            if not target:
                return None

            # Parse the resolved URL for BV/AV
            bv = cls.BV_PATTERN.search(target)
            if bv:
                return bv.group(0)
            av = cls.AV_PATTERN.search(target)
            if av:
                return av.group(0)
            return None

        except HTTPError as e:
            # NoRedirect opener raises HTTPError(302) — Location is in headers
            target = e.headers.get("Location", "")
            if not target:
                return None
            bv = cls.BV_PATTERN.search(target)
            if bv:
                return bv.group(0)
            av = cls.AV_PATTERN.search(target)
            if av:
                return av.group(0)
            return None
        except Exception:
            return None

    def _get_bvid(self, resource_id: str) -> str:
        """Normalize to BV id for bilibili-api."""
        if resource_id.startswith("BV") or resource_id.startswith("bv"):
            return resource_id
        if resource_id.startswith("av"):
            return None  # will be passed as aid
        return resource_id

    def fetch_transcript(self, resource_id: str, lang_pref: list[str] | None = None,
                         status_update: callable = None) -> dict:
        if not HAS_BILIBILI_API:
            raise RuntimeError(
                "Bilibili extraction requires 'bilibili-api-python'. "
                "Install with: pip install bilibili-api-python>=17.0"
            )

        v = bili_video.Video(bvid=resource_id)
        info = v.get_info()

        # Bilibili subtitle tracks are in the video info
        subtitles = info.get("subtitle", {}).get("list", []) if isinstance(info, dict) else []
        if not subtitles:
            # Fall back to audio transcription
            if HAS_TRANSCRIBER:
                if status_update:
                    status_update("transcribing", "该视频没有字幕，正在下载音频并语音转写，可能需要几分钟，请耐心等待...")
                video_url = f"https://www.bilibili.com/video/{resource_id}"
                logger.info(f"No subtitles for {resource_id}, falling back to audio transcription...")
                try:
                    result = transcribe_url(video_url, language="zh")
                    return {
                        "video_id": resource_id,
                        "language": result["language"],
                        "language_code": result["language"],
                        "snippets": result["snippets"],
                        "full_text": result["full_text"],
                        "snippet_count": result["snippet_count"],
                    }
                except Exception as e:
                    raise RuntimeError(
                        "该B站视频没有字幕，且语音转写失败。"
                        f"原因：{e}"
                    )
            raise RuntimeError(
                "该B站视频没有字幕轨道，无法提取知识概念。"
                "当前环境未配置语音转写引擎，请检查服务器部署。"
                f" (video: {resource_id})"
            )

        if lang_pref is None:
            lang_pref = ["zh-Hans", "zh-Hant", "zh-CN", "en"]

        # Try to find best matching subtitle language
        selected = None
        for pref in lang_pref:
            for sub in subtitles:
                sub_lang = sub.get("lan_doc", sub.get("lang", ""))
                if pref.lower() in sub_lang.lower():
                    selected = sub
                    break
            if selected:
                break

        if not selected:
            selected = subtitles[0]

        # Fetch subtitle JSON content
        sub_url = selected.get("subtitle_url", "")
        if not sub_url:
            raise RuntimeError(
                "该B站视频字幕数据异常，无法加载字幕内容。"
                f" (video: {resource_id})"
            )

        if sub_url.startswith("//"):
            sub_url = "https:" + sub_url

        with urllib.request.urlopen(sub_url, timeout=15) as resp:
            sub_data = json.loads(resp.read().decode("utf-8"))

        # Parse subtitle JSON (typical format: body is list of {from, to, content})
        snips, txt = [], ""
        for item in sub_data.get("body", []):
            start = item.get("from", 0)
            text = item.get("content", "")
            duration = item.get("to", start + 1) - start
            snips.append({"start": start, "text": text, "duration": duration})
            txt += text + " "

        return {
            "video_id": resource_id,
            "language": selected.get("lan_doc", "unknown"),
            "language_code": selected.get("lang", "unknown"),
            "snippets": snips,
            "full_text": txt.strip(),
            "snippet_count": len(snips),
        }

    def get_metadata(self, resource_id: str) -> dict:
        """Fetch Bilibili video metadata."""
        if not HAS_BILIBILI_API:
            return {"title": f"Bilibili Video {resource_id}", "resource_id": resource_id}

        v = bili_video.Video(bvid=resource_id)
        info = v.get_info()
        if isinstance(info, dict):
            return {
                "title": info.get("title", resource_id),
                "description": info.get("desc", ""),
                "duration": info.get("duration", 0),
                "thumbnail": info.get("pic", ""),
            }
        return {"title": resource_id}
