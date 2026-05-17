#!/usr/bin/env bash
# =============================================================================
# Distill — 阿里云香港轻量服务器一键部署脚本
# 目标：Ubuntu 22.04 LTS，Docker Compose 方式部署
# =============================================================================
set -euo pipefail

# ─── 颜色输出 ───────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'
NC='\033[0m'
log_info()  { echo -e "${CYAN}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}    $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}   $*"; }

# ─── 配置（按需修改） ────────────────────────────────────────────────────────
REPO_URL="https://github.com/happyzhangdy-max/infogarden.git"
BRANCH="main"
APP_DIR="/opt/infogarden"
DOMAIN=""                          # 例如 "garden.example.com"
SSL_EMAIL=""                       # 如需 HTTPS 设置邮箱

# ─── 阶段 1: 系统初始化 ──────────────────────────────────────────────────────
phase1() {
    echo ""
    log_info "═══════════════════════════════════════════════════"
    log_info "  阶段 1/5 — 系统初始化"
    log_info "═══════════════════════════════════════════════════"

    # 更新系统
    sudo apt-get update && sudo apt-get upgrade -y
    log_ok "系统已更新"

    # 安装 Docker
    if ! command -v docker &>/dev/null; then
        curl -fsSL https://get.docker.com | sudo bash
        sudo systemctl enable --now docker
        log_ok "Docker 已安装"
    else
        log_ok "Docker 已存在（跳过）"
    fi

    # 安装 Docker Compose v2 插件
    if ! docker compose version &>/dev/null; then
        sudo apt-get install -y docker-compose-plugin
        log_ok "Docker Compose 已安装"
    else
        log_ok "Docker Compose 已存在（跳过）"
    fi

    # 安装 Nginx（反向代理）
    if ! command -v nginx &>/dev/null; then
        sudo apt-get install -y nginx
        sudo systemctl enable --now nginx
        log_ok "Nginx 已安装"
    else
        log_ok "Nginx 已存在（跳过）"
    fi

    # 安装 git
    if ! command -v git &>/dev/null; then
        sudo apt-get install -y git
        log_ok "Git 已安装"
    else
        log_ok "Git 已存在（跳过）"
    fi
}

# ─── 阶段 2: 克隆项目 ────────────────────────────────────────────────────────
phase2() {
    echo ""
    log_info "═══════════════════════════════════════════════════"
    log_info "  阶段 2/5 — 克隆项目代码"
    log_info "═══════════════════════════════════════════════════"

    if [ -d "$APP_DIR" ]; then
        log_info "项目目录已存在，拉取最新代码..."
        cd "$APP_DIR"
        sudo -u "$(whoami)" git pull origin "$BRANCH"
    else
        sudo mkdir -p "$APP_DIR"
        sudo chown "$(whoami):$(whoami)" "$APP_DIR"
        git clone -b "$BRANCH" "$REPO_URL" "$APP_DIR"
        log_ok "项目已克隆到 $APP_DIR"
    fi

    # 创建 .env 文件（如果不存在）
    if [ ! -f "$APP_DIR/backend/.env" ]; then
        log_warn "请编辑 $APP_DIR/backend/.env 填入 DEEPSEEK_API_KEY"
        cat > "$APP_DIR/backend/.env" <<-EOF
DEEPSEEK_API_KEY=sk-your-deepseek-api-key-here
PORT=8767
EOF
    fi
}

# ─── 阶段 3: Docker 构建 ─────────────────────────────────────────────────────
phase3() {
    echo ""
    log_info "═══════════════════════════════════════════════════"
    log_info "  阶段 3/5 — Docker 构建与启动"
    log_info "═══════════════════════════════════════════════════"

    cd "$APP_DIR/backend"
    docker compose build --pull
    log_ok "Docker 镜像构建完成"

    docker compose up -d
    log_ok "容器已启动"

    # 等待健康检查
    log_info "等待服务就绪..."
    for i in $(seq 1 15); do
        if curl -sf http://localhost:8767/api >/dev/null 2>&1; then
            log_ok "API 服务已就绪 (http://localhost:8767)"
            break
        fi
        if [ "$i" -eq 15 ]; then
            log_warn "健康检查超时，请手动检查: docker compose logs"
        fi
        sleep 2
    done
}

# ─── 阶段 4: 配置 Nginx ─────────────────────────────────────────────────────
phase4() {
    echo ""
    log_info "═══════════════════════════════════════════════════"
    log_info "  阶段 4/5 — Nginx 反向代理配置"
    log_info "═══════════════════════════════════════════════════"

    local nginx_conf="/etc/nginx/sites-available/infogarden"
    local server_name="_"
    if [ -n "$DOMAIN" ]; then
        server_name="$DOMAIN"
    fi

    sudo tee "$nginx_conf" > /dev/null <<NGINX
server {
    listen 80;
    listen [::]:80;
    server_name ${server_name};

    client_max_body_size 10M;

    # 前端 + API 反向代理
    location / {
        proxy_pass http://127.0.0.1:8767;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }

    # 花园输出缓存（1小时）
    location /api/garden/ {
        proxy_pass http://127.0.0.1:8767;
        proxy_cache_valid 200 1h;
        add_header Cache-Control "public, max-age=3600";
    }
}
NGINX

    sudo ln -sf "$nginx_conf" /etc/nginx/sites-enabled/
    sudo rm -f /etc/nginx/sites-enabled/default

    if sudo nginx -t; then
        sudo systemctl reload nginx
        log_ok "Nginx 配置已生效"
    else
        log_err "Nginx 配置测试失败，请检查 $nginx_conf"
        exit 1
    fi
}

# ─── 阶段 5: SSL 证书（可选） ────────────────────────────────────────────────
phase5() {
    echo ""
    log_info "═══════════════════════════════════════════════════"
    log_info "  阶段 5/5 — SSL 证书（可选）"
    log_info "═══════════════════════════════════════════════════"

    if [ -n "$DOMAIN" ] && [ -n "$SSL_EMAIL" ]; then
        if ! command -v certbot &>/dev/null; then
            sudo apt-get install -y certbot python3-certbot-nginx
        fi
        sudo certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos -m "$SSL_EMAIL"
        log_ok "SSL 证书已配置（自动续期）"
    else
        log_info "跳过 SSL 配置（如需 HTTPS：设置 DOMAIN 和 SSL_EMAIL 后重新运行）"
    fi
}

# ─── 主流程 ──────────────────────────────────────────────────────────────────
main() {
    echo ""
    echo -e "${CYAN}╔══════════════════════════════════════════════════╗${NC}"
    echo -e "${CYAN}║        Distill · 阿里云香港一键部署          ║${NC}"
    echo -e "${CYAN}╚══════════════════════════════════════════════════╝${NC}"
    echo "  仓库: $REPO_URL"
    echo "  目录: $APP_DIR"
    echo "  域名: ${DOMAIN:-(未配置)}"
    echo ""

    if [ "$EUID" -eq 0 ]; then
        log_warn "不建议以 root 直接运行，推荐用有 sudo 权限的普通用户"
    fi

    phase1
    phase2
    phase3
    phase4
    phase5

    echo ""
    log_ok "═══════════════════════════════════════════════════"
    log_ok "  部署完成！"
    log_ok "  服务地址: http://${DOMAIN:-服务器IP}:80"
    log_ok "  API 文档: http://${DOMAIN:-服务器IP}:80/api"
    log_ok "═══════════════════════════════════════════════════"
    echo ""
    echo "  常用命令:"
    echo "    docker compose logs -f    查看日志"
    echo "    docker compose down       停止服务"
    echo "    docker compose pull       更新镜像"
    echo "    docker compose up -d      重启服务"
    echo ""
}

main "$@"
