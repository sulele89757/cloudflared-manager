# Integrated Cloudflared Service Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 `cloudflared-manager` 从“管理外部 cloudflared 容器”升级为“一个项目同时运行并管理 cloudflared 服务”，替代原来的 `other-services/cloudflared`。

**Architecture:** 同一 Compose 中增加 `cloudflared` 服务，使用 Cloudflare 官方镜像读取本项目的 `./cloudflared/config.yml`；管理器仍用 FastAPI，通过本机 Docker socket 重建同项目的 `cloudflared` 容器。管理器启动时校验 `TUNNEL_ID`、credentials JSON 与 `config.yml` 三方一致，不一致时禁止所有隧道相关写操作。

**Tech Stack:** Python 3.12, FastAPI, ruamel.yaml, Docker Compose, Cloudflare 官方 `cloudflared` 镜像, 原生 HTML/CSS/JS, pytest。

**Spec:** `docs/superpowers/specs/2026-12-15-integrated-cloudflared-service-design.md`

## Global Constraints

- 项目目录：`D:\Code\_ai\cloudflard-manager`。
- 目标部署路径：`/vol1/1000/docker/cloudflared-manager`。
- Tunnel ID：`1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7`。
- Zone：`685881.xyz`。
- cloudflared 容器名固定为 `cloudflared`。
- cloudflared 配置路径：`./cloudflared/config.yml`。
- credentials 路径：`./cloudflared/<TUNNEL_ID>.json`。
- manager 内 credentials 路径由 `CLOUDFLARED_CONFIG_FILE.parent / f"{TUNNEL_ID}.json"` 推导，不新增 Settings 字段。
- manager 容器内配置路径：与宿主项目绝对路径相同；Compose 必须把项目目录挂到相同路径。
- 三方必须一致：`.env:TUNNEL_ID`、credentials JSON 的 `TunnelID`、`config.yml` 的 `tunnel` 与 `credentials-file`。
- 校验失败时允许：setup、login、logout、`/api/session`、状态读取、`/api/status/recheck`。
- 校验失败时禁止：路由新增/编辑/删除、DNS 修复、服务重建、回滚。
- 不通过网页上传 credentials 文件。
- 不使用 `cert.pem`，DNS 仍通过 Cloudflare API。
- 通配、根域、跨 Zone、A/AAAA、多条冲突 DNS 记录一律拒绝。

## Review Focus

- `TUNNEL_ID`、credentials、`config.yml` 三方不一致：必须阻止所有隧道写操作，避免 DNS 指向 A 隧道而 cloudflared 连接 B 隧道；测试在 Task 1 和 Task 2。
- credentials 缺失或 ID 不匹配：不得自动生成 config，UI 必须显示清晰阻塞原因；测试在 Task 1。
- 写操作边界：setup/login/session/recheck 必须始终可用，route/DNS/restart/rollback 必须被阻挡；测试在 Task 2。
- Compose 相对路径解析：manager 容器必须看到与宿主相同的项目绝对路径，否则重建 cloudflared 时挂载路径会错；测试在 Task 4。
- 迁移时双 connector 风险：部署文档必须要求先停旧 `other-tunnel` 再启动新项目；文档文本测试在 Task 5。

---

### Task 1: 隧道状态校验与配置初始化

**Files:**
- Create: `app/tunnel_state.py`
- Create: `tests/test_tunnel_state.py`

**Interfaces:**
- Consumes: `Settings`（Task 1 of previous plan）、`app.config_editor` 的 YAML round-trip 能力思路。
- Produces:
  - `TunnelStatus(ready: bool, reason: str, tunnel_id: str, config_exists: bool, credentials_exists: bool)`
  - `load_tunnel_status(config_path: Path, credentials_path: Path, tunnel_id: str) -> TunnelStatus`
  - `ensure_config(config_path: Path, credentials_path: Path, tunnel_id: str) -> TunnelStatus`
  - `TUNNEL_CONFIG_TEMPLATE` 常量。

- [ ] **Step 1: 写失败测试：三方一致才 ready**

```python
def test_status_ready_when_all_ids_match(tmp_path, write_credentials, write_config):
    credentials_path = write_credentials("1187d18f-...")
    config_path = write_config("1187d18f-...", "/etc/cloudflared/1187d18f-....json")
    status = load_tunnel_status(config_path, credentials_path, "1187d18f-...")
    assert status.ready is True
```

- [ ] **Step 2: 写失败测试：config 指向别的 tunnel 时阻塞**

```python
def test_status_blocks_when_config_tunnel_mismatch(tmp_path, write_credentials, write_config):
    credentials_path = write_credentials("1187d18f-...")
    config_path = write_config("other-uuid", "/etc/cloudflared/1187d18f-....json")
    status = load_tunnel_status(config_path, credentials_path, "1187d18f-...")
    assert status.ready is False
    assert "tunnel" in status.reason.lower()
```

- [ ] **Step 3: 写失败测试：credentials 缺失时不生成 config**

```python
def test_ensure_config_does_not_create_without_credentials(tmp_path):
    config_path = tmp_path / "config.yml"
    credentials_path = tmp_path / "1187d18f-....json"
    status = ensure_config(config_path, credentials_path, "1187d18f-...")
    assert config_path.exists() is False
    assert status.ready is False
```

- [ ] **Step 4: 写失败测试：credentials 有效时生成最小模板**

```python
def test_ensure_config_creates_minimal_template(tmp_path, write_credentials):
    credentials_path = write_credentials("1187d18f-...")
    config_path = tmp_path / "config.yml"
    status = ensure_config(config_path, credentials_path, "1187d18f-...")
    text = config_path.read_text(encoding="utf-8")
    assert "tunnel: 1187d18f-..." in text
    assert "credentials-file: /etc/cloudflared/1187d18f-....json" in text
    assert "- service: http_status:404" in text
    assert status.ready is True
```

- [ ] **Step 5: 运行测试确认失败**

Run: `python -m pytest tests/test_tunnel_state.py -v`  
Expected: FAIL，`app.tunnel_state` 不存在。

- [ ] **Step 6: 实现 `app/tunnel_state.py`**

解析 credentials JSON 的 `TunnelID`；解析 config 的 `tunnel` 与 `credentials-file`；`ensure_config` 只在 credentials 有效时写模板；所有失败返回 `ready=False` 和中文原因。

- [ ] **Step 7: 运行测试确认通过**

Run: `python -m pytest tests/test_tunnel_state.py -v`  
Expected: PASS。

- [ ] **Step 8: 提交**

```bash
git add app/tunnel_state.py tests/test_tunnel_state.py
git commit -m "add tunnel state validation"
```

---

### Task 2: API 接入隧道状态与写操作门禁

**Files:**
- Modify: `app/main.py`
- Create: `tests/test_tunnel_status_api.py`

**Interfaces:**
- Consumes: `TunnelStatus`, `load_tunnel_status`, `ensure_config`（Task 1）。
- Produces:
  - `POST /api/status/recheck`：刷新状态，始终允许；
  - `GET /api/tunnel/status`：返回状态，始终允许；
  - `require_ready` 依赖：状态不 ready 时对写操作返回 409；
  - create_app 参数不变，但内部持有一个可变 `TunnelStatus` 状态对象。

- [ ] **Step 1: 写失败测试：recheck 始终允许**

```python
def test_recheck_allowed_when_tunnel_not_ready(app_with_bad_tunnel):
    with TestClient(app_with_bad_tunnel) as client:
        setup(client)
        response = client.post("/api/status/recheck")
    assert response.status_code == 200
    assert response.json()["ready"] is False
```

- [ ] **Step 2: 写失败测试：状态不 ready 时新增路由被拒绝**

```python
def test_add_route_blocked_when_tunnel_not_ready(app_with_bad_tunnel):
    with TestClient(app_with_bad_tunnel) as client:
        setup(client)
        response = client.post("/api/routes", json={
            "hostname": "add.685881.xyz",
            "service": "http://host.docker.internal:1",
        })
    assert response.status_code == 409
    assert "tunnel" in response.json()["detail"].lower()
```

- [ ] **Step 3: 写失败测试：login/setup/session 在阻塞状态仍可用**

```python
def test_auth_endpoints_allowed_when_tunnel_not_ready(app_with_bad_tunnel):
    with TestClient(app_with_bad_tunnel) as client:
        assert client.get("/api/session").status_code == 200
        assert client.post("/api/setup", json={
            "setup_token": "setup-token",
            "password": "long-password",
            "password_confirm": "long-password",
        }).status_code == 200
        assert client.post("/api/login", json={"password": "long-password"}).status_code == 200
```

- [ ] **Step 4: 运行测试确认失败**

Run: `python -m pytest tests/test_tunnel_status_api.py -v`  
Expected: FAIL，端点/依赖不存在。

- [ ] **Step 5: 实现 API 状态与门禁**

在 `create_app` 中：`ensure_config(...)` 得到初始状态；`require_ready` 检查当前状态；把 `require_ready` 加到 route add/update/delete、dns fix、restart、rollback 端点；新增两个状态端点；所有错误返回中文 detail。

- [ ] **Step 6: 运行测试确认通过**

Run: `python -m pytest tests/test_tunnel_status_api.py -v`  
Expected: PASS。

- [ ] **Step 7: 提交**

```bash
git add app/main.py tests/test_tunnel_status_api.py
git commit -m "add tunnel status API and write guard"
```

---

### Task 3: UI 显示阻塞状态并禁用危险操作

**Files:**
- Modify: `app/templates/index.html`
- Modify: `app/static/app.js`
- Modify: `tests/test_ui.py`

**Interfaces:**
- Consumes: `GET /api/tunnel/status`, `POST /api/status/recheck`（Task 2）。
- Produces: 顶部阻塞横幅、重新检测按钮、写操作按钮禁用状态。

- [ ] **Step 1: 写失败测试：首页包含阻塞横幅容器和重新检测按钮**

```python
def test_index_has_tunnel_status_banner(tmp_path):
    # existing test helper create_app(...)
    response = client.get("/")
    assert 'id="tunnel-status-banner"' in response.text
    assert 'id="recheck-tunnel"' in response.text
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_ui.py::test_index_has_tunnel_status_banner -v`  
Expected: FAIL，元素不存在。

- [ ] **Step 3: 实现 UI**

在首页顶部加入 `<div id="tunnel-status-banner" hidden>`；加入“重新检测”按钮；JS 在加载路由前先读取 tunnel status，未 ready 时显示原因并禁用新增、编辑、删除、修复 DNS、重建服务、回滚按钮；点重新检测后刷新状态与路由。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_ui.py -v`  
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add app/templates/index.html app/static/app.js tests/test_ui.py
git commit -m "show tunnel status in UI"
```

---

### Task 4: Compose 加入 cloudflared 服务

**Files:**
- Modify: `docker-compose.yml`
- Modify: `docker-compose.ghcr.yml`
- Modify: `.env.example`
- Create: `tests/test_integrated_compose.py`

**Interfaces:**
- Consumes: 设计文档中的服务名、容器名、挂载路径。
- Produces: 两个 compose 都包含 `cloudflared-manager` 与 `cloudflared` 服务。

- [ ] **Step 1: 写失败测试：GHCR compose 包含两个服务**

```python
def test_ghcr_compose_has_manager_and_cloudflared():
    data = YAML(typ="safe").load(Path("docker-compose.ghcr.yml").read_text(encoding="utf-8"))
    assert "cloudflared-manager" in data["services"]
    assert "cloudflared" in data["services"]
    assert data["services"]["cloudflared"]["container_name"] == "cloudflared"
```

- [ ] **Step 2: 写失败测试：本地 compose 也包含两个服务**

```python
def test_local_compose_has_manager_and_cloudflared():
    data = YAML(typ="safe").load(Path("docker-compose.yml").read_text(encoding="utf-8"))
    assert "cloudflared-manager" in data["services"]
    assert "cloudflared" in data["services"]
```

- [ ] **Step 3: 写失败测试：项目目录挂到相同路径**

```python
def test_manager_mounts_project_dir_at_same_path():
    text = Path("docker-compose.ghcr.yml").read_text(encoding="utf-8")
    assert "${CLOUDFLARED_PROJECT_DIR}:${CLOUDFLARED_PROJECT_DIR}:rw" in text
```

- [ ] **Step 4: 运行测试确认失败**

Run: `python -m pytest tests/test_integrated_compose.py -v`  
Expected: FAIL。

- [ ] **Step 5: 实现 Compose 变更**

两个 compose 都加入 cloudflared 服务；cloudflared 服务 `depends_on` manager 的 `service_healthy`，确保 manager 先完成 config 初始化；manager 环境改为本项目路径；`.env.example` 更新 `CLOUDFLARED_PROJECT_DIR`、compose/config 路径、`CLOUDFLARED_CONTAINER=cloudflared`；cloudflared 服务用 `./cloudflared:/etc/cloudflared:ro` 和 `host.docker.internal:host-gateway`。

- [ ] **Step 6: 运行测试与 compose 校验**

Run: `python -m pytest tests/test_integrated_compose.py -v && docker compose -f docker-compose.yml config && docker compose -f docker-compose.ghcr.yml config`  
Expected: PASS。

- [ ] **Step 7: 提交**

```bash
git add docker-compose.yml docker-compose.ghcr.yml .env.example tests/test_integrated_compose.py
git commit -m "integrate cloudflared service into compose"
```

---

### Task 5: 迁移文档与整体验收

**Files:**
- Modify: `docs/DEPLOY.md`
- Modify: `README.md`
- Create: `tests/test_migration_doc.py`

**Interfaces:**
- Consumes: 全部任务。
- Produces: 用户可执行的迁移与验收步骤。

- [ ] **Step 1: 写失败测试：迁移文档要求停旧服务**

```python
def test_migration_doc_requires_stopping_old_tunnel():
    text = Path("docs/DEPLOY.md").read_text(encoding="utf-8")
    assert "other-tunnel" in text
    assert "down" in text
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_migration_doc.py -v`  
Expected: FAIL。

- [ ] **Step 3: 更新文档**

`docs/DEPLOY.md` 增加“从旧 cloudflared 迁移”章节：复制 config 与 credentials、设置 `.env`、停旧服务、启动新项目、验证。README 简述“项目已包含 cloudflared 服务”。

- [ ] **Step 4: 运行全套测试**

Run: `python -m pytest -v`  
Expected: ALL PASS。

- [ ] **Step 5: 构建镜像**

Run: `docker compose -f docker-compose.ghcr.yml build`  
Expected: BUILD_OK。

- [ ] **Step 6: 提交**

```bash
git add docs/DEPLOY.md README.md tests/test_migration_doc.py
git commit -m "document integrated cloudflared migration"
```
