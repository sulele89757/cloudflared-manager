# 集成 cloudflared 服务设计

日期：2026-12-15  
项目目录：`D:\Code\_ai\cloudflard-manager`  
状态：待用户确认

## 1. 意图

把当前只做「管理面板」的项目升级为一套完整替代方案：一个项目同时包含 Cloudflare Tunnel 服务和 Web 管理界面。用户在飞牛上只维护这一个项目，不再单独维护原来的 `other-services/cloudflared`。

用户在一个页面里完成：

- 设置管理员密码并登录；
- 查看当前 ingress 路由及 DNS 状态；
- 新增、编辑、删除路由；
- 自动创建/修复/删除 Cloudflare DNS 记录；
- 自动改写本项目内的 `config.yml`；
- 自动重建本项目内的 cloudflared 服务；
- 查看操作日志并回滚上一次操作。

## 2. 目标 / 非目标 / 反目标

### 目标

- 一个 Compose 项目包含两个服务：`cloudflared-manager` 与 `cloudflared`。
- `cloudflared-manager` 使用本项目 GHCR 镜像，默认 `latest`，可由 tag 固定版本。
- `cloudflared` 使用 Cloudflare 官方镜像，配置来自本项目目录。
- 管理面板管理的目标容器是本项目内的 `cloudflared`，不再是外部 `other-tunnel`。
- 迁移完成后，旧的 `other-services/cloudflared` 容器可以停止并删除。
- DNS 仍由 Cloudflare API 管理，不依赖 `cert.pem` / `cloudflared tunnel route dns`。
- 保留现有安全与事务设计：精确 hostname 校验、冲突拒绝、备份、回滚、审计日志。

### 非目标

- 不做单容器双进程。
- 不把 cloudflared 二进制打进 manager 镜像。
- 不通过网页上传隧道 credentials 文件。
- 不支持多隧道、多 Zone、多账号。
- 不支持 dashboard 远端托管隧道。
- 不配置 Access、WAF、Page Rules。

### 反目标

- 用户仍需分别维护旧 cloudflared 和新 manager —— 这不是“取代原来的”。
- 面板改了配置但 cloudflared 没重建 —— 会形成半状态。
- 误用通配符或跨 Zone 域名 —— 会污染 DNS。
- 把云隧道 credentials 暴露到 UI 或日志。

## 3. 方案选择

### 3.1 方案 A：同一 Compose，两个容器（选用）

```text
docker-compose.ghcr.yml
  services:
    cloudflared-manager   # 本项目 GHCR 镜像
    cloudflared           # Cloudflare 官方镜像，读取本项目 ./cloudflared/config.yml
```

优点：

- cloudflared 与管理器边界清楚，各自使用官方/专用镜像；
- 配置与 credentials 都放在一个项目目录里；
- 迁移路径清晰：复制旧 `cloudflared/` 目录到新项目即可；
- 保留现有 Docker 控制方式，管理器通过 `docker.sock` 重建同项目的 cloudflared 服务。

缺点：

- 仍需要挂 `docker.sock`；
- 严格说是一个项目两个容器，不是单容器。

### 3.2 方案 B：单容器双进程

把 cloudflared 二进制和 supervisor/s6 装进 manager 镜像。

优点：真正单容器。  
缺点：进程管理复杂、日志混杂、cloudflared 升级与 manager 镜像绑死、配置更新需要子进程信号控制。不选。

### 3.3 方案 C：只把配置纳入项目，服务仍在外部 Compose

优点：改动最小。  
缺点：不是用户说的“取代原来的”，不选。

## 4. 架构

### 4.1 Compose 服务

`docker-compose.ghcr.yml` 与 `docker-compose.yml` 都包含：

- `cloudflared-manager`
  - image：`${CLOUDFLARED_MANAGER_IMAGE:-ghcr.io/sulele89757/cloudflared-manager:latest}`（GHCR 文件）
  - 本地文件仍用 `build: .`
  - `restart: unless-stopped`
  - `user: "0:0"`
  - `env_file: .env`
  - 端口：`127.0.0.1:8066:8066`
  - mounts：
    - `./data:/app/data`
    - 项目目录自身挂到宿主相同绝对路径（供 Docker Compose 解析相对路径和 manager 调用）
    - `/var/run/docker.sock:/var/run/docker.sock`
  - environment：
    - `CLOUDFLARED_PROJECT_DIR=<项目绝对路径>`
    - `CLOUDFLARED_COMPOSE_FILE=<项目绝对路径>/docker-compose.ghcr.yml`（或与当前使用的 compose 一致）
    - `CLOUDFLARED_CONFIG_FILE=<项目绝对路径>/cloudflared/config.yml`
    - `CLOUDFLARED_CONTAINER=cloudflared`
    - `TUNNEL_ID=<uuid>`

- `cloudflared`
  - image：`cloudflare/cloudflared:latest`，建议固定版本以便复现
  - `container_name: cloudflared`（固定名称，供 `docker inspect` 与 UI 状态使用）
  - `restart: unless-stopped`
  - `command: tunnel --no-autoupdate --config /etc/cloudflared/config.yml run`
  - mounts：
    - `./cloudflared:/etc/cloudflared:ro`
  - `extra_hosts`：
    - `host.docker.internal:host-gateway`
  - 不发布端口。

### 4.2 项目目录

```text
cloudflared-manager/
  docker-compose.yml
  docker-compose.ghcr.yml
  .env
  cloudflared/
    config.yml
    <TUNNEL_UUID>.json
  data/
    admin.json
    session_secret
    audit.log
    backups/
    journal/
```

`cloudflared/config.yml` 与 credentials 文件由用户从旧项目复制过来，或者首次按 UI 提示放置。网页不负责上传 credentials，避免泄露。

### 4.3 Manager 行为变化

- `CLOUDFLARED_CONTAINER` 默认值从 `other-tunnel` 改为 `cloudflared`。
- `CLOUDFLARED_CONFIG_FILE` 指向本项目 `./cloudflared/config.yml`。
- `DockerController.recreate()` 仍执行 `docker compose -f <compose> up -d --force-recreate cloudflared`，但 compose 文件与项目目录都是当前项目自身。
- 顶部状态显示本项目的 `cloudflared` 容器状态，不显示远端隧道健康。
- 启动时检查：
  - `cloudflared/config.yml` 是否存在；
  - credentials JSON 是否存在；
  - `TUNNEL_ID` 与 credentials 中 ID 是否一致；
  - `config.yml` 中的 `tunnel` 是否等于 `TUNNEL_ID`；
  - `config.yml` 中的 `credentials-file` 是否指向 `/etc/cloudflared/<TUNNEL_ID>.json`；
  - 任一不一致时在 UI 显示明确阻塞原因，禁止隧道相关写操作。

`TUNNEL_ID`、credentials JSON、`config.yml` 三者必须全部一致。仅凭 `.env` 的 `TUNNEL_ID` 不够；如果复制来的 config 指向别的隧道，必须阻止写操作，避免 DNS 指向 A 隧道而 cloudflared 连到 B 隧道。

校验失败时：

- 登录、登出、首次设置、读取状态、重新检测始终允许；
- 路由新增/编辑/删除、DNS 修复、服务重建、回滚全部禁用；
- UI 顶部显示阻塞原因，并提示修正 `cloudflared/` 下的文件或 `.env` 后点“重新检测”。

### 4.4 config.yml 初始化规则

如果 `cloudflared/config.yml` 不存在，且 credentials JSON 存在并且其中 `TunnelID` 等于 `.env` 的 `TUNNEL_ID`，manager 启动时自动生成最小模板：

```yaml
tunnel: <TUNNEL_ID>
credentials-file: /etc/cloudflared/<TUNNEL_ID>.json
protocol: quic
ingress:
  - service: http_status:404
```

如果 credentials 缺失或 ID 不一致，不生成 config，UI 显示阻塞原因。cloudflared 容器此时可能反复重启，用户补齐文件后通过 UI 的“重新检测”恢复。

### 4.5 DNS 规则

不变：

- API Token：`Zone:Zone:Read` + `Zone:DNS:Edit`
- 记录：精确 hostname 的 `CNAME -> <TUNNEL_ID>.cfargotunnel.com`
- `proxied=true`
- 拒绝 wildcard、root、跨 Zone、A/AAAA、多条冲突记录。

## 5. 迁移流程

1. 在新项目创建 `cloudflared/` 目录。
2. 从旧项目复制：
   - `cloudflared/config.yml`
   - `cloudflared/<TUNNEL_UUID>.json`
3. 在 `.env` 中设置同一个 `TUNNEL_ID`。
4. 停止旧容器：
   ```bash
   docker compose -f /vol1/1000/docker/other-services/docker-compose.yml down
   ```
   或至少停 `other-tunnel`，避免同一隧道双 connector。
5. 启动新项目：
   ```bash
   docker compose -f docker-compose.ghcr.yml up -d
   ```
6. 在 UI 中确认：
   - 容器状态为运行中；
   - 路由列表正常；
   - DNS 状态为 `ok`。
7. 验证任意已有域名访问正常。

旧 cloudflared 容器不建议长期与新容器同时运行。

## 6. 验证

- Compose 校验：
  - `docker compose -f docker-compose.yml config`
  - `docker compose -f docker-compose.ghcr.yml config`
- 单元测试：
  - compose 包含 manager 与 cloudflared 两个服务；
  - manager 默认 container 为 `cloudflared`；
  - config 初始化模板含 tunnel、credentials-file 与 catch-all；
  - credentials 缺失时 UI/API 报告阻塞原因；
  - 事务仍通过 DNS + config + recreate 三步。
- 集成手工验收：
  - 新项目独立启动后，旧项目停止也能访问域名；
  - UI 新增域名后 DNS 与 ingress 都更新，cloudflared 自动重建；
  - 删除域名后 DNS 与 ingress 都删除；
  - 回滚恢复上一次状态。

## 7. 风险与回退

- 风险：同一 tunnel UUID 同时被旧项目和新项目连接，会导致请求进入旧 connector 或连接抖动。
- 回退：停新项目，恢复旧项目启动；DNS 不需要改，因为仍指向同一 tunnel UUID。
- 风险：credentials 权限不足导致 cloudflared 无法启动。
- 回退：确保 credentials 文件对容器运行用户可读，或在 cloudflared 服务中使用 `user: "0:0"`。

## 8. 留给实现者的决定

- cloudflared 镜像 tag 是否固定具体版本。
- 项目目录挂载为相同宿主路径的实现细节。
- credentials 权限处理：chown 到 65532 或 cloudflared 使用 root 用户。
- 是否把本地构建 compose 也同步加入 cloudflared 服务。

这些决定不得改变用户已确认的产品行为：新项目必须替代旧 cloudflared，一个 Compose 同时管理服务与管理器。
