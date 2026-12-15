# Cloudflared Manager

飞牛 NAS 上运行的 Cloudflare Tunnel 管理面板。

## 部署

1. 复制 `.env.example` 为 `.env`，填写 `CF_API_TOKEN`、`PANEL_SETUP_TOKEN` 等变量。
2. 确认 `.env` 中的 cloudflared 路径指向飞牛上的实际项目目录。
3. 执行 `docker compose up -d --build`。
4. 首次打开 `http://<NAS_IP>:8066/setup`，输入 `.env` 里的 Setup Token 并设置管理员密码。

面板容器挂载 Docker socket，等价于宿主 root 级 Docker 权限；请只在可信的 NAS 环境内使用。

详细设计见 `docs/superpowers/specs/2026-12-15-cloudflared-manager-design.md`，实施计划见 `docs/superpowers/plans/2026-12-15-cloudflared-manager.md`。
