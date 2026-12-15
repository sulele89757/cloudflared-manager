# Cloudflared Manager 部署与验收

## 1. 准备 Cloudflare API Token

在 Cloudflare 创建 API Token，权限：

- `Zone:Zone:Read`
- `Zone:DNS:Edit`

范围限定到 `685881.xyz`。不需要 Cloudflare Tunnel:Edit，因为隧道仍由本地 `config.yml` 管理。

## 2. 准备 `.env`

在飞牛的项目目录：

```bash
cd /vol1/1000/docker/cloudflared-manager
cp .env.example .env
vi .env
```

至少确认：

```env
CF_API_TOKEN=你的Cloudflare API Token
CF_ZONE_NAME=685881.xyz
PANEL_SETUP_TOKEN=一个随机长字符串

CLOUDFLARED_PROJECT_DIR=/vol1/1000/docker/cloudflared-manager
CLOUDFLARED_COMPOSE_FILE=/vol1/1000/docker/cloudflared-manager/docker-compose.ghcr.yml
CLOUDFLARED_CONFIG_FILE=/vol1/1000/docker/cloudflared-manager/cloudflared/config.yml
CLOUDFLARED_CONTAINER=cloudflared
TUNNEL_ID=1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7
PORT=8066
```

项目目录会挂到容器内相同绝对路径，确保 compose 里的相对 bind mount 能按宿主路径解析。

## 3. 启动

```bash
docker compose -f docker-compose.ghcr.yml up -d
```

面板默认映射：

```text
127.0.0.1:8066:8066
```

如需从局域网访问，请把 `docker-compose.yml` 的端口映射改为：

```yaml
- "8066:8066"
```

更推荐放在反向代理之后，而不是直接暴露。

## 3.1 从旧 cloudflared 项目迁移

新项目已经包含 `cloudflared` 服务，目标是替代旧的 `other-tunnel`。迁移前先复制配置：

```bash
mkdir -p /vol1/1000/docker/cloudflared-manager/cloudflared
cp /vol1/1000/docker/other-services/cloudflared/config.yml /vol1/1000/docker/cloudflared-manager/cloudflared/config.yml
cp /vol1/1000/docker/other-services/cloudflared/1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7.json /vol1/1000/docker/cloudflared-manager/cloudflared/
```

务必先停旧容器，避免同一 tunnel UUID 被两个 connector 同时连接：

```bash
docker compose -f /vol1/1000/docker/other-services/docker-compose.yml down
```

然后再启动新项目：

```bash
docker compose -f docker-compose.ghcr.yml up -d
```

在面板顶部确认 cloudflared 容器状态为运行中；如果显示三方校验失败，按提示修正 `cloudflared/config.yml` 或 credentials JSON 后点“重新检测”。

## 4. 首次设置

打开：

```text
http://<NAS_IP>:8066/setup
```

输入 `.env` 里的 `PANEL_SETUP_TOKEN`，再设置管理员密码。之后使用：

```text
http://<NAS_IP>:8066/login
```

## 5. 新增路由验收

1. 登录面板，点「新增路由」。
2. 填写：
   - 域名：`test.685881.xyz`
   - 内网地址：`http://host.docker.internal:<你的测试端口>`
3. 抽屉里会显示固定三步：
   - 更新 `config.yml`
   - 创建/修复 DNS CNAME
   - 重建 cloudflared
4. 点「检查并执行」。
5. 验证 Cloudflare DNS 中出现：

```text
CNAME test -> 1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7.cfargotunnel.com
Proxied: 开
```

6. 验证 `cloudflared/config.yml` 的 catch-all 前出现新 ingress 规则。
7. 验证 `other-tunnel` 容器已重建。
8. 外网访问 `https://test.685881.xyz/` 成功。

## 6. 删除路由验收

1. 在表格中点测试路由的「删除」。
2. 确认对话框出现后点删除。
3. 验证：
   - `config.yml` 中规则消失；
   - Cloudflare DNS 中对应 CNAME 消失；
   - cloudflared 已重建；
   - 外网访问不再返回该服务。

## 7. 回滚验收

1. 做一次新增或删除。
2. 点顶部「回滚上一次」。
3. 验证：
   - `config.yml` 恢复到上一次操作前；
   - 精确管理过的 DNS 记录恢复；
   - cloudflared 已重建。

## 8. 安全提醒

- 面板挂载 Docker socket，等价于宿主 root 级 Docker 权限。
- API Token 和密码 hash 不通过网页返回。
- `.env` 不要提交到 Git。
- 生产使用请放在反向代理和 HTTPS 后。
