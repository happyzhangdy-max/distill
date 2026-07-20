# ADR: 独立的知萃深度导读中心

- 日期：2026-07-20
- 状态：已采用

## 背景

知萃需要承载可持续更新的主题型新手讲义。这类内容与“将信息萃取并重组为可再次使用的知识”的产品主题一致，但不应与主站业务页、个人知识影库或后端发布流程耦合。

## 决策

1. 新建 `frontend/learn/` 作为独立导读中心。
2. 每个主题使用 `frontend/learn/<topic>/` 独立目录，入口统一为 `index.html`。
3. 首个主题为 `frontend/learn/ai-agent/`，公开地址为 `https://知萃.com/learn/ai-agent/`。
4. `知萃.com/learn/*` 在 Caddy 中直接服务，不跳转到英文域名；`distillai.online/learn/*` 保留为兼容入口。
5. 发布时只同步 `frontend/learn/` 到生产机 `/home/ubuntu/frontend/learn/`，不执行整站同步，不重启后端。
6. 公开导读不放在 `/docs/`，因该路径已受 Basic Auth 保护。
7. 生成封面等媒体资产部署到服务器，但按仓库规则不提交到 Git。

## 结果

- 新主题可以独立编辑、验证与发布。
- 导读页不依赖数据库、构建工具或后端容器。
- 微信等对外渠道优先展示中文品牌域名。
- 后续更新需同时保持页面内 canonical / Open Graph 地址与公开路径一致。
