const state = { routes: [], editing: null, confirmAction: null, tunnelReady: false };

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  if (response.status === 401) {
    location.href = "/login";
    throw new Error("not authenticated");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string"
      ? data.detail
      : data.detail?.message || JSON.stringify(data.detail || data);
    throw new Error(detail);
  }
  return data;
}

function toast(message) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = message;
  el.hidden = false;
  setTimeout(() => { el.hidden = true; }, 2500);
}

function dnsLabel(status) {
  if (status === "ok") {
    return '<span class="dns-ok inline-flex items-center gap-2"><span class="status-dot bg-state-ok" aria-hidden="true"></span><span class="dns-label">Tunnel</span></span>';
  }
  if (status === "needs_fix") {
    return '<span class="dns-fail inline-flex items-center gap-2"><span class="status-dot bg-state-warn" aria-hidden="true"></span><span class="dns-label">需修复</span></span>';
  }
  return '<span class="dns-unknown inline-flex items-center gap-2"><span class="status-dot bg-ink/25" aria-hidden="true"></span><span class="dns-label">未知</span></span>';
}

async function loadRoutes() {
  const data = await api("/api/routes");
  state.routes = data.routes || [];
  const body = document.getElementById("route-body");
  body.replaceChildren();
  for (const route of state.routes) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <th scope="row">${escapeHtml(route.hostname)}</th>
      <td><span class="service-url">${escapeHtml(route.service)}</span></td>
      <td>${dnsLabel(route.dns_status)}</td>
      <td>
        <button type="button" data-action="edit">编辑</button>
        <button type="button" data-action="delete">删除</button>
        ${route.dns_status === "ok" ? "" : '<button type="button" data-action="fix">修复 DNS</button>'}
      </td>`;
    tr.querySelector('[data-action="edit"]').onclick = () => openEditor(route);
    tr.querySelector('[data-action="delete"]').onclick = () => openDelete(route.hostname);
    const fix = tr.querySelector('[data-action="fix"]');
    if (fix) fix.onclick = () => fixDns(route.hostname);
    body.append(tr);
  }
  const status = document.getElementById("container-status");
  if (status) status.textContent = `容器状态：${data.container_running ? "运行中" : "未运行"}`;
  applyTunnelState();
}

function applyTunnelState() {
  const disabled = !state.tunnelReady;
  for (const id of ["add-route", "restart-service", "rollback-last"]) {
    const button = document.getElementById(id);
    if (button) button.disabled = disabled;
  }
  document.querySelectorAll("#route-body button").forEach((button) => {
    button.disabled = disabled;
  });
}

async function loadTunnelStatus() {
  const data = await api("/api/tunnel/status");
  state.tunnelReady = Boolean(data.ready);
  const banner = document.getElementById("tunnel-status-banner");
  const reason = document.getElementById("tunnel-status-reason");
  if (banner) banner.hidden = state.tunnelReady;
  if (reason) reason.textContent = state.tunnelReady ? "" : (data.reason || "隧道配置不可用");
  applyTunnelState();
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

function openEditor(route = null) {
  state.editing = route;
  const dialog = document.getElementById("editor-dialog");
  document.getElementById("editor-title").textContent = route ? "编辑路由" : "新增路由";
  document.getElementById("old-hostname").value = route?.hostname || "";
  document.getElementById("hostname").value = route?.hostname || "";
  document.getElementById("service").value = route?.service || "";
  document.getElementById("plan-preview").replaceChildren();
  document.getElementById("editor-error").hidden = true;
  dialog.showModal();
}

async function previewPlan() {
  const hostname = document.getElementById("hostname").value.trim();
  const service = document.getElementById("service").value.trim();
  const oldHostname = document.getElementById("old-hostname").value.trim();
  const data = await api("/api/routes/check", {
    method: "POST",
    body: JSON.stringify({ hostname, service, old_hostname: oldHostname || null }),
  });
  const list = document.getElementById("plan-preview");
  list.replaceChildren();
  for (const action of data.actions || []) {
    const li = document.createElement("li");
    li.textContent = action.description;
    list.append(li);
  }
}

function openDelete(hostname) {
  const dialog = document.getElementById("confirm-dialog");
  document.getElementById("confirm-detail").textContent = `将删除 ${hostname} 的 ingress 规则与 DNS 记录，并重建 cloudflared。`;
  state.confirmAction = async () => {
    await api(`/api/routes/${encodeURIComponent(hostname)}`, { method: "DELETE" });
    toast("已删除");
    await loadRoutes();
    await loadAudit();
  };
  dialog.showModal();
}

function openConfirm(title, detail, action) {
  const dialog = document.getElementById("confirm-dialog");
  document.getElementById("confirm-title").textContent = title;
  document.getElementById("confirm-detail").textContent = detail;
  state.confirmAction = action;
  dialog.showModal();
}

async function fixDns(hostname) {
  await api(`/api/dns/fix/${encodeURIComponent(hostname)}`, { method: "POST" });
  toast("DNS 已修复");
  await loadRoutes();
}

async function loadAudit() {
  const data = await api("/api/audit");
  const list = document.getElementById("audit-list");
  list.replaceChildren();
  for (const item of (data.items || []).slice().reverse()) {
    const li = document.createElement("li");
    li.textContent = `${new Date(item.ts * 1000).toLocaleString()} ${item.action} ${item.detail}`;
    list.append(li);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const setupForm = document.getElementById("setup-form");
  if (setupForm) {
    setupForm.onsubmit = async (event) => {
      event.preventDefault();
      try {
        await api("/api/setup", { method: "POST", body: JSON.stringify({
          setup_token: setupForm.setup_token.value,
          password: setupForm.password.value,
          password_confirm: setupForm.password_confirm.value,
        }) });
        location.href = "/";
      } catch (err) {
        const el = document.getElementById("form-error");
        el.textContent = err.message;
        el.hidden = false;
      }
    };
    return;
  }

  const loginForm = document.getElementById("login-form");
  if (loginForm) {
    loginForm.onsubmit = async (event) => {
      event.preventDefault();
      try {
        await api("/api/login", { method: "POST", body: JSON.stringify({ password: loginForm.password.value }) });
        location.href = "/";
      } catch (err) {
        const el = document.getElementById("form-error");
        el.textContent = err.message;
        el.hidden = false;
      }
    };
    return;
  }

  loadTunnelStatus().catch(() => {});
  loadRoutes().catch(() => {});
  loadAudit().catch(() => {});

  document.getElementById("recheck-tunnel").onclick = async () => {
    try {
      await api("/api/status/recheck", { method: "POST" });
      await loadTunnelStatus();
      await loadRoutes();
      toast("已重新检测");
    } catch (err) {
      toast(err.message);
    }
  };

  document.getElementById("add-route").onclick = () => openEditor();
  document.getElementById("editor-cancel").onclick = () => document.getElementById("editor-dialog").close();
  document.getElementById("hostname").oninput = previewPlan;
  document.getElementById("service").oninput = previewPlan;
  document.getElementById("editor-form").onsubmit = async (event) => {
    event.preventDefault();
    const payload = {
      hostname: document.getElementById("hostname").value.trim(),
      service: document.getElementById("service").value.trim(),
      old_hostname: document.getElementById("old-hostname").value.trim() || null,
    };
    try {
      const method = payload.old_hostname ? "PUT" : "POST";
      const path = payload.old_hostname ? `/api/routes/${encodeURIComponent(payload.old_hostname)}` : "/api/routes";
      await api(path, { method, body: JSON.stringify(payload) });
      document.getElementById("editor-dialog").close();
      toast("操作完成");
      await loadRoutes();
      await loadAudit();
    } catch (err) {
      const el = document.getElementById("editor-error");
      el.textContent = err.message;
      el.hidden = false;
    }
  };

  document.getElementById("confirm-dialog").addEventListener("close", async () => {
    const action = state.confirmAction;
    state.confirmAction = null;
    if (document.getElementById("confirm-dialog").returnValue !== "delete" || !action) return;
    try {
      await action();
    } catch (err) {
      toast(err.message);
    } finally {
      document.getElementById("confirm-dialog").returnValue = "";
    }
  });

  document.getElementById("restart-service").onclick = () => openConfirm(
    "重建服务？",
    "将强制重建 cloudflared 容器。",
    async () => {
      await api("/api/service/restart", { method: "POST" });
      toast("已重建服务");
      await loadRoutes();
    }
  );
  document.getElementById("rollback-last").onclick = () => openConfirm(
    "回滚上一次操作？",
    "将恢复上一次操作前的 config 与精确管理的 DNS 记录，并重建容器。",
    async () => {
      await api("/api/rollback/last", { method: "POST" });
      toast("已回滚");
      await loadRoutes();
      await loadAudit();
    }
  );
});
