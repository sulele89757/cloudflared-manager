# Cloudflared Manager

飞牛 NAS 上运行的 Cloudflare Tunnel 管理面板，已集成 `cloudflared` 服务：同一个 Compose 同时启动管理器与官方 cloudflared 容器，可直接替代旧的独立 cloudflared 项目。

## 部署

本仓库提供两种部署方式：

- `docker-compose.yml`：本地构建镜像，适合开发或没有 GHCR 访问需求的场景。
- `docker-compose.ghcr.yml`：直接使用 GHCR 官方镜像，适合 NAS 上部署。默认使用 `latest`，可通过 `.env` 中的 `CLOUDFLARED_MANAGER_IMAGE` 固定版本。

1. 复制 `.env.example` 为 `.env`，填写 `CF_API_TOKEN`、`PANEL_SETUP_TOKEN` 等变量。
2. 把项目的 `cloudflared/` 目录准备好（`config.yml` 和 `<TUNNEL_ID>.json`）；不需要在 `.env` 中填写任何目录路径。
3. 执行 `docker compose -f docker-compose.ghcr.yml up -d`（本地开发可用 `docker-compose.yml`）。
4. 首次打开 `http://<NAS_IP>:8066/setup`，输入 `.env` 里的 Setup Token 并设置管理员密码。

面板容器挂载 Docker socket，等价于宿主 root 级 Docker 权限；请只在可信的 NAS 环境内使用。

详细设计见 `docs/superpowers/specs/2026-12-15-integrated-cloudflared-service-design.md`，实施计划见 `docs/superpowers/plans/2026-12-15-integrated-cloudflared-service.md`。
