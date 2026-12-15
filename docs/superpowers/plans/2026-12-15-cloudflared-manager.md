# Cloudflared Manager Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 `D:\Code\_ai\cloudflard-manager` 实现一个跑在飞牛 NAS 上的轻量 Web 面板，通过界面完成 Cloudflare Tunnel 登录、路由增删改、Cloudflare DNS 同步、`config.yml` 修改和 cloudflared 容器重建。

**Architecture:** 单容器 Python FastAPI 应用，静态 HTML/CSS/JS 前端由同一服务托管。后端通过 ruamel.yaml 保守修改 cloudflared 的 `config.yml`，通过 Cloudflare API 精确管理 CNAME 记录，通过 Docker CLI 操作 cloudflared 容器。每次写操作先生成计划、展示动作、执行并记录操作快照，支持回滚上一次操作。

**Tech Stack:** Python 3.12, FastAPI, uvicorn, ruamel.yaml, httpx, pytest, 原生 HTML/CSS/JS, Docker Compose。

**Spec:** `docs/superpowers/specs/2026-12-15-cloudflared-manager-design.md`

## Global Constraints

- 项目目录：`D:\Code\_ai\cloudflard-manager`。
- 首版只管理一条隧道：`fn-others`，Tunnel ID `1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7`。
- 首版只管一个 Zone：`685881.xyz`。
- 用户要求中文界面。
- DNS 用 Cloudflare API，不用 `cert.pem`，不用 `cloudflared tunnel route dns`。
- API Token 只放在 `.env`：`CF_API_TOKEN`、`CF_ZONE_NAME=685881.xyz`、`PANEL_SETUP_TOKEN`。
- 目标 DNS 记录固定为 `CNAME -> <TUNNEL_ID>.cfargotunnel.com`，`proxied=true`，`ttl=1`。
- `config.yml` 的 catch-all `- service: http_status:404` 必须永远存在且最后。
- 新增/编辑/删除都是固定三步事务：`config.yml` + DNS + 重建容器；不提供只做一步的保存选项。
- 面板必须登录；首次设置密码必须提供 `.env` 里的 `PANEL_SETUP_TOKEN`。
- 不保存明文密码或 API Token 到页面可见位置。
- 每次修改前备份 config；每次写操作记录 operation journal，支持回滚上一次操作。
- 目标机器 J1900 / 8GB；不引入 Node 构建链。

## Review Focus

- 非 CNAME 或多条冲突 DNS 记录：必须拒绝自动覆盖，不能劫持已有解析；测试在 Task 4。
- 编辑 hostname 从 A 改为 B：必须迁移 DNS（删除 A、创建/修复 B），不能留下不可见残留；测试在 Task 6。
- 现有 ingress 中带 `path`、`originRequest`、多 hostname 等未知字段：必须原样保留，不能静默丢弃；测试在 Task 3。
- 首次访问抢注：没有 `PANEL_SETUP_TOKEN` 不能设置管理员密码；测试在 Task 2 和 Task 7。
- 容器重建失败：必须显示“配置已写入，重建失败”，并能重试或回滚；测试在 Task 5 和 Task 6。

---

### Task 1: 项目骨架与配置加载

**Files:**
- Create: `pyproject.toml`
- Create: `requirements.txt`
- Create: `.env.example`
- Create: `app/__init__.py`
- Create: `app/config.py`
- Create: `tests/test_config.py`
- Create: `README.md`

**Interfaces:**
- Consumes: 无。
- Produces: `Settings` dataclass 和 `load_settings(env_file: Path | None = None) -> Settings`；字段包括 `cf_api_token`, `cf_zone_name`, `panel_setup_token`, `cloudflared_project_dir`, `cloudflared_compose_file`, `cloudflared_config_file`, `cloudflared_container`, `tunnel_id`, `port`, `data_dir`。

- [ ] **Step 1: 写失败测试：环境变量映射**

```python
def test_load_settings_maps_env(monkeypatch, tmp_path):
    monkeypatch.setenv("CF_API_TOKEN", "token")
    monkeypatch.setenv("CF_ZONE_NAME", "685881.xyz")
    monkeypatch.setenv("PANEL_SETUP_TOKEN", "setup")
    monkeypatch.setenv("TUNNEL_ID", "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7")
    settings = load_settings(tmp_path / ".env")
    assert settings.cf_api_token == "token"
    assert settings.cf_zone_name == "685881.xyz"
    assert settings.panel_setup_token == "setup"
    assert settings.tunnel_id == "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7"
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/test_config.py::test_load_settings_maps_env -v`  
Expected: FAIL，`load_settings` 不存在。

- [ ] **Step 3: 实现 `load_settings` 和 `Settings`**

使用 `python-dotenv` 读取 `.env`，用 dataclass 返回强类型配置。默认值：端口 `8066`，data_dir 为项目目录下 `data/`；cloudflared 路径默认值按设计文档。缺少 `CF_API_TOKEN` 或 `PANEL_SETUP_TOKEN` 时抛出 `ConfigError`。

`requirements.txt` 固定包含：`fastapi`、`uvicorn[standard]`、`python-dotenv`、`ruamel.yaml`、`httpx`、`pytest`。

- [ ] **Step 4: 运行测试，确认通过**

Run: `pytest tests/test_config.py -v`  
Expected: PASS。

- [ ] **Step 5: 初始化仓库并提交**

```bash
git init
git add pyproject.toml requirements.txt .env.example app tests README.md
git commit -m "scaffold cloudflared manager"
```

---

### Task 2: 登录密码与 Setup Token

**Files:**
- Create: `app/auth.py`
- Create: `tests/test_auth.py`

**Interfaces:**
- Consumes: `Settings`（Task 1）。
- Produces:
  - `hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]`
  - `verify_password(password: str, stored_hash: str, salt_hex: str) -> bool`
  - `is_setup_complete(data_dir: Path) -> bool`
  - `complete_setup(data_dir: Path, setup_token: str, expected_token: str, password: str) -> None`
  - `SessionManager(secret: str)`，含 `issue(username: str) -> str` 与 `verify(cookie: str) -> str | None`。

- [ ] **Step 1: 写失败测试：Setup Token 必须先验证**

```python
def test_complete_setup_rejects_wrong_token(tmp_path):
    with pytest.raises(SetupTokenError):
        complete_setup(tmp_path, "wrong", "expected", "long-password")
```

- [ ] **Step 2: 写失败测试：密码 hash 可验证且不含明文**

```python
def test_password_hash_roundtrip():
    stored, salt = hash_password("long-password")
    assert "long-password" not in stored
    assert verify_password("long-password", stored, salt)
    assert not verify_password("bad", stored, salt)
```

- [ ] **Step 3: 运行测试，确认失败**

Run: `pytest tests/test_auth.py -v`  
Expected: FAIL，函数不存在。

- [ ] **Step 4: 实现密码哈希、Setup Token 校验、签名会话**

密码用 PBKDF2-HMAC-SHA256，至少 200000 次迭代；salt 随机 16 字节。会话用 HMAC 签名的 `username.expiry` cookie，secret 从 `data/session_secret` 读取或首次生成。

- [ ] **Step 5: 运行测试，确认通过**

Run: `pytest tests/test_auth.py -v`  
Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add app/auth.py tests/test_auth.py
git commit -m "add setup token and password auth"
```

---

### Task 3: config.yml 解析与保守编辑

**Files:**
- Create: `app/config_editor.py`
- Create: `tests/test_config_editor.py`

**Interfaces:**
- Consumes: 无。
- Produces:
  - `Route(hostname: str, service: str, raw: dict)`，其中 `raw` 保留未知字段。
  - `parse_routes(text: str) -> list[Route]`
  - `upsert_route(text: str, route: Route) -> str`
  - `delete_route(text: str, hostname: str) -> str`
  - `validate_config_text(text: str) -> None`

- [ ] **Step 1: 写失败测试：catch-all 永远最后**

```python
def test_upsert_keeps_catch_all_last(sample_config):
    result = upsert_route(sample_config, Route("wb.685881.xyz", "http://host.docker.internal:7864", {}))
    lines = [line.strip() for line in result.splitlines() if line.strip()]
    assert lines[-2:] == ["- service: http_status:404"]
```

- [ ] **Step 2: 写失败测试：未知字段原样保留**

```python
def test_upsert_preserves_unknown_fields_on_edited_route(sample_config_with_path):
    result = delete_route(sample_config_with_path, "old.685881.xyz")
    assert "path:" in result
    assert "originRequest:" in result
```

- [ ] **Step 3: 写失败测试：重复 hostname 被拒绝**

```python
def test_validate_rejects_duplicate_hostname(sample_config_duplicate):
    with pytest.raises(ConfigValidationError):
        validate_config_text(sample_config_duplicate)
```

- [ ] **Step 4: 运行测试，确认失败**

Run: `pytest tests/test_config_editor.py -v`  
Expected: FAIL。

- [ ] **Step 5: 实现 ruamel.yaml round-trip 解析和编辑**

使用 `ruamel.yaml.YAML(typ="rt")` 保留注释。`upsert_route` 删除同名旧规则后，把新规则插入 catch-all 前。除 hostname/service 外，原始 rule 对象原样保留。`validate_config_text` 检查 YAML 可解析、ingress 是 list、catch-all 存在且最后、hostname 唯一。

- [ ] **Step 6: 运行测试，确认通过**

Run: `pytest tests/test_config_editor.py -v`  
Expected: PASS。

- [ ] **Step 7: 提交**

```bash
git add app/config_editor.py tests/test_config_editor.py
git commit -m "add conservative config.yml editor"
```

---

### Task 4: Cloudflare DNS API 客户端

**Files:**
- Create: `app/cloudflare_api.py`
- Create: `tests/test_cloudflare_api.py`

**Interfaces:**
- Consumes: `Settings`（Task 1）。
- Produces:
  - `DnsRecord(id: str, name: str, type: str, content: str, proxied: bool, ttl: int)`
  - `DnsSnapshot(records: list[DnsRecord])`
  - `CloudflareClient(zone_name: str, token: str)`，方法：
    - `find_zone_id() -> str`
    - `get_records(hostname: str) -> list[DnsRecord]`
    - `ensure_cname(hostname: str, target: str) -> DnsSnapshot`
    - `delete_managed_cname(hostname: str, target: str) -> DnsSnapshot`
    - `restore(hostname: str, snapshot: DnsSnapshot) -> None`

- [ ] **Step 1: 写失败测试：缺失 CNAME 会创建 proxied 记录**

```python
def test_ensure_cname_creates_proxied_record(mock_http):
    client = CloudflareClient("685881.xyz", "token")
    client.ensure_cname("etf.685881.xyz", "1187d18f-...cfargotunnel.com")
    assert mock_http.calls[-1]["json"]["type"] == "CNAME"
    assert mock_http.calls[-1]["json"]["proxied"] is True
```

- [ ] **Step 2: 写失败测试：A 记录冲突时拒绝覆盖**

```python
def test_ensure_cname_refuses_a_record(mock_http_with_a_record):
    client = CloudflareClient("685881.xyz", "token")
    with pytest.raises(DnsConflictError):
        client.ensure_cname("etf.685881.xyz", "target")
```

- [ ] **Step 3: 写失败测试：只删除指向本隧道的 CNAME**

```python
def test_delete_managed_cname_refuses_other_target(mock_http_with_other_target):
    client = CloudflareClient("685881.xyz", "token")
    with pytest.raises(DnsConflictError):
        client.delete_managed_cname("etf.685881.xyz", "our-target")
```

- [ ] **Step 4: 运行测试，确认失败**

Run: `pytest tests/test_cloudflare_api.py -v`  
Expected: FAIL。

- [ ] **Step 5: 实现 Cloudflare API 客户端**

API base 固定 `https://api.cloudflare.com/client/v4`。zone 通过 `GET /zones?name=<zone>` 查询。DNS 记录接口用 `/zones/{zone_id}/dns_records`。请求头带 Bearer Token。`ensure_cname` 返回旧快照；`delete_managed_cname` 返回旧快照。非 CNAME、多条记录、内容不符但不是本隧道目标时按策略拒绝或更新：精确 CNAME 内容不符且只有一条记录时更新；其它情况抛 `DnsConflictError`。

- [ ] **Step 6: 运行测试，确认通过**

Run: `pytest tests/test_cloudflare_api.py -v`  
Expected: PASS。

- [ ] **Step 7: 提交**

```bash
git add app/cloudflare_api.py tests/test_cloudflare_api.py
git commit -m "add Cloudflare DNS API client"
```

---

### Task 5: Docker 控制器

**Files:**
- Create: `app/docker_ctl.py`
- Create: `tests/test_docker_ctl.py`

**Interfaces:**
- Consumes: `Settings`（Task 1）。
- Produces:
  - `CommandResult(ok: bool, stdout: str, stderr: str, exit_code: int)`
  - `DockerController(compose_file: Path, container_name: str)`，方法：
    - `is_running() -> bool`
    - `recreate() -> CommandResult`

- [ ] **Step 1: 写失败测试：recreate 使用固定命令**

```python
def test_recreate_command(mock_subprocess):
    ctl = DockerController(Path("/srv/other/docker-compose.yml"), "other-tunnel")
    ctl.recreate()
    assert mock_subprocess.cmd == [
        "docker", "compose", "-f", "/srv/other/docker-compose.yml",
        "up", "-d", "--force-recreate", "cloudflared",
    ]
```

- [ ] **Step 2: 写失败测试：容器未运行时 is_running 为 False**

```python
def test_is_running_false(mock_subprocess_exit_1):
    ctl = DockerController(Path("/srv/other/docker-compose.yml"), "other-tunnel")
    assert ctl.is_running() is False
```

- [ ] **Step 3: 运行测试，确认失败**

Run: `pytest tests/test_docker_ctl.py -v`  
Expected: FAIL。

- [ ] **Step 4: 实现 DockerController**

用 `subprocess.run(..., capture_output=True, text=True, timeout=120)`。`is_running` 使用 `docker inspect --format {{.State.Running}} <container>`。命令失败返回 `CommandResult(ok=False, ...)`，不抛异常，除非参数无效。

- [ ] **Step 5: 运行测试，确认通过**

Run: `pytest tests/test_docker_ctl.py -v`  
Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add app/docker_ctl.py tests/test_docker_ctl.py
git commit -m "add Docker controller"
```

---

### Task 6: 操作计划、执行与回滚

**Files:**
- Create: `app/operations.py`
- Create: `app/audit.py`
- Create: `tests/test_operations.py`

**Interfaces:**
- Consumes: `Route`（Task 3）、`CloudflareClient`（Task 4）、`DockerController`（Task 5）。
- Produces:
  - `PlanAction(kind: str, description: str, payload: dict)`
  - `Plan(actions: list[PlanAction], before_config: str)`
  - `OperationResult(ok: bool, state: str, message: str)`
  - `AuditLog(log_path: Path)`，含 `append(action: str, detail: str) -> None` 与 `recent(limit: int = 100) -> list[dict]`
  - `OperationService(config_path: Path, cf: CloudflareClient, docker: DockerController, journal_dir: Path)`
    - `plan_add(route: Route) -> Plan`
    - `plan_update(old_hostname: str, route: Route) -> Plan`
    - `plan_delete(hostname: str) -> Plan`
    - `execute(plan: Plan) -> OperationResult`
    - `rollback_last() -> OperationResult`

- [ ] **Step 1: 写失败测试：新增计划包含三个动作**

```python
def test_plan_add_has_three_actions(service):
    plan = service.plan_add(Route("etf.685881.xyz", "http://host.docker.internal:18880", {}))
    assert [a.kind for a in plan.actions] == ["dns", "config", "docker"]
```

- [ ] **Step 2: 写失败测试：编辑 hostname 迁移旧 DNS**

```python
def test_plan_update_migrates_old_hostname(service):
    plan = service.plan_update("old.685881.xyz", Route("new.685881.xyz", "http://host.docker.internal:1", {}))
    assert "old.685881.xyz" in plan.actions[0].description
    assert "new.685881.xyz" in plan.actions[1].description
```

- [ ] **Step 3: 写失败测试：DNS 失败不写 config**

```python
def test_dns_failure_does_not_write_config(service, monkeypatch):
    monkeypatch.setattr(service.cf, "ensure_cname", lambda *a: (_ for _ in ()).throw(DnsConflictError("x")))
    result = service.execute(service.plan_add(Route("x.685881.xyz", "http://h:1", {})))
    assert result.ok is False
    assert service.config_path.read_text() == ORIGINAL_CONFIG
```

- [ ] **Step 4: 写失败测试：重建失败状态正确**

```python
def test_docker_failure_state(service, monkeypatch):
    monkeypatch.setattr(service.docker, "recreate", lambda: CommandResult(False, "", "boom", 1))
    result = service.execute(service.plan_add(Route("x.685881.xyz", "http://h:1", {})))
    assert result.state == "CONFIG_APPLIED_RECREATE_FAILED"
```

- [ ] **Step 5: 运行测试，确认失败**

Run: `pytest tests/test_operations.py -v`  
Expected: FAIL。

- [ ] **Step 6: 实现 OperationService**

执行顺序固定：先 DNS，再写 config，再重建。`execute` 把操作前 config、DNS 快照写入 journal 文件 `journal-<timestamp>.json`。DNS 失败立刻返回，不改 config；config 写失败恢复 DNS；docker 失败返回 `CONFIG_APPLIED_RECREATE_FAILED`。`rollback_last` 恢复 journal 中的 config 和 DNS 快照，再重建容器。

同一步实现 `AuditLog`：每次 plan/execute/rollback 的关键动作追加一行 JSON 到 `data/audit.log`，`GET /api/audit` 后续读取这里。

- [ ] **Step 7: 运行测试，确认通过**

Run: `pytest tests/test_operations.py -v`  
Expected: PASS。

- [ ] **Step 8: 提交**

```bash
git add app/operations.py app/audit.py tests/test_operations.py
git commit -m "add operation planner and rollback"
```

---

### Task 7: HTTP API 层

**Files:**
- Create: `app/main.py`
- Create: `tests/test_api.py`

**Interfaces:**
- Consumes: `Settings`（Task 1）、auth（Task 2）、config editor（Task 3）、OperationService 与 AuditLog（Task 6）、DockerController（Task 5）。
- Produces: FastAPI app 与端点：
  - `GET /api/session`
  - `POST /api/setup`
  - `POST /api/login`
  - `POST /api/logout`
  - `GET /api/routes`
  - `POST /api/routes/check`
  - `POST /api/routes`
  - `PUT /api/routes/{hostname}`
  - `DELETE /api/routes/{hostname}`
  - `POST /api/dns/fix/{hostname}`
  - `POST /api/service/restart`
  - `POST /api/rollback/last`
  - `GET /api/audit`

- [ ] **Step 1: 写失败测试：未登录访问 routes 返回 401**

```python
def test_routes_requires_auth(client):
    assert client.get("/api/routes").status_code == 401
```

- [ ] **Step 2: 写失败测试：setup 需要正确 token**

```python
def test_setup_requires_setup_token(client):
    r = client.post("/api/setup", json={"setup_token": "wrong", "password": "long-password"})
    assert r.status_code == 403
```

- [ ] **Step 3: 写失败测试：routes 返回 hostname 与 DNS 状态**

```python
def test_routes_returns_status(authed_client, sample_config_file):
    data = authed_client.get("/api/routes").json()
    assert any(item["hostname"] == "ban.685881.xyz" for item in data["routes"])
    assert "dns_status" in data["routes"][0]
```

- [ ] **Step 4: 运行测试，确认失败**

Run: `pytest tests/test_api.py -v`  
Expected: FAIL。

- [ ] **Step 5: 实现 FastAPI app 与端点**

所有写端点要求登录。`POST /api/routes/check` 只返回 `PlanAction` 列表，不执行。`POST/PUT/DELETE` 调 OperationService。`GET /api/routes` 返回解析后的路由、DNS 状态、容器运行状态。错误返回 400/403/409，不泄露 token。

- [ ] **Step 6: 运行测试，确认通过**

Run: `pytest tests/test_api.py -v`  
Expected: PASS。

- [ ] **Step 7: 提交**

```bash
git add app/main.py tests/test_api.py
git commit -m "add HTTP API"
```

---

### Task 8: Web 界面

**Files:**
- Create: `app/templates/base.html`
- Create: `app/templates/setup.html`
- Create: `app/templates/login.html`
- Create: `app/templates/index.html`
- Create: `app/static/app.js`
- Create: `app/static/style.css`
- Modify: `app/main.py`
- Test: `tests/test_ui.py`

**Interfaces:**
- Consumes: HTTP API（Task 7）。
- Produces: 中文界面；setup/login 页；主表格；新增/编辑抽屉；执行前预览；操作日志；删除确认；回滚按钮。

- [ ] **Step 1: 写失败测试：根路径返回 HTML**

```python
def test_index_returns_html(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Cloudflared Manager" in r.text
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/test_ui.py -v`  
Expected: FAIL。

- [ ] **Step 3: 实现静态页面**

页面结构：
- setup：Setup Token + 密码 + 确认密码；
- login：用户名固定 admin + 密码；
- index：顶部隧道状态与两个按钮；路由表格；抽屉；底部折叠执行日志。

前端 JS 使用 `fetch` 调 API。不要引入前端框架和构建步骤。样式简洁，桌面优先，窄屏可纵向堆叠。

- [ ] **Step 4: 运行测试，确认通过**

Run: `pytest tests/test_ui.py -v`  
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add app/templates app/static app/main.py tests/test_ui.py
git commit -m "add web UI"
```

---

### Task 9: 面板容器部署文件

**Files:**
- Create: `Dockerfile`
- Create: `docker-compose.yml`
- Create: `.gitignore`
- Modify: `README.md`
- Test: `tests/test_deploy_files.py`

**Interfaces:**
- Consumes: 全部后端代码。
- Produces: 可在飞牛运行的单容器部署文件。

- [ ] **Step 1: 写失败测试：compose 挂载关键路径**

```python
def test_compose_mounts_cloudflared_and_docker_socket():
    text = Path("docker-compose.yml").read_text()
    assert "/var/run/docker.sock:/var/run/docker.sock" in text
    assert "CLOUDFLARED_CONFIG_FILE" in text
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/test_deploy_files.py -v`  
Expected: FAIL。

- [ ] **Step 3: 实现 Dockerfile 与 compose**

Dockerfile 基于 `python:3.12-alpine`，安装 `docker-cli`、项目依赖，非必要不装编译工具（若 ruamel/httpx wheel 可用）。compose：
- image build 本地；
- `container_name: cloudflared-manager`；
- `restart: unless-stopped`；
- ports 默认 `127.0.0.1:8066:8066`；
- env_file `.env`；
- volumes：项目 `./data:/app/data`、cloudflared 项目目录只读/读写按需要挂载、`/var/run/docker.sock:/var/run/docker.sock`；
- `user: "0:0"`，说明其等价于宿主 root Docker 权限。

`.gitignore` 至少包含 `.env`、`data/`、`__pycache__/`、`.superpowers/`。

- [ ] **Step 4: 运行测试与 compose 配置校验**

Run: `pytest tests/test_deploy_files.py -v && cp .env.example .env && docker compose config`  
Expected: TEST PASS；compose config 输出有效 YAML。

- [ ] **Step 5: 提交**

```bash
git add Dockerfile docker-compose.yml .gitignore README.md tests/test_deploy_files.py
git commit -m "add deployment files"
```

---

### Task 10: 端到端手工验收文档与验证

**Files:**
- Create: `docs/DEPLOY.md`
- Modify: `README.md`

**Interfaces:**
- Consumes: 全部任务。
- Produces: 飞牛部署步骤与验收清单。

- [ ] **Step 1: 写部署文档**

包含：
1. 创建 `.env`，填写 `CF_API_TOKEN`、`CF_ZONE_NAME`、`PANEL_SETUP_TOKEN`、cloudflared 路径；
2. `docker compose up -d --build`；
3. 首次打开 `http://<NAS_IP>:8066/setup`，输入 Setup Token 与密码；
4. 新增 `test.685881.xyz` -> `http://host.docker.internal:<port>`；
5. 页面预览三步动作并确认；
6. 验证 DNS CNAME 出现且 proxied；
7. 验证 cloudflared 容器重建；
8. 外网访问成功；
9. 删除测试路由，验证 ingress 和 DNS 都删除。
10. 用「回滚上一次」验证恢复。

- [ ] **Step 2: 运行全套测试**

Run: `pytest -v`  
Expected: PASS。

- [ ] **Step 3: 构建容器镜像**

Run: `docker compose build`  
Expected: build success。

- [ ] **Step 4: 提交**

```bash
git add docs/DEPLOY.md README.md
git commit -m "add deployment guide"
```
