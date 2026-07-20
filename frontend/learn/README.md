# 知萃深度导读

这个目录是知萃主站中独立维护的深度导读中心。

## 线上路径

- 导读中心：`https://知萃.com/learn/`
- AI Agent 讲义：`https://知萃.com/learn/ai-agent/`
- 英文域名 `distillai.online` 保留为兼容入口，对外展示优先使用 `知萃.com`。

## 目录约定

```text
learn/
├── index.html
├── README.md
└── ai-agent/
    ├── index.html
    └── ai-agent-cover.png  # 部署素材，不提交到 Git
```

每个新专题使用一个独立子目录，样式、脚本和图片尽量保存在该目录中，避免与知萃主站相互影响。

## 更新方式

1. 编辑对应专题目录中的 `index.html`。
2. 如封面有更新，替换同目录图片并保持文件名不变。
3. 只同步 `frontend/learn/` 到服务器 `/home/ubuntu/frontend/learn/`。
4. 这些页面不依赖后端、数据库或构建工具，通常不需要重启容器。

请勿把公开导读放到 `/docs/`，该路径在生产站上受 Basic Auth 保护。

封面图属于内容素材，按项目规则不提交生成媒体；生产服务器会保留已发布封面。
