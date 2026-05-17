# InfoGraphic 模板 — 截图引擎集成指南

## 概述

两套 Infographic 模板，赛博盆景风格延续，零额外依赖。
小码A的 Playwright 截图引擎读取模板 → 替换占位符 → 截图输出。

## 模板文件

| 模板 | 尺寸 | 适用平台 | 路径 |
|:----|:----|:---------|:-----|
| `og.html` | 1200×630 | Twitter/Facebook OG 图 | `templates/infographic/og.html` |
| `long.html` | 1080×1920 | 小红书/Instagram 长图 | `templates/infographic/long.html` |

## 模板占位符说明

### 通用占位符（两个模板都支持）

| 占位符 | 类型 | 说明 | 示例值 |
|:------|:-----|:-----|:-------|
| `{{TITLE}}` | string | 信息图标题 | `"日语学习效率提升指南"` |
| `{{SUBTITLE}}` | string | 副标题（可空） | `"基于SM-2算法的科学记忆法解析"` |
| `{{CATEGORY}}` | string | 分类标签（默认 `INFOGRAPHIC`） | `"LANGUAGE"` |
| `{{COLOR_THEME}}` | string | 主题：`dusk`/`dawn`/`aurora`（默认 `dusk`） | `"aurora"` |
| `{{CONCEPTS_HTML}}` | string | 概念列表 → **渲染好的 HTML 片段** | 见下方格式 |
| `{{TAGS_HTML}}` | string | 关键词标签 → **渲染好的 HTML 片段** | `<span class="tag">...#tag</span>` |

### OG 模板独占

| 占位符 | 说明 |
|:------|:-----|
| `{{RELATIONS_SVG}}` | 可选的关系连线 SVG HTML（可空） |

### 长图模板独占

| 占位符 | 类型 | 说明 |
|:------|:-----|:------|
| `{{META_SOURCE}}` | string | 来源名称（默认 `yt2garden`） |
| `{{META_DATE}}` | string | 日期（可空） |
| `{{META_CONCEPT_COUNT}}` | string | 核心概念数量（如 `"5"`） |
| `{{STATS_HTML}}` | string | 统计摘要 HTML 片段 |
| `{{EXTRA_HTML}}` | string | 额外段落 HTML（可空） |

## CONCEPTS_HTML 格式

每个 concept 渲染为一个 `.concept-item`（OG）或 `.concept-card`（长图）。

### OG 模板（og.html）概念项格式

```html
<div class="concept-item">
  <div class="concept-badge">01</div>
  <div class="concept-body">
    <div class="concept-name">概念名称</div>
    <div class="concept-summary">一句话摘要，最多两行</div>
  </div>
</div>
```

### 长图模板（long.html）概念卡格式

```html
<div class="concept-card">
  <div class="concept-number">01</div>
  <div class="concept-content">
    <div class="concept-title">概念名称</div>
    <div class="concept-summary">概括段落...</div>
    <div class="concept-detail">详细说明...</div>
    <div class="concept-quote">&ldquo;引文内容&rdquo;</div>
    <div class="concept-relations">
      <span class="relation-tag">关联概念1</span>
      <span class="relation-tag">关联概念2</span>
    </div>
  </div>
</div>
```

## TAGS_HTML 格式

```html
<span class="tag">#keyword1</span>
<span class="tag">#keyword2</span>
<span class="tag">#keyword3</span>
```

长图使用 `tag-pill` class：
```html
<span class="tag-pill">#keyword1</span>
```

## STATS_HTML 格式（长图独占）

```html
<div class="stat-item">
  <div class="stat-number">5</div>
  <div class="stat-label">Core Concepts</div>
</div>
<div class="stat-item">
  <div class="stat-number">23</div>
  <div class="stat-label">Keywords</div>
</div>
<div class="stat-item">
  <div class="stat-number">12</div>
  <div class="stat-label">Relations</div>
</div>
```

## Playwright 截图流程（伪代码）

```python
import asyncio
from playwright.async_api import async_playwright

async def render_infographic(template_path, output_path, variables):
    # 1. 读取模板
    with open(template_path, 'r', encoding='utf-8') as f:
        html = f.read()

    # 2. 替换占位符
    for key, val in variables.items():
        html = html.replace(f'{{{{{key}}}}}', val)

    # 3. 截图渲染
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(
            viewport={"width": 1200, "height": 630}  # OG尺寸
            # 长图用 viewport={"width": 1080, "height": 1920}
        )
        await page.set_content(html, wait_until="networkidle")
        await page.screenshot(path=output_path, full_page=True)
        await browser.close()
```

## 主题切换

在 `data-theme` 属性上设置：
- `dusk`（默认）— 深紫暮色
- `dawn` — 暖白晨曦
- `aurora` — 深蓝极光

只需改变 `{{COLOR_THEME}}` 的值即可。
