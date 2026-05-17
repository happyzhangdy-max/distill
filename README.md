# Distill 知萃 — 视频信息提炼项目

> 把视频/播客/任何内容里的知识提炼出来，变成可消费、可交互的格式。
> 由 DeepSeek AI 驱动概念提取与知识图谱生成。

## 项目结构

```
infogarden/
├── backend/
│   ├── main.py              # FastAPI 服务器 (API endpoints)
│   ├── extractor.py          # 核心引擎 (来源识别/字幕获取/概念提取/渲染)
│   ├── template.html         # 数字花园 HTML 模板
│   ├── requirements.txt      # Python 依赖
│   └── .env                  # DeepSeek API key (不提交)
├── frontend/
│   └── index.html            # 前端交互页面 (单页应用)
├── outputs/                  # 生成的花园文件存放处
└── docs/
    └── ...                   # 文档
```

## 技术栈

| 层 | 选型 | 原因 |
|----|------|------|
| 后端框架 | FastAPI | 异步支持好，WebSocket方便，扩展性强 |
| AI引擎 | DeepSeek V4 Flash | 成本极低 (~$0.003/视频)，效果够用 |
| 字幕 | youtube-transcript-api | 稳定，多语言支持 |
| 花园渲染 | HTML + vis-network | 交互式知识图谱 + 概念卡片 |

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/` | 前端页面 |
| POST | `/api/extract` | 提交视频URL，返回提炼结果 |
| GET | `/api/garden/{video_id}` | 获取生成的数字花园HTML |
| GET | `/api/meta/{video_id}` | 获取元数据JSON |
| GET | `/api/history` | 历史记录 |

## 本地运行

```bash
cd backend
pip install -r requirements.txt
# 确保 .env 里有 DEEPSEEK_API_KEY
python main.py
# → http://localhost:8000
```

## 关键指标

- **成本**: ~$0.003 / 视频 (DeepSeek API)
- **速度**: ~30秒 / 视频 (含API调用)
- **概念数**: 自动提取 8-25 个核心概念
- **当前限制**: 仅支持 YouTube (后续扩展)
