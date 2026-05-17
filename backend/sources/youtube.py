"""
YouTube source plugin — transcript via yt-dlp (auto-captions + audio fallback).
"""
import json
import os
import re
import subprocess
import tempfile
from urllib.parse import parse_qs, urlparse

from .base import BaseSource, register_source

# Optional: Playwright fallback for sign-in blocked videos
try:
    from playwright_youtube import get_subtitles, download_subtitle
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

# Optional: transcriber fallback for videos without subtitles
try:
    from transcriber import transcribe_url
    HAS_TRANSCRIBER = True
except ImportError:
    HAS_TRANSCRIBER = False

# yt-dlp common args
_COOKIES_FILE = "/app/cookies.txt"
_YTDLP_BASE = ["yt-dlp", "--cookies", _COOKIES_FILE, "--remote-components", "ejs:github", "--js-runtimes", "node"]


@register_source
class YouTubeSource(BaseSource):
    name = "youtube"

    URL_PATTERNS = {
        "hosts": {"youtu.be", "www.youtu.be", "youtube.com", "www.youtube.com", "m.youtube.com"},
    }

    @classmethod
    def match_url(cls, url: str) -> str | None:
        p = urlparse(url)
        if p.hostname in ("youtu.be", "www.youtu.be"):
            vid = p.path.lstrip("/")
            vid = vid.split("/")[0].split("?")[0]
            return vid if vid else None
        if p.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com"):
            vid = parse_qs(p.query).get("v", [None])[0]
            if vid:
                return vid
            if p.path.startswith("/shorts/"):
                vid = p.path.split("/shorts/")[-1].split("/")[0].split("?")[0]
                return vid if vid else None
        return None

    def fetch_transcript(self, video_id: str, lang_pref: list[str] | None = None,
                         status_update: callable = None) -> dict:
        """Fetch auto-captions via yt-dlp; fall back to audio transcription."""
        if lang_pref is None:
            lang_pref = ["zh", "en", "ja"]

        # Build subtitle language codes from preference
        sub_langs = set()
        for lang in lang_pref:
            sub_langs.add(lang)
            # Add common variants (yt-dlp uses exact codes like "en-US")
            if lang == "zh":
                sub_langs.add("zh-Hans")
                sub_langs.add("zh-Hant")
                sub_langs.add("zh-TW")
            if lang == "en":
                sub_langs.add("en-US")
                sub_langs.add("en-GB")
        sub_langs_str = ",".join(sub_langs)

        # Try downloading auto-captions via yt-dlp
        with tempfile.TemporaryDirectory(prefix="yt_subs_") as tmpdir:
            out_template = os.path.join(tmpdir, "%(id)s.%(ext)s")
            cmd = _YTDLP_BASE + [
                "--write-auto-subs", "--sub-langs", sub_langs_str,
                "--skip-download", "-o", out_template,
                f"https://youtu.be/{video_id}",
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

            # Check for bot/sign-in errors
            stderr_lower = result.stderr.lower()
            if "sign in" in stderr_lower or "bot" in stderr_lower:
                # Fall back to Playwright (full browser) to bypass IP restrictions
                if HAS_PLAYWRIGHT:
                    if status_update:
                        status_update("extracting", "正在通过浏览器获取视频信息...")
                    logger.info("yt-dlp blocked, falling back to Playwright for %s", video_id)
                    subs = get_subtitles(f"https://youtu.be/{video_id}")
                    if subs:
                        # Download and parse the first matching subtitle (VTT format)
                        for sub in subs:
                            content = download_subtitle(sub["url"], fmt="vtt")
                            if content:
                                lang_code = sub["languageCode"]
                                snips, txt = self._parse_vtt_content(content)
                                return {
                                    "video_id": video_id,
                                    "language": sub.get("name", lang_code),
                                    "language_code": lang_code,
                                    "snippets": snips,
                                    "full_text": txt.strip(),
                                    "snippet_count": len(snips),
                                }
                            # Try JSON format as fallback
                            content = download_subtitle(sub["url"], fmt="json3")
                            if content:
                                lang_code = sub["languageCode"]
                                snips, txt = self._parse_json3_content(content)
                                return {
                                    "video_id": video_id,
                                    "language": sub.get("name", lang_code),
                                    "language_code": lang_code,
                                    "snippets": snips,
                                    "full_text": txt.strip(),
                                    "snippet_count": len(snips),
                                }
                    logger.warning("Playwright fallback also failed for %s", video_id)
                else:
                    raise RuntimeError(
                        "该YouTube视频需要登录验证，服务器 IP 被 YouTube 限制访问。"
                        "请尝试：1) 使用其他视频 2) 联系管理员添加 cookies 支持"
                    )

            # Check which subtitle files were downloaded
            sub_files = []
            for f in os.listdir(tmpdir):
                if f.endswith((".vtt", ".srt", ".ttml", ".ass")):
                    sub_files.append(os.path.join(tmpdir, f))

            if sub_files:
                # Parse the first available subtitle file
                sub_path = sub_files[0]
                # Try to extract language code from filename (e.g. video.en.vtt)
                fname = os.path.basename(sub_path)
                lang_code = fname.split(".")[-2] if len(fname.split(".")) >= 2 else "en"
                format_name = fname.split(".")[-1]

                snips, txt = [], ""
                if format_name == "vtt":
                    snips, txt = self._parse_vtt(sub_path)
                elif format_name == "srt":
                    snips, txt = self._parse_srt(sub_path)
                else:
                    snips, txt = self._parse_vtt(sub_path)  # try vtt parser

                return {
                    "video_id": video_id,
                    "language": lang_code,
                    "language_code": lang_code,
                    "snippets": snips,
                    "full_text": txt.strip(),
                    "snippet_count": len(snips),
                }

        # No subtitles available → fall back to audio transcription
        if HAS_TRANSCRIBER:
            if status_update:
                status_update("transcribing", "该视频没有字幕，正在下载音频并语音转写，可能需要几分钟，请耐心等待...")
            try:
                result = transcribe_url(f"https://youtu.be/{video_id}", language="en")
                return {
                    "video_id": video_id,
                    "language": result["language"],
                    "language_code": result["language"],
                    "snippets": result["snippets"],
                    "full_text": result["full_text"],
                    "snippet_count": result["snippet_count"],
                }
            except Exception as e:
                raise RuntimeError(
                    "该YouTube视频没有字幕，且语音转写失败。"
                    f"原因：{e}"
                )

        raise RuntimeError(
            "该YouTube视频没有可用字幕（CC），无法提取知识概念。"
            "当前环境未配置语音转写引擎。"
            f" (video: {video_id})"
        )

    def _parse_vtt(self, path: str) -> tuple[list, str]:
        """Parse WebVTT subtitle file into snippets."""
        import re
        snips, txt = [], ""
        current_start = None
        current_text = ""
        time_pat = re.compile(r"(\d{2}:\d{2}:\d{2}\.\d{3})")
        # Strip VTT internal tags like <c>, <00:00:19.039>, [Music], etc.
        tag_pat = re.compile(r"<[^>]+>|\[.*?\]")

        def flush():
            """Save accumulated snippet."""
            nonlocal current_text, current_start, txt
            if current_start is not None and current_text.strip():
                snips.append({
                    "start": current_start,
                    "text": current_text.strip(),
                    "duration": None,
                })
                txt += current_text.strip() + " "
            current_start = None
            current_text = ""

        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                # Match timestamp line like "00:00:01.500 --> 00:00:04.000"
                if "-->" in line:
                    flush()  # flush previous block
                    m = time_pat.search(line)
                    if m:
                        parts = m.group(1).split(":")
                        secs = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
                        current_start = secs
                elif line and not line.startswith("WEBVTT") and not line.startswith("NOTE"):
                    clean_line = tag_pat.sub("", line).strip()
                    if clean_line:
                        current_text += " " + clean_line
                else:
                    # Empty line between subtitle blocks
                    if current_text.strip():
                        flush()
            # Flush last entry
            flush()
        return snips, txt

    def _parse_srt(self, path: str) -> tuple[list, str]:
        """Parse SRT subtitle file into snippets."""
        snips, txt = [], ""
        current_start = None
        current_text = ""

        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if "-->" in line:
                    import re
                    m = re.search(r"(\d{2}:\d{2}:\d{2},\d{3})", line)
                    if m:
                        parts = m.group(1).replace(",", ".").split(":")
                        secs = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
                        current_start = secs
                        current_text = ""
                elif line.isdigit():
                    continue
                elif line:
                    current_text += " " + line
                elif current_start is not None and current_text.strip():
                    snips.append({"start": current_start, "text": current_text.strip()})
                    txt += current_text.strip() + " "
                    current_start = None
                    current_text = ""
            if current_start is not None and current_text.strip():
                snips.append({"start": current_start, "text": current_text.strip()})
                txt += current_text.strip() + " "
        return snips, txt

    def _parse_vtt_content(self, content: str) -> tuple[list, str]:
        """Parse WebVTT subtitle content string (from timedtext API)."""
        import re
        snips, txt = [], ""
        current_start = None
        current_text = ""
        time_pat = re.compile(r"(\d{2}:\d{2}:\d{2}\.\d{3})")
        tag_pat = re.compile(r"<[^>]+>|\[.*?\]")

        def flush():
            nonlocal current_text, current_start, txt
            if current_start is not None and current_text.strip():
                snips.append({"start": current_start, "text": current_text.strip()})
                txt += current_text.strip() + " "
            current_start = None
            current_text = ""

        for line in content.splitlines():
            line = line.strip()
            if "-->" in line:
                flush()
                m = time_pat.search(line)
                if m:
                    parts = m.group(1).split(":")
                    secs = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
                    current_start = secs
            elif line and not line.startswith("WEBVTT") and not line.startswith("NOTE"):
                clean = tag_pat.sub("", line).strip()
                if clean:
                    current_text += " " + clean
            else:
                if current_text.strip():
                    flush()
        flush()
        return snips, txt

    def _parse_json3_content(self, content: str) -> tuple[list, str]:
        """Parse YouTube timedtext JSON3 format subtitle content."""
        import json
        snips, txt = [], ""
        try:
            data = json.loads(content)
            events = data.get("events", [])
            for ev in events:
                segs = ev.get("segs", [])
                text = "".join(s.get("utf8", "") for s in segs)
                t_start = ev.get("tStartMs", 0) / 1000.0
                if text.strip():
                    snips.append({"start": t_start, "text": text.strip()})
                    txt += text.strip() + " "
        except (json.JSONDecodeError, KeyError):
            pass
        return snips, txt

    def get_metadata(self, video_id: str) -> dict:
        """Fetch YouTube video metadata via yt-dlp."""
        cmd = _YTDLP_BASE + [
            "--print", "%(title)s||%(channel)s||%(duration)s||%(description)s",
            f"https://youtu.be/{video_id}",
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            if result.returncode == 0:
                parts = result.stdout.strip().split("||")
                return {
                    "title": parts[0] if len(parts) > 0 else f"YouTube Video {video_id}",
                    "channel": parts[1] if len(parts) > 1 else "",
                    "duration": parts[2] if len(parts) > 2 else "",
                    "description": parts[3] if len(parts) > 3 else "",
                }
        except Exception:
            pass
        return {"title": f"YouTube Video {video_id}", "video_id": video_id}
