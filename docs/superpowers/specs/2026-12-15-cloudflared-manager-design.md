# Cloudflared Manager 设计文档

日期：2026-12-15  
项目目录：`D:\Code\_ai\cloudflard-manager`

## 1. 意图

做一个跑在飞牛 fnOS 上的轻量 Web 管理面板，用来管理本地 `config.yml` 模式的 Cloudflare Tunnel。用户在一个页面里完成：

- 登录面板；
- 查看当前所有 ingress 路由及其 DNS 状态；
- 新增、编辑、删除路由；
- 自动创建/修复/删除 Cloudflare DNS 记录；
- 自动修改 `config.yml`；
- 自动重建 cloudflared 容器；
- 每次操作前看到将执行的动作，操作后有日志和失败回滚。

它解决的具体痛点是：以前只在 `config.yml` 里加 hostname 不会自动建 DNS 记录，导致新增域名不通；手动补 DNS 和重启容器分散在几个地方，容易漏。

## 2. 目标 / 非目标 / 反目标

### 目标

- 单用户使用，首次打开页面自行设置登录密码。
- 首版只管理一条隧道：`fn-others`，隧道 UUID `1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7`。
- 首版只管 `685881.xyz` 这一个 Cloudflare Zone。
- 路由的增删改、DNS 记录的创建/修复/删除、config 写入、容器重建都从界面完成。
- 所有危险操作执行前有明确预览和确认。
- 配置修改前备份；失败时尽量回滚。
- 页面足够轻，能在 J1900 / 8GB 的机器上顺畅运行。

### 非目标

- 不支持 Cloudflare dashboard 远程托管隧道。
- 不支持多隧道、多账号、多 Zone 切换。
- 不配置 Cloudflare Access、WAF、规则、Page Rules。
- 不做复杂 originRequest（如 noTLSVerify、originServerName）编辑，留作后续。
- 不管理 upstream service 本身，只管它们暴露到外网的路由。
- 不保存明文密码或 API Token 到页面可见位置。

### 反目标（会让工具失败的情形）

- 改了 `config.yml` 却不重建容器，导致界面显示成功但实际未生效。
- 删除路由后 DNS 记录残留却对用户不可见。
- 误删通配符 DNS 或别的非管理域名。
- 面板自己暴露到公网而没有登录保护。

## 3. 约束

- 部署位置：飞牛 fnOS，路径按现有项目风格 `/vol1/1000/docker/cloudflared-manager/`。
- cloudflared 项目现有目录：`/vol1/1000/docker/other-services/`，里面有 `cloudflared/config.yml`、隧道 credentials JSON、`docker-compose.yml`。
- `config.yml` 是本地管理型隧道的 ingress 来源；必须保留最后的 catch-all `service: http_status:404`。
- 新增域名必须同时有：ingress 规则 + 指向 `<tunnel-uuid>.cfargotunnel.com` 的 proxied CNAME 记录。
- DNS 改用 Cloudflare API，不再依赖 `cert.pem` / `cloudflared tunnel route dns`。
- API Token 放在项目 `.env`：`CF_API_TOKEN`、`CF_ZONE_NAME=685881.xyz`。
- 面板容器需要挂载 Docker socket 才能重建 cloudflared。
- 用户要求中文界面。

## 4. 方案选择

### 4.1 部署形态

1. **NAS 上的容器（选用）**  
   直接挂载 cloudflared 项目目录和 Docker socket。能真正完成改文件、建 DNS、重建容器。缺点是面板容器有较高权限。
2. Windows 本地程序 + SSH 到 NAS  
   权限留在本地，但 SSH、密钥管理、失败回滚复杂，违背“一步完成”的目标。
3. Windows 本地程序只管本地文件副本  
   太简单，不同步 DNS 和容器，解决不了当前问题。

选择 1。

### 4.2 DNS 实现

1. Cloudflare API Token（选用）  
   能创建、修复、删除 DNS 记录；权限可限定到指定 Zone；不依赖 `cert.pem`。
2. `cert.pem` + `cloudflared tunnel route dns`  
   官方命令简单，但不能删除 DNS，且 `cert.pem` 是账号级凭据。
3. 两者都支持  
   灵活但首版复杂度高。

选择 1。API Token 只需 `Zone:Zone:Read` 与 `Zone:DNS:Edit`，范围限定 `685881.xyz`。

### 4.3 界面形态

1. 路由表格 + 编辑抽屉（选用）  
   一眼看全部状态和 DNS 状态，新增/编辑在右侧抽屉完成，不打断列表。
2. 三步向导  
   首次使用清楚，但批量管理和日常查看不方便。
3. 左列表 + 右配置预览 + 日志  
   排障透明，但布局复杂、窄屏拥挤。

选择 1。执行前预览和日志作为抽屉/底部折叠区补充。

### 4.4 新增/编辑抽屉

采用「标准版」：域名、内网地址、自动 DNS 同步、应用方式、执行前动作预览。首版不开放协议、originRequest、备注等高级字段。

实现决定：所谓「自动 DNS」和「应用方式」在首版不是用户可取消的开关，而是固定流程。界面上可以显示这两项作为说明/确认项，但不提供“不建 DNS”或“不重建”的保存路径。每次新增/编辑/删除都是同一个三步事务：`config.yml` + DNS + 重建 cloudflared。这样避免只改一半造成状态不一致。

## 5. 用户看到的界面

### 5.1 首次登录

- 页面 `/setup`：输入 `.env` 中的 `PANEL_SETUP_TOKEN` 和自己设置的管理员密码（一次）。
- Setup Token 是防抢注的一次性守卫；设置完成后该 token 不再用于登录，只用于确认首次设置者。
- 密码要求：至少 12 位；两次输入一致。
- 保存为 salted hash（PBKDF2-HMAC-SHA256）到项目数据目录，不保存明文。
- 登录使用 HttpOnly Cookie 会话。
- 未登录访问任何管理接口都 401。

### 5.2 主页面

顶部：

```text
Cloudflared Manager   隧道：fn-others   ● 容器运行中 / ○ 未确认   [新增路由] [重建服务]
```

顶部状态只表示 Docker 中 cloudflared 容器是否在运行，不宣称 Cloudflare 边缘隧道健康；首版 API Token 不包含账号/隧道读权限。

路由表格列：

- 域名
- 内网地址
- DNS 状态：`✓ Tunnel` / `✗ 缺失` / `! 内容不符` / `— 未使用`
- 操作：编辑 / 删除 / 修复 DNS

底部折叠区：

```text
执行日志
10:42 创建 DNS etf.685881.xyz
10:43 写入 config.yml（备份 config.yml.bak-20261215-104243）
10:43 重建 cloudflared 容器成功
```

### 5.3 新增/编辑抽屉

字段：

- 域名：完整 hostname，例如 `etf.685881.xyz`
- 内网地址：`http://host.docker.internal:18880`
- 自动 DNS：固定同步 CNAME（不可取消），界面显示将要同步的目标记录
- 应用方式：固定「保存并重建 cloudflared」，界面显示为说明而非可关闭选项

执行前预览：

```text
将执行：
1. config.yml 添加/更新 ingress 规则
2. Cloudflare DNS 创建或修复 CNAME etf.685881.xyz -> <uuid>.cfargotunnel.com（Proxied）
3. docker compose up -d --force-recreate cloudflared
```

按钮：`检查并执行`。检查失败时显示原因，不执行。

### 5.4 删除路由

- 删除路由同时调用 Cloudflare API 删除对应 DNS 记录。
- 删除前展示 diff 和 DNS 删除目标。
- 只允许删除面板管理的 hostname；若发现 DNS 记录不是指向本隧道 CNAME，则拒绝删除并提示手工确认。
- 删除后自动重建 cloudflared。

## 6. 后端设计

### 6.1 技术栈

- Python 3.12 + FastAPI + uvicorn。
- 前端：原生 HTML/CSS/JS，服务端静态托管，不引入构建链。
- 配置读写：优先使用保留注释的 YAML 库（ruamel.yaml）；若依赖不可用，需实现保注释的保守文本编辑。
- Cloudflare API：Python `httpx` 或标准库 `urllib`；首选 `httpx` 以便超时和错误处理。
- Docker 操作：通过 `docker` CLI + Docker socket，或 Python 直接访问 Unix socket API。具体由实现计划决定，但必须支持 `docker compose -f <cloudflared compose> up -d --force-recreate cloudflared`。

### 6.2 数据与文件

项目目录建议：

```text
cloudflared-manager/
  docker-compose.yml
  .env.example
  .env                 # 用户填写 CF_API_TOKEN
  app/
    main.py
    auth.py
    config_editor.py
    cloudflare_api.py
    docker_ctl.py
    audit.py
    templates/...
    static/...
  data/
    admin.json         # password hash, salt
    sessions.db 或 session state
    audit.log
```

管理 cloudflared 的目录由 `.env` 指定：

```env
CF_API_TOKEN=...
CF_ZONE_NAME=685881.xyz
PANEL_SETUP_TOKEN=换成一个随机长字符串
CLOUDFLARED_PROJECT_DIR=/vol1/1000/docker/other-services
CLOUDFLARED_COMPOSE_FILE=/vol1/1000/docker/other-services/docker-compose.yml
CLOUDFLARED_CONFIG_FILE=/vol1/1000/docker/other-services/cloudflared/config.yml
CLOUDFLARED_CONTAINER=other-tunnel
TUNNEL_ID=1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7
PORT=8066
```

### 6.3 API 端点（首版）

- `GET /api/session`：是否已登录
- `POST /api/setup`：首次设置密码
- `POST /api/login`
- `POST /api/logout`
- `GET /api/routes`：返回 ingress 路由 + DNS 状态 + tunnel 状态
- `POST /api/routes/check`：预览将执行的动作
- `POST /api/routes`：新增
- `PUT /api/routes/{hostname}`：编辑
- `DELETE /api/routes/{hostname}`：删除
- `POST /api/dns/fix/{hostname}`：仅修复 DNS
- `POST /api/service/restart`：仅重建 cloudflared
- `GET /api/audit`：最近操作日志

### 6.4 config.yml 编辑规则

- 只管理 `ingress:` 列表中的 hostname 规则。
- 保留最后的 catch-all 规则且永远放最后。
- hostname 唯一。
- 新增时插到 catch-all 之前。
- 编辑 hostname 时，旧 hostname 的规则被替换；DNS 同步以新 hostname 为准。
- 删除时只删匹配 hostname 的规则。
- 写入前备份原文件到 `data/backups/`。
- 写入后做结构校验：YAML 可解析、ingress 是列表、catch-all 存在且最后、hostname 不重复。
- 校验失败立即恢复备份。
- 对不认识的 ingress 字段（`path`、`originRequest`、非字符串 service、多个 hostname 等）原样保留，不显示在首版编辑界面里，但编辑/删除该 hostname 时必须完整保留其原始规则对象，不得静默丢弃。若无法安全保留，则拒绝编辑并提示手工处理。

### 6.5 DNS 同步规则

- Zone 通过 `CF_ZONE_NAME` 查询 zone id。
- 目标记录：
  - Type：`CNAME`
  - Name：hostname（去掉 zone 后缀）
  - Content：`<TUNNEL_ID>.cfargotunnel.com`
  - Proxied：`true`
  - TTL：`1`
- 创建前查询该 hostname 的 DNS 记录：
  - 若不存在 -> 创建。
  - 若存在且类型/内容/proxied 正确 -> 跳过。
  - 若存在但内容不符 -> 更新。
  - 若存在 A/AAAA 等非 CNAME 记录，或同一 hostname 有多条记录/冲突记录 -> 拒绝自动覆盖，提示人工确认（避免误删根域/通配/其他用途记录）。
- 删除路由时：
  - 若 DNS 记录目标是本隧道 CNAME -> 删除。
  - 否则拒绝自动删除并提示。
- 绝不通配修改 `*.685881.xyz` 或其他非精确 hostname。
- 编辑时如果 hostname 从 A 改成 B：预览中明确显示「删除 A 的 DNS + 创建/修复 B 的 DNS」，执行时一并完成；不能只留 B 而把 A 变成不可见残留。

### 6.6 操作事务与回滚

一次「新增/编辑/删除」可能有三步：DNS、config、容器重建。

推荐顺序：

1. 校验输入和当前状态；
2. 备份 config；
3. DNS 增/改（删除路由时先记下原记录，便于回滚）；
4. 写 config；
5. 校验 config；
6. 重建 cloudflared；
7. 记录审计日志。

失败回滚：

- 若 config 写失败：恢复备份，DNS 按操作类型回滚到旧状态；
- 若 DNS 失败：不写 config、不重建；
- 若容器重建失败：config 和 DNS 已更新，但页面显示「配置已写入，重建失败」，提供「重试重建」和「一键回滚到上一次备份」。

「一键回滚到上一次备份」的首版语义收敛为：

- 恢复上一次操作前保存的 `config.yml`；
- 对上一次操作中精确管理过的 DNS 记录做反向操作（创建过的删除，删除过的恢复，修改过的改回旧值）；
- 重建 cloudflared 容器，使 config 生效；
- 不回滚其它无关 DNS 记录，也不回滚“容器状态”这种运行时概念。

因此后端需要持久化一个轻量操作快照（operation journal），至少记录操作前 config 备份路径和 DNS 旧状态。API 中增加 `POST /api/rollback/last`。首版不要求真正的分布式事务，但每一步都要有明确状态和日志。

## 7. 安全

- 面板必须登录，首次设置密码。
- 首次设置必须提供 `.env` 中的 `PANEL_SETUP_TOKEN`，防止任何人通过公网抢先设置密码。
- 密码 PBKDF2 + salt 存储；不存明文。
- 会话 Cookie HttpOnly + SameSite=Lax。
- 所有写操作要求登录并二次确认。
- `.env` 中的 API Token 不通过任何 API 返回给前端。
- 页面不展示完整 Token；可显示「已配置 / 未配置」。
- Docker socket 只挂载给面板容器；说明其风险。
- 面板容器默认监听容器内 `0.0.0.0:8066`，宿主映射建议 `127.0.0.1:8066:8066`，公网访问走现有反代/隧道。

## 8. 测试与验收

- 单元测试：
  - ingress 增删改且 catch-all 保持最后；
  - hostname 重复校验；
  - DNS 状态判断（缺失/正确/内容不符/类型冲突）；
  - 删除时拒绝非本隧道记录。
- 集成测试（本地 mock Cloudflare API + mock Docker 命令）：
  - 新增路由三步都成功；
  - DNS 失败不写 config；
  - 写 config 失败会恢复备份；
  - 重建失败显示正确状态。
- 手工验收：
  - 在飞牛上新增 `test.685881.xyz` -> 本地服务；
  - Cloudflare DNS 自动出现 CNAME；
  - cloudflared 容器重建；
  - 外网访问成功；
  - 删除后 DNS 和 ingress 都清除，外网不可达。

## 9. 留给实现者的决定

- Docker 控制选择 CLI 还是 Unix socket HTTP API。
- YAML 编辑选择 ruamel.yaml 还是保守文本编辑。
- 会话存储选择 SQLite 还是签名 Cookie。
- 界面样式细节由实现者按简洁运维面板处理，不需要额外审批。

这些决定不得改变用户已确认的产品行为：登录、表格+抽屉、标准字段、API 管 DNS、config+DNS+重建一次完成。
