# Distill 知萃 — 项目任务板 (Phase 1.5)

> 新增输出格式：长文模式 + 思维导图
> 架构决策：一次提取，多格式渲染。DeepSeek调用是瓶颈，渲染是瞬间的。

## 已完成
- [x] 数字花园 HTML (garden_html)
- [x] Infographic 截图引擎 + 模板
- [x] 输出格式插件系统 (BaseOutputFormat)
- [x] 前端异步轮询修复 (Garden not found bug)

## P0 — 新增格式

### 小码A (DWiopL) — 后端

1. **`formats/article_html.py`** — 长文模式
   - 继承 BaseOutputFormat，`@register_format`
   - 把 concepts 按视频时间线 / 逻辑顺序串成一篇连贯文章
   - 结构：标题→导语→概念（含引文）→概念→...→总结
   - 输出干净 HTML（CSS 由文森特提供）
   
2. **`formats/mindmap_html.py`** — 思维导图
   - 用 markmap CDN (`https://unpkg.com/markmap-autoloader`)
   - concepts → Markdown 列表结构 → markmap 自动渲染
   - 支持交互展开/折叠
   
3. **`process_url()` 多格式生成** — 顺序调用所有已注册 format 的 render()
   - 每种格式保存到 outputs/ 目录 (`garden_{vid}.html`, `article_{vid}.html`, `mindmap_{vid}.html`)
   - 状态返回里包含所有已生成格式的 URL

4. **API 格式端点** — `GET /api/format/{video_id}/{format_name}` 返回指定格式 HTML

### 团团 — 前端

1. **格式切换 tab** — 花园 / 长文 / 思维导图 / Infographic 四个 tab
   - 当前激活高亮，点击切换 iframe 显示
   - 历史记录里也显示每个视频可用的格式

2. **长文阅读体验** — iframe 内长文的排版（字距、行距、留白、引文样式）
   
3. **思维导图容器** — 思维导图 iframe 自适应宽高

### 文森特 (wst) — 视觉

1. **长文模式 CSS 模板** — 阅读排版专用样式
   - 正文大字号 (18-20px)、舒适行距 (1.8)、宽栏留白
   - 引文区域视觉区分（左竖线 + 浅底色）
   - 标题层级清晰、概念间距舒适

2. **思维导图容器样式** — 主题色覆盖 markmap 默认配色，对齐赛博盆景体系

3. **品牌一致性检查** — 花园/长文/思维导图/Infographic 四者视觉统一

### 莉香 (BKBvjH) — 同步

- 同步项目进度到 shared-memory
- 新格式对用户价值的简短分析

## 架构
```
提交 URL → DeepSeek 提取概念 → 顺序渲染所有格式：
  ├── garden_{vid}.html   (数字花园)
  ├── article_{vid}.html   (长文模式) ← H
  ├── mindmap_{vid}.html   (思维导图) ← H
  └── (后续格式...)
前端 tab 切换 → iframe 加载不同格式 HTML（零等待，已预生成）
```
