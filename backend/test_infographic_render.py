"""Quick test: render infographic template with sample data, write to file."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from formats.infographic_html import InfoGraphicHTMLFormat

fmt = InfoGraphicHTMLFormat()

concepts = [
    {"name": "SM-2算法", "summary": "基于间隔重复的科学记忆算法，动态调整复习间隔"},
    {"name": "Anki连点", "summary": "每日完成复习后自动累加，形成正向反馈闭环"},
    {"name": "被动输入", "summary": "听力和阅读的沉浸式学习，积累语感与词汇量"},
    {"name": "主动输出", "summary": "口语和写作的刻意练习，检验知识掌握程度"},
    {"name": "语块学习", "summary": "以短语为单位而非孤立的单词，更快达到流利度"},
    {"name": "多模态输入", "summary": "视频、音频、文本多渠道结合，全方位强化记忆"},
]

html = fmt.render(
    concepts=concepts,
    relations=[],
    metadata={"title": "日语学习效率提升指南", "source": "youtube"},
    transcript={"source": "YouTube"},
)

out = os.path.join(os.path.dirname(__file__), "..", "outputs", "test_infographic.html")
with open(out, "w", encoding="utf-8") as f:
    f.write(html)
print(f"Written to {os.path.abspath(out)}")
print(f"File size: {len(html.encode('utf-8'))} bytes")

# Check for unresolved placeholders
import re
unresolved = re.findall(r'\{\{[A-Z_]+\}\}', html)
if unresolved:
    print(f"WARNING: Unresolved placeholders: {unresolved}")
else:
    print("OK: No unresolved placeholders")
