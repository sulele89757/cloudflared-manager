# Tailwind UI 改造设计

日期：2026-12-15  
分支：`tailwind-ui`  
状态：已实施（提交 `49d5ee0`）

## 1. 意图

把 Cloudflared Manager 从当前朴素的手写 CSS，改造成一个更成熟、更清晰、更有运维工具质感的界面。用户已经确认选择 **Tailwind CSS**，并且希望引入成熟第三方 UI 框架。

当前界面功能已经验证正常，所以这次是视觉体系升级，不改变路由、API、状态校验、DNS 同步、回滚等行为。

## 2. 用户看到的变化

经 `frontend-design` 复核，原稿的 slate + blue + 卡片思路偏通用后台模板。这里改成更贴合主题的 **“路由控制台 / 链路账本”**：页面像一张正在工作的网络路由表，而不是一组营销式卡片。

### 2.1 主页面

保留现有结构：

```text
顶部：标题 + 隧道链路状态条 + 操作按钮
中部：路由账本（表格）
底部：执行日志（终端式记录）
弹窗：变更单（新增/编辑路由）与确认单（删除/重启/回滚）
```

视觉上升级为：

- 顶部有一条 **链路状态带**：`Cloudflare Edge → Tunnel → Local Port`，用三段细线和状态点表达当前链路，这是页面唯一的视觉焦点；
- 路由表格是主角：域名和内网地址用等宽字体，DNS 状态用小型状态灯 + 文字，不用大块彩色标签；
- 操作按钮按语义分层：新增是主操作，重新检测是次要操作，重启/回滚是谨慎操作；
- 执行日志用终端账本感：时间戳、动作、详情左对齐，弱化处理，不抢表格注意力；
- 弹窗像一张变更单：先写要改什么，再列将执行的步骤，最后确认；
- 窄屏下仍保留语义表格，通过容器查询重排为可读卡片，不新增另一套 DOM。

页面骨架：

```text
┌──────────────────────────────────────────────────────────────┐
│ Cloudflared Manager   Edge ── Tunnel ── Local    [新增] [检测] │
├──────────────────────────────────────────────────────────────┤
│ 路由账本                                                     │
│ hostname              service                 DNS    actions │
│ ban.685881.xyz        host:9898               ● ok   edit del│
│ etf.685881.xyz        host:18880              ● ok   edit del│
├──────────────────────────────────────────────────────────────┤
│ 执行日志                                                     │
│ 15:45  setup  admin password configured                      │
└──────────────────────────────────────────────────────────────┘
```

### 2.2 登录 / 首次设置

做成一个居中的“接入面板”：

- 页面只传达一件事：先验证 Setup Token，再设置管理员密码；
- 表单放在一个窄而稳的表面里，不用装饰性插画；
- 错误提示在对应字段下方，用具体原因，不用泛泛的“操作失败”；
- 主按钮文案明确：「设置密码并登录」。

## 3. 方案选择

### 方案 A：保留手写 CSS，继续打磨

- 优点：无新依赖，改动最小。
- 缺点：用户明确希望考虑成熟 UI 框架；继续手写会长期维护成本高。
- 不选。

### 方案 B：Bootstrap 5 本地内置

- 优点：成熟稳定，无需构建链。
- 缺点：视觉偏通用，组件感较强；不如 Tailwind 灵活。
- 不选。

### 方案 C：Tailwind CSS（选用）

- 优点：成熟、组件粒度的设计系统；可以精确控制视觉风格；不需要引入 React/Vue。
- 缺点：需要一次 Tailwind 构建步骤。
- 选择理由：用户已明确选择 Tailwind，而且项目仍是 FastAPI + 静态模板，Tailwind 可以作为静态资源构建，不影响后端架构。

## 4. 技术约束与决定

### 4.1 不引入前端 SPA 框架

继续使用：

- FastAPI Jinja2 模板；
- 原生 HTML/CSS/JS；
- 原生 `<dialog>`；
- 现有 `app/static/app.js` 的交互逻辑。

不引入 React、Vue、Vite、Node 运行时。

### 4.2 Tailwind 只作为构建期依赖

- 在开发环境安装 Tailwind CLI；
- 生成后的 CSS 放入 `app/static/style.css`；
- 容器运行时只读取静态 CSS，不需要 Node；
- `node_modules/` 不进入 Git，也不进入容器。

### 4.3 资源不依赖外网 CDN

- 不引用 Tailwind CDN；
- 不引用在线字体；
- 字体使用系统字体栈，保证飞牛离线环境可用。

### 4.4 保持现有 DOM 契约

所有现有元素 ID 不变，包括但不限于：

- `add-route`
- `recheck-tunnel`
- `restart-service`
- `rollback-last`
- `tunnel-status-banner`
- `container-status`
- `route-body`
- `audit-list`
- `editor-dialog`
- `confirm-dialog`
- `toast`

API 和 JS 行为不变，避免视觉改造引入功能回归。

## 5. 设计语言

### 5.1 调性

「网络路由控制台」。

这是一个单人 NAS 上的小工具，不是营销站，也不是 SaaS 后台。  
视觉应该像一张可靠的路由表：安静、紧凑、可扫读、状态明确。

唯一有辨识度的元素是顶部的链路状态带；其余部分保持克制。

### 5.2 色板

核心色板固定在 6 个颜色，不再泛泛使用 Tailwind 默认色阶：

| 名称 | 色值 | 用途 |
|---|---|---|
| Ink | `#111827` | 标题、主文字 |
| Paper | `#F7F8FA` | 页面背景 |
| Surface | `#FFFFFF` | 表格/表单表面 |
| Signal | `#F6821F` | Cloudflare 橙色，只用于链路状态带和 Tiny 标识 |
| Link | `#2F6FED` | 主按钮、焦点环 |
| State | `#1B9C6B` / `#C47A17` / `#D6455D` | 正常 / 警告 / 危险 |

边框使用 `Ink` 的 8%–14% 透明度；不使用大面积深色背景。

### 5.3 排版

- 中文正文：系统 sans-serif；
- 域名、隧道 ID、端口、时间戳：`ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`；
- 字号层级最多三级：标题、正文、小号状态文字；
- 不使用全大写 eyebrow 标签。

### 5.4 组件风格

- 表格：细横线分隔，斑马纹极弱，行高紧凑，不用大圆角卡片包裹每一行；
- 状态灯：6–8px 小圆点 + 文字，不用大块 badge；
- 按钮：主操作实心蓝，次要操作白底描边，危险操作仅文字变红；
- dialog：变更单样式，顶部标题 + 中部说明/步骤 + 底部操作，圆角小，阴影克制；
- toast：底部右侧，深色小条，自动消失。

### 5.5 明确避免

- 不做大圆角 SaaS 卡片墙；
- 不做渐变背景；
- 不做多个发光状态灯；
- 不做左侧大导航，因为只有一个页面；
- 不做花哨图标库，只使用少量内联 SVG 或纯文字符号；
- 不做非用户触发的入场动画。

## 6. 文件规划

新增/修改：

```text
package.json                       # Tailwind CLI 脚本与 devDependencies
package-lock.json                  # 锁定构建依赖
tailwind.config.js                 # Tailwind 内容与主题配置
app/static/tailwind.css            # Tailwind 输入文件
app/static/style.css               # 构建产物，提交到仓库
app/templates/base.html            # 引入新 CSS
app/templates/index.html           # 主页面类名与结构微调
app/templates/login.html           # 登录页样式
app/templates/setup.html           # 首次设置页样式
tests/test_ui.py                   # 保留 DOM 契约测试并补充静态资源检查
```

不修改：

- API 路由；
- auth / tunnel_state / operations / cloudflare_api / docker_ctl；
- `app.js` 的核心逻辑，除非 Tailwind 类名调整需要同步少量 className。

## 7. 验证方式

- 单元测试：`python -m pytest -v`
- DOM 契约测试：现有 UI 测试必须继续通过；
- 静态资源测试：确认 `style.css` 存在且非空，模板引用 `/static/style.css`；
- Tailwind 构建：本地执行 npm 脚本生成 CSS；
- 手工视觉检查：打开 `/login`、`/setup`、`/` 三个页面截图确认；
- Docker 构建：确认镜像只包含静态 CSS，不需要 Node 运行时。

## 8. 非目标

- 不改变功能逻辑；
- 不新增页面；
- 不做多主题切换；
- 不引入图标库或外部字体；
- 不引入前端框架；
- 不改 compose 和服务部署结构。

## 9. 留给实现者的决定

- Tailwind 具体版本由实现时锁定到 `package-lock.json`。
- 是否使用 Tailwind 插件由实现者判断，但不得引入在线资源。
- 类名组织方式由实现者决定，但必须保留所有 DOM ID 和语义结构。
