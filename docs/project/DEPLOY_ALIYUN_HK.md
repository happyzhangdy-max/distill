# 部署方案：阿里云香港轻量服务器

> 决策日期：2026-05-16
> 之哥拍板：一台阿里云香港轻量服务器，国内外均可访问，无需备案

## 服务器配置

| 项目 | 规格 |
|------|------|
| **机型** | 阿里云 轻量应用服务器（香港节点） |
| **配置** | 2核 1G / 2核 2G（看预算） |
| **带宽** | 30Mbps（轻量标配） |
| **价格** | ≈ ¥30/月 |
| **系统** | Ubuntu 22.04 LTS |
| **域名** | 可绑定，走 Cloudflare DNS 加速 |

## 部署架构

```
用户 → Cloudflare DNS → 阿里云香港
                          ├── Nginx (反向代理 + 静态文件)
                          │   ├── /  → index.html (前端SPA)
                          │   ├── /api/* → uvicorn (FastAPI 后端)
                          │   └── /garden/* → 静态花园HTML
                          ├── FastAPI (uvicorn, systemd服务)
                          │   ├── POST /api/extract → DeepSeek API
                          │   ├── GET /api/garden/{id} → 返回花园HTML
                          │   └── ...
                          ├── Playwright (截图引擎, 按需调用)
                          └── outputs/ → 生成的花园文件
```

## 部署步骤

### 一键部署（推荐）

在新服务器上运行：

```bash
# 以普通用户（有 sudo 权限）登录后
bash <(curl -sL https://raw.githubusercontent.com/happyzhangdy-max/infogarden/main/scripts/deploy_aliyun_hk.sh)
```

部署脚本 `scripts/deploy_aliyun_hk.sh` 自动完成：
1. 系统初始化（Docker + Nginx + Git）
2. 克隆项目代码
3. Docker 构建并启动
4. Nginx 反向代理配置
5. SSL 证书（可选，需先配置域名）

### 手动部署（如脚本失败）

```bash
# 1. SSH 登录服务器
ssh root@你的服务器IP

# 2. 安装 Docker
curl -fsSL https://get.docker.com | bash
sudo systemctl enable --now docker

# 3. 克隆项目
git clone https://github.com/happyzhangdy-max/infogarden.git /opt/infogarden
cd /opt/infogarden/backend

# 4. 配置环境变量
cp .env.example .env
vim .env  # 填入 DEEPSEEK_API_KEY

# 5. 构建并启动
docker compose build --pull
docker compose up -d

# 6. 配置 Nginx
sudo apt-get install -y nginx
# 参考 scripts/deploy_aliyun_hk.sh 中的 Nginx 配置

# 7. 验证服务
curl http://localhost:8767/api
```

### 更新部署

```bash
cd /opt/infogarden
git pull origin main
cd backend
docker compose build --pull
docker compose up -d
```

### 日常运维

```bash
docker compose logs -f        # 查看实时日志
docker compose down           # 停止服务
docker compose up -d          # 启动服务
docker compose restart         # 重启服务
```

## 优势

- ✅ 国内直连：香港节点延迟低（30-60ms）
- ✅ 海外直连：香港国际带宽充足
- ✅ 无需备案：香港服务器免备案
- ✅ 一台搞定：前端静态文件 + API 后端 + Playwright 截图引擎
- ✅ 成本极低：¥30/月，起步完全够用

## 扩容路径

- 有用户量后 → 升级配置（¥68/月 → 2核4G）
- 国内用户暴增 → 加国内节点做双线部署
- 海外用户暴增 → 加 Vercel 边缘函数
