const API = {
  async get(url) {
    const r = await fetch(url, { credentials: "same-origin" });
    return this._handle(r);
  },
  async post(url, data) {
    const r = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: data instanceof FormData ? {} : { "Content-Type": "application/json" },
      body: data instanceof FormData ? data : JSON.stringify(data || {}),
    });
    return this._handle(r);
  },
  async put(url, data) {
    const r = await fetch(url, {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data || {}),
    });
    return this._handle(r);
  },
  async delete(url) {
    const r = await fetch(url, { method: "DELETE", credentials: "same-origin" });
    return this._handle(r);
  },
  async _handle(r) {
    let data;
    try { data = await r.json(); }
    catch (e) { data = {}; }
    if (!r.ok) throw new Error(data.detail || `请求失败 (${r.status})`);
    return data;
  },
};

function toast(msg, type = "") {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = "toast show " + type;
  setTimeout(() => { el.className = "toast " + type; }, 2600);
}

function escapeHtml(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatTime(s) {
  if (!s) return "";
  const d = new Date(s);
  return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")} ${String(d.getHours()).padStart(2,"0")}:${String(d.getMinutes()).padStart(2,"0")}`;
}

function money(n) {
  if (n == null) return "";
  return "¥" + Number(n).toFixed(n % 1 === 0 ? 0 : 2);
}

function itemImageHtml(item) {
  let images = [];
  try { if (item.images) images = JSON.parse(item.images); } catch (e) {}
  if (images && images.length) {
    return `<img src="/images/${images[0]}" alt="" onerror="this.parentElement.innerHTML='📦'">`;
  }
  return "📦";
}

function itemImagesArray(item) {
  try { return item.images ? JSON.parse(item.images) : []; }
  catch (e) { return []; }
}

function tradeTypeLabel(t) {
  if (t === "sell") return "出售";
  if (t === "exchange") return "换物";
  if (t === "both") return "可卖可换";
  return t;
}

function statusBadge(s) {
  const labels = {
    pending_confirm: "待确认", confirmed: "待交接",
    completed: "已完成", cancelled: "已取消",
  };
  return `<span class="status-badge status-${s}">${labels[s] || s}</span>`;
}

function itemStatusTag(s) {
  const labels = { available: "可交易", reserved: "已预定", sold: "已售出" };
  return `<span class="tag status-${s}">${labels[s] || s}</span>`;
}

// ========== Router ==========
const routes = {};
function registerRoute(name, fn) { routes[name] = fn; }
let currentUser = null;
let meta = { categories: [], conditions: [], status_labels: {} };
const params = new URLSearchParams(location.search);

function navigate(name, opts = {}) {
  const query = opts.query ? "?" + new URLSearchParams(opts.query).toString() : "";
  history.pushState({ route: name, data: opts.data || {} }, "", location.pathname + query);
  renderRoute(name, opts.data || {});
}

window.addEventListener("popstate", (e) => {
  const r = (e.state && e.state.route) || "home";
  renderRoute(r, e.state && e.state.data ? e.state.data : {});
});

function renderRoute(name, data = {}) {
  const fn = routes[name] || routes.home;
  const app = document.getElementById("app");
  app.innerHTML = "";
  try { fn(app, data); }
  catch (e) {
    console.error(e);
    app.innerHTML = `<div class="card"><h3>出错了</h3><p style="color:#ef4444">${escapeHtml(e.message)}</p></div>`;
  }
  window.scrollTo(0, 0);
}

// ========== Auth Nav ==========
async function loadCurrentUser() {
  try {
    const d = await API.get("/api/auth/me");
    currentUser = d.user;
  } catch (e) { currentUser = null; }
  renderNav();
}

function renderNav() {
  const nav = document.getElementById("auth-nav");
  if (currentUser) {
    nav.innerHTML = `
      <span class="user-info">👋 ${escapeHtml(currentUser.nickname)}</span>
      <a data-route="publish">发布闲置</a>
      <a data-route="transactions">我的交易</a>
      <a data-route="favorites">收藏夹</a>
      <a data-route="messages">私信</a>
      <button id="btn-logout">退出</button>
    `;
  } else {
    nav.innerHTML = `
      <a data-route="login">登录</a>
      <a data-route="register" class="btn-sm" style="background:#fff;color:#6366f1;">注册</a>
    `;
  }
  document.querySelectorAll("[data-route]").forEach(a => {
    a.addEventListener("click", (e) => {
      e.preventDefault();
      navigate(a.getAttribute("data-route"));
    });
  });
  const logout = document.getElementById("btn-logout");
  if (logout) logout.onclick = async () => {
    await API.post("/api/auth/logout");
    currentUser = null;
    toast("已退出登录", "success");
    renderNav();
    navigate("home");
  };
}

function requireLogin() {
  if (!currentUser) {
    toast("请先登录", "error");
    navigate("login");
    return false;
  }
  return true;
}

// ========== Home / Item List ==========
registerRoute("home", (app) => {
  app.innerHTML = `
    <div class="page-header">
      <h2>🏠 闲置好物</h2>
    </div>
    <div class="card search-bar">
      <div class="form-group">
        <label>关键词</label>
        <input id="q-keyword" placeholder="搜索标题 / 描述 / 换物需求" />
      </div>
      <div class="form-group">
        <label>分类</label>
        <select id="q-category">
          <option value="">全部分类</option>
          ${meta.categories.map(c => `<option value="${c}">${c}</option>`).join("")}
        </select>
      </div>
      <div class="form-group">
        <label>成色</label>
        <select id="q-condition">
          <option value="">全部成色</option>
          ${meta.conditions.map(c => `<option value="${c}">${c}</option>`).join("")}
        </select>
      </div>
      <button class="btn btn-primary" id="btn-search">🔍 搜索</button>
    </div>
    <div id="items-grid" class="grid"><div class="empty-state">加载中...</div></div>
  `;

  const q = new URLSearchParams(location.search);
  document.getElementById("q-keyword").value = q.get("keyword") || "";
  document.getElementById("q-category").value = q.get("category") || "";
  document.getElementById("q-condition").value = q.get("condition") || "";

  async function doSearch() {
    const kw = document.getElementById("q-keyword").value.trim();
    const cat = document.getElementById("q-category").value;
    const cond = document.getElementById("q-condition").value;
    const query = {};
    if (kw) query.keyword = kw;
    if (cat) query.category = cat;
    if (cond) query.condition = cond;
    const s = new URLSearchParams(query).toString();
    history.replaceState({}, "", location.pathname + (s ? "?" + s : ""));

    const grid = document.getElementById("items-grid");
    grid.innerHTML = '<div class="empty-state">加载中...</div>';
    try {
      const d = await API.get("/api/items?" + (s ? s + "&" : "") + "status=available");
      if (!d.items.length) {
        grid.innerHTML = `
          <div class="empty-state">
            <div class="icon">🔍</div>
            <p>没找到符合条件的闲置，换个关键词试试？</p>
          </div>`;
        return;
      }
      grid.innerHTML = d.items.map(item => `
        <div class="item-card" data-item-id="${item.id}">
          <div class="item-img">${itemImageHtml(item)}</div>
          <div class="item-body">
            <div class="item-title">${escapeHtml(item.title)}</div>
            ${
              item.trade_type === "sell"
                ? `<div class="item-price">${money(item.price)}</div>`
                : item.trade_type === "exchange"
                ? `<div class="item-price exchange">🔄 换: ${escapeHtml(item.want_exchange || "-")}</div>`
                : `<div class="item-price">${money(item.price)} <span style="color:#10b981;font-weight:500;font-size:12px;">也可换 ${escapeHtml(item.want_exchange || "")}</span></div>`
            }
            <div class="item-meta">
              <span class="tag">${escapeHtml(item.category)}</span>
              <span class="tag condition">${escapeHtml(item.condition)}</span>
              <span>by ${escapeHtml(item.owner_name)}</span>
            </div>
          </div>
        </div>
      `).join("");
      grid.querySelectorAll(".item-card").forEach(el => {
        el.onclick = () => navigate("item", { id: Number(el.dataset.itemId) });
      });
    } catch (e) {
      grid.innerHTML = `<div class="empty-state" style="color:#ef4444">${escapeHtml(e.message)}</div>`;
    }
  }
  document.getElementById("btn-search").onclick = doSearch;
  ["q-keyword", "q-category", "q-condition"].forEach(id => {
    document.getElementById(id).addEventListener("change", doSearch);
  });
  doSearch();
});

// ========== Item Detail ==========
registerRoute("item", (app, data) => {
  const id = data.id;
  app.innerHTML = `<button class="back-btn">← 返回列表</button>
    <div class="card"><div class="empty-state">加载中...</div></div>`;
  app.querySelector(".back-btn").onclick = () => navigate("home");

  API.get(`/api/items/${id}`).then(d => {
    const item = d.item;
    const images = itemImagesArray(item);
    const isOwner = currentUser && currentUser.id === item.owner_id;
    app.innerHTML = `
      <button class="back-btn">← 返回列表</button>
      <div class="card">
        <div class="detail-layout">
          <div>
            <div class="detail-img">
              ${images.length ? `<img src="/images/${images[0]}" alt="">` : "📦"}
            </div>
            ${images.length > 1 ? `<div class="image-preview">${images.slice(1).map(img => `
              <div class="img-box"><img src="/images/${img}" alt=""></div>
            `).join("")}</div>` : ""}
          </div>
          <div>
            <div class="detail-tags">
              ${itemStatusTag(item.status)}
              <span class="tag">${escapeHtml(item.category)}</span>
              <span class="tag condition">${escapeHtml(item.condition)}</span>
              <span class="tag">${tradeTypeLabel(item.trade_type)}</span>
            </div>
            <h2 style="font-size:24px;">${escapeHtml(item.title)}</h2>
            ${
              item.trade_type === "sell"
                ? `<div class="detail-price">${money(item.price)}</div>`
                : item.trade_type === "exchange"
                ? `<div class="detail-price" style="color:#10b981;font-size:22px;">🔄 想换：${escapeHtml(item.want_exchange)}</div>`
                : `<div class="detail-price">${money(item.price)} <span style="color:#10b981;font-size:16px;">也可换 ${escapeHtml(item.want_exchange || "")}</span></div>`
            }
            <div class="detail-section-title">卖家</div>
            <p style="margin-bottom:16px;">${escapeHtml(item.owner_name)} ${isOwner ? "（就是你）" : ""}</p>
            <div class="detail-section-title">描述</div>
            <div class="detail-desc">${escapeHtml(item.description)}</div>
            <div class="detail-section-title">发布时间</div>
            <p style="color:#6b7280;font-size:13px;margin-bottom:20px;">${formatTime(item.created_at)}</p>

            <div class="detail-actions">
              ${
                isOwner
                  ? `<span style="color:#6b7280;font-size:13px;">这是你发布的物品</span>`
                  : `
                    ${currentUser ? `<button class="btn btn-outline" id="btn-fav">${item.is_favorited ? "❤️ 已收藏" : "🤍 收藏"}</button>` : ""}
                    ${currentUser ? `<button class="btn btn-secondary" id="btn-msg">💬 私信卖家</button>` : ""}
                    ${item.status === "available" && currentUser ? `<button class="btn btn-primary" id="btn-order">🛒 我想要</button>` : ""}
                    ${!currentUser ? `<button class="btn btn-primary" id="btn-login">请先登录</button>` : ""}
                  `
              }
            </div>
          </div>
        </div>
      </div>
    `;
    app.querySelector(".back-btn").onclick = () => navigate("home");

    if (currentUser && !isOwner) {
      document.getElementById("btn-fav").onclick = async () => {
        try {
          const r = await API.post(`/api/items/${id}/favorite`);
          toast(r.favorited ? "已加入收藏夹" : "已取消收藏", "success");
          navigate("item", { id });
        } catch (e) { toast(e.message, "error"); }
      };
      document.getElementById("btn-msg").onclick = () =>
        openMessageModal(item.owner_id, item.owner_name, id, item.title);
      document.getElementById("btn-order").onclick = () => openOrderModal(item);
    }
    const bl = document.getElementById("btn-login");
    if (bl) bl.onclick = () => navigate("login");
  }).catch(e => {
    app.innerHTML = `<div class="card"><h3>出错了</h3><p style="color:#ef4444">${escapeHtml(e.message)}</p></div>`;
  });
});

// ========== Publish Item ==========
registerRoute("publish", (app) => {
  if (!requireLogin()) return;
  app.innerHTML = `
    <button class="back-btn">← 返回</button>
    <div class="card">
      <h2 style="margin-bottom:20px;">📦 发布闲置</h2>
      <form id="pub-form" enctype="multipart/form-data">
        <div class="form-group">
          <label>标题 *</label>
          <input name="title" required maxlength="50" placeholder="一句话说清楚是什么">
        </div>
        <div class="form-group">
          <label>详细描述 *</label>
          <textarea name="description" required rows="5" placeholder="品牌、使用时长、有无瑕疵、为什么要出..."></textarea>
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>分类 *</label>
            <select name="category" required>
              <option value="">请选择</option>
              ${meta.categories.map(c => `<option value="${c}">${c}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label>成色 *</label>
            <select name="condition" required>
              <option value="">请选择</option>
              ${meta.conditions.map(c => `<option value="${c}">${c}</option>`).join("")}
            </select>
          </div>
        </div>
        <div class="form-group">
          <label>交易方式 *</label>
          <select name="trade_type" id="trade-type" required>
            <option value="">请选择</option>
            <option value="sell">出售</option>
            <option value="exchange">只换物</option>
            <option value="both">可卖可换</option>
          </select>
        </div>
        <div class="form-row">
          <div class="form-group" id="price-group" style="display:none;">
            <label>价格（元）*</label>
            <input name="price" type="number" step="0.01" min="0" placeholder="例如 88">
          </div>
          <div class="form-group" id="exchange-group" style="display:none;">
            <label>想换什么 *</label>
            <input name="want_exchange" placeholder="例如 吸尘器 / 电磁炉">
          </div>
        </div>
        <div class="form-group">
          <label>上传图片（最多 5 张）</label>
          <input type="file" name="images" multiple accept="image/*">
        </div>
        <div class="image-preview" id="upload-preview"></div>
        <div style="margin-top:20px;">
          <button type="submit" class="btn btn-primary btn-block">🚀 发布</button>
        </div>
      </form>
    </div>
  `;
  app.querySelector(".back-btn").onclick = () => navigate("home");

  const tt = document.getElementById("trade-type");
  const pg = document.getElementById("price-group");
  const eg = document.getElementById("exchange-group");
  tt.onchange = () => {
    const t = tt.value;
    pg.style.display = (t === "sell" || t === "both") ? "block" : "none";
    eg.style.display = (t === "exchange" || t === "both") ? "block" : "none";
  };

  document.getElementById("pub-form").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      const d = await API.post("/api/items", fd);
      toast("发布成功！", "success");
      navigate("item", { id: d.item.id });
    } catch (err) { toast(err.message, "error"); }
  };
});

// ========== Login / Register ==========
registerRoute("login", (app) => {
  app.innerHTML = `
    <div class="auth-wrapper">
      <div class="card">
        <h2>🔐 登录</h2>
        <form id="login-form">
          <div class="form-group">
            <label>用户名</label>
            <input name="username" required placeholder="zhang_san / li_si / wang_wu">
          </div>
          <div class="form-group">
            <label>密码</label>
            <input name="password" type="password" required placeholder="默认 123456">
          </div>
          <button type="submit" class="btn btn-primary btn-block">登录</button>
        </form>
        <div class="auth-switch">
          没有账号？<a data-switch="register">去注册</a>
        </div>
        <div style="margin-top:16px;padding:12px;background:#f9fafb;border-radius:8px;font-size:13px;color:#6b7280;">
          <strong>测试账号：</strong><br>
          zhang_san / 123456（张三）<br>
          li_si / 123456（李四）<br>
          wang_wu / 123456（王五）
        </div>
      </div>
    </div>
  `;
  document.querySelector("[data-switch]").onclick = () => navigate("register");
  document.getElementById("login-form").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      await API.post("/api/auth/login", {
        username: fd.get("username"),
        password: fd.get("password"),
      });
      await loadCurrentUser();
      toast("登录成功！", "success");
      navigate("home");
    } catch (err) { toast(err.message, "error"); }
  };
});

registerRoute("register", (app) => {
  app.innerHTML = `
    <div class="auth-wrapper">
      <div class="card">
        <h2>📝 注册</h2>
        <form id="reg-form">
          <div class="form-group">
            <label>用户名（英文，唯一）</label>
            <input name="username" required placeholder="例如 xiao_ming">
          </div>
          <div class="form-group">
            <label>昵称</label>
            <input name="nickname" required placeholder="显示给邻居看的名字">
          </div>
          <div class="form-group">
            <label>密码（至少 6 位）</label>
            <input name="password" type="password" required minlength="6">
          </div>
          <button type="submit" class="btn btn-primary btn-block">注册并登录</button>
        </form>
        <div class="auth-switch">
          已有账号？<a data-switch="login">去登录</a>
        </div>
      </div>
    </div>
  `;
  document.querySelector("[data-switch]").onclick = () => navigate("login");
  document.getElementById("reg-form").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      await API.post("/api/auth/register", {
        username: fd.get("username"),
        nickname: fd.get("nickname"),
        password: fd.get("password"),
      });
      await loadCurrentUser();
      toast("注册成功！", "success");
      navigate("home");
    } catch (err) { toast(err.message, "error"); }
  };
});

// ========== Favorites ==========
registerRoute("favorites", (app) => {
  if (!requireLogin()) return;
  app.innerHTML = `
    <button class="back-btn">← 返回</button>
    <div class="page-header"><h2>❤️ 我的收藏</h2></div>
    <div id="fav-grid" class="grid"><div class="empty-state">加载中...</div></div>
  `;
  app.querySelector(".back-btn").onclick = () => navigate("home");
  API.get("/api/favorites").then(d => {
    const grid = document.getElementById("fav-grid");
    if (!d.items.length) {
      grid.innerHTML = `<div class="empty-state"><div class="icon">💔</div><p>还没收藏任何物品，去逛逛吧~</p></div>`;
      return;
    }
    grid.innerHTML = d.items.map(item => `
      <div class="item-card" data-item-id="${item.id}">
        <div class="item-img">${itemImageHtml(item)}</div>
        <div class="item-body">
          <div class="item-title">${escapeHtml(item.title)}</div>
          <div class="item-price">${item.trade_type === "exchange" ? `<span class="exchange">🔄 换物</span>` : money(item.price)}</div>
          <div class="item-meta">
            <span class="tag">${escapeHtml(item.category)}</span>
            <span>by ${escapeHtml(item.owner_name)}</span>
          </div>
        </div>
      </div>
    `).join("");
    grid.querySelectorAll(".item-card").forEach(el => {
      el.onclick = () => navigate("item", { id: Number(el.dataset.itemId) });
    });
  }).catch(e => {
    document.getElementById("fav-grid").innerHTML = `<div class="empty-state" style="color:#ef4444">${escapeHtml(e.message)}</div>`;
  });
});

// ========== Transactions ==========
registerRoute("transactions", (app) => {
  if (!requireLogin()) return;
  app.innerHTML = `
    <button class="back-btn">← 返回</button>
    <div class="page-header"><h2>📋 我的交易</h2></div>
    <div class="tabs" id="tx-tabs">
      <div class="tab active" data-role="">全部</div>
      <div class="tab" data-role="buyer">我购买的</div>
      <div class="tab" data-role="seller">我卖出的</div>
    </div>
    <div id="tx-list"><div class="empty-state">加载中...</div></div>
  `;
  app.querySelector(".back-btn").onclick = () => navigate("home");

  async function load(role) {
    const list = document.getElementById("tx-list");
    list.innerHTML = '<div class="empty-state">加载中...</div>';
    try {
      const url = "/api/transactions" + (role ? "?role=" + role : "");
      const d = await API.get(url);
      if (!d.transactions.length) {
        list.innerHTML = `<div class="empty-state"><div class="icon">📭</div><p>还没有交易记录</p></div>`;
        return;
      }
      list.innerHTML = d.transactions.map(tx => `
        <div class="tx-card" data-id="${tx.id}">
          <div class="tx-row">
            <div class="tx-title">📦 ${escapeHtml(tx.item_title)}</div>
            ${statusBadge(tx.status)}
          </div>
          <div class="tx-meta">
            ${tx.trade_type === "sell"
              ? `<strong style="color:#ef4444;">${money(tx.offer_price)}</strong>（${tradeTypeLabel(tx.trade_type)}）`
              : `<strong style="color:#10b981;">换物：${escapeHtml(tx.offer_exchange || "-")}</strong>`
            }
            　|　买家：${escapeHtml(tx.buyer_name)}　|　卖家：${escapeHtml(tx.seller_name)}
            ${tx.buyer_id === currentUser.id ? '<span class="tag" style="margin-left:8px;">我是买家</span>' : '<span class="tag condition" style="margin-left:8px;">我是卖家</span>'}
          </div>
          <div class="tx-meta">创建：${formatTime(tx.created_at)}　·　更新：${formatTime(tx.updated_at)}</div>
        </div>
      `).join("");
      list.querySelectorAll(".tx-card").forEach(el => {
        el.onclick = () => navigate("transaction", { id: Number(el.dataset.id) });
      });
    } catch (e) {
      list.innerHTML = `<div class="empty-state" style="color:#ef4444">${escapeHtml(e.message)}</div>`;
    }
  }

  document.querySelectorAll("#tx-tabs .tab").forEach(t => {
    t.onclick = () => {
      document.querySelectorAll("#tx-tabs .tab").forEach(x => x.classList.remove("active"));
      t.classList.add("active");
      load(t.dataset.role);
    };
  });
  load("");
});

registerRoute("transaction", (app, data) => {
  if (!requireLogin()) return;
  app.innerHTML = `<button class="back-btn">← 返回交易列表</button>
    <div class="card"><div class="empty-state">加载中...</div></div>`;
  app.querySelector(".back-btn").onclick = () => navigate("transactions");

  API.get(`/api/transactions/${data.id}`).then(d => {
    const tx = d.transaction;
    const isBuyer = tx.buyer_id === currentUser.id;
    const isSeller = tx.seller_id === currentUser.id;
    const images = itemImagesArray(tx);

    const can = {
      confirm: isSeller && tx.status === "pending_confirm",
      complete: isSeller && tx.status === "confirmed",
      cancel: (tx.status === "pending_confirm") || (tx.status === "confirmed" && isBuyer),
    };

    app.innerHTML = `
      <button class="back-btn">← 返回交易列表</button>
      <div class="card">
        <div class="page-header">
          <h2>📋 交易详情 #${tx.id}</h2>
          ${statusBadge(tx.status)}
        </div>
        <div class="tx-detail-grid">
          <div class="tx-section">
            <div class="tx-section-title">物品</div>
            <div class="tx-section-value">
              <strong>${escapeHtml(tx.item_title)}</strong>
              <div style="font-weight:400;font-size:13px;color:#6b7280;margin-top:4px;">
                ${escapeHtml(tx.item_category)} · ${escapeHtml(tx.item_condition)}
              </div>
            </div>
          </div>
          <div class="tx-section">
            <div class="tx-section-title">交易方式</div>
            <div class="tx-section-value">
              ${tradeTypeLabel(tx.trade_type)}
              ${tx.trade_type === "sell"
                ? `：<strong style="color:#ef4444;">${money(tx.offer_price)}</strong>`
                : `：<strong style="color:#10b981;">${escapeHtml(tx.offer_exchange || "-")}</strong>`}
            </div>
          </div>
          <div class="tx-section">
            <div class="tx-section-title">${isBuyer ? "卖家" : "买家"}</div>
            <div class="tx-section-value">${escapeHtml(isBuyer ? tx.seller_name : tx.buyer_name)}</div>
          </div>
          <div class="tx-section">
            <div class="tx-section-title">时间</div>
            <div class="tx-section-value" style="font-size:13px;">
              创建：${formatTime(tx.created_at)}<br>
              更新：${formatTime(tx.updated_at)}
            </div>
          </div>
        </div>
        ${images.length ? `
          <div class="tx-section" style="margin-bottom:16px;">
            <div class="tx-section-title">物品图片</div>
            <div class="image-preview">
              ${images.map(img => `<div class="img-box"><img src="/images/${img}" alt=""></div>`).join("")}
            </div>
          </div>` : ""}
        <div class="tx-section">
          <div class="tx-section-title">物品描述</div>
          <div class="tx-section-value" style="white-space:pre-wrap;font-weight:400;font-size:14px;">${escapeHtml(tx.item_description)}</div>
        </div>

        <div class="tx-actions" style="margin-top:20px;">
          ${can.confirm ? `<button class="btn btn-success" id="btn-confirm">✅ 确认交易</button>` : ""}
          ${can.complete ? `<button class="btn btn-success" id="btn-complete">🎉 确认完成</button>` : ""}
          ${can.cancel ? `<button class="btn btn-danger" id="btn-cancel">❌ 取消交易</button>` : ""}
          ${isBuyer && tx.status !== "cancelled" ? `<button class="btn btn-secondary" id="btn-msg">💬 联系卖家</button>` : ""}
          ${isSeller && tx.status !== "cancelled" ? `<button class="btn btn-secondary" id="btn-msg">💬 联系买家</button>` : ""}
        </div>
      </div>

      <div class="card">
        <h3 style="margin-bottom:16px;">⭐ 评价区</h3>
        ${tx.status === "completed" ? `
          ${!tx.my_review ? renderReviewForm(tx.id, isBuyer ? tx.seller_id : tx.buyer_id, isBuyer ? tx.seller_name : tx.buyer_name) : `
            <div class="review-card">
              <div class="review-head">
                <span class="review-name">我的评价</span>
                <span class="stars">${"★".repeat(tx.my_review.rating)}${"☆".repeat(5-tx.my_review.rating)}</span>
              </div>
              <div class="review-text">${escapeHtml(tx.my_review.comment || "（无文字评价）")}</div>
              <div style="color:#9ca3af;font-size:12px;margin-top:4px;">${formatTime(tx.my_review.created_at)}</div>
            </div>`}
          ${tx.other_review ? `
            <div class="review-card">
              <div class="review-head">
                <span class="review-name">对方评价 (${escapeHtml(tx.other_review.reviewer_name)})</span>
                <span class="stars">${"★".repeat(tx.other_review.rating)}${"☆".repeat(5-tx.other_review.rating)}</span>
              </div>
              <div class="review-text">${escapeHtml(tx.other_review.comment || "（无文字评价）")}</div>
              <div style="color:#9ca3af;font-size:12px;margin-top:4px;">${formatTime(tx.other_review.created_at)}</div>
            </div>` : `<div style="color:#6b7280;padding:12px;background:#f9fafb;border-radius:8px;font-size:13px;">对方暂未评价</div>`}
        ` : `<div style="color:#6b7280;padding:12px;background:#f9fafb;border-radius:8px;font-size:13px;">交易完成后可互相评价</div>`}
      </div>
    `;
    app.querySelector(".back-btn").onclick = () => navigate("transactions");

    const go = async (st) => {
      try {
        await API.post(`/api/transactions/${data.id}/status`, { status: st });
        toast("操作成功！", "success");
        navigate("transaction", { id: data.id });
      } catch (e) { toast(e.message, "error"); }
    };
    const bc = document.getElementById("btn-confirm");
    if (bc) bc.onclick = () => go("confirmed");
    const bcp = document.getElementById("btn-complete");
    if (bcp) bcp.onclick = () => go("completed");
    const bcan = document.getElementById("btn-cancel");
    if (bcan) bcan.onclick = () => go("cancelled");
    const bm = document.getElementById("btn-msg");
    if (bm) bm.onclick = () => openMessageModal(
      isBuyer ? tx.seller_id : tx.buyer_id,
      isBuyer ? tx.seller_name : tx.buyer_name,
      tx.item_id, tx.item_title
    );

    const rform = document.getElementById("review-form");
    if (rform) {
      let rating = 0;
      const stars = rform.querySelectorAll(".rating-input span");
      stars.forEach(s => {
        s.onmouseenter = () => stars.forEach((x, i) => x.textContent = i < Number(s.dataset.v) ? "★" : "☆");
        s.onmouseleave = () => stars.forEach((x, i) => x.textContent = i < rating ? "★" : "☆");
        s.onclick = () => {
          rating = Number(s.dataset.v);
          stars.forEach((x, i) => x.textContent = i < rating ? "★" : "☆");
          rform.dataset.rating = rating;
        };
      });
      rform.onsubmit = async (e) => {
        e.preventDefault();
        const r = Number(rform.dataset.rating) || 0;
        if (!r) { toast("请先打星", "error"); return; }
        const comment = rform.querySelector("textarea").value;
        try {
          await API.post("/api/reviews", {
            transaction_id: data.id, rating: r, comment,
          });
          toast("评价已提交！", "success");
          navigate("transaction", { id: data.id });
        } catch (err) { toast(err.message, "error"); }
      };
    }
  }).catch(e => {
    app.innerHTML = `<div class="card"><h3>出错了</h3><p style="color:#ef4444">${escapeHtml(e.message)}</p></div>`;
  });
});

function renderReviewForm(txId, revieweeId, revieweeName) {
  return `
    <form id="review-form" style="margin-bottom:16px;padding:14px;background:#fafbff;border-radius:8px;">
      <div class="form-group" style="margin-bottom:8px;">
        <label>评价 ${escapeHtml(revieweeName)}</label>
        <div class="rating-input">
          ${[1,2,3,4,5].map(v => `<span data-v="${v}">☆</span>`).join("")}
        </div>
      </div>
      <div class="form-group" style="margin-bottom:12px;">
        <textarea placeholder="说点什么吧（选填）" maxlength="200"></textarea>
      </div>
      <button type="submit" class="btn btn-primary btn-sm">提交评价</button>
    </form>
  `;
}

// ========== Messages ==========
let activeConv = null;
registerRoute("messages", (app) => {
  if (!requireLogin()) return;
  activeConv = null;
  app.innerHTML = `
    <button class="back-btn">← 返回</button>
    <div class="page-header"><h2>💬 私信</h2></div>
    <div class="messages-container">
      <div class="conv-list" id="conv-list"><div class="empty-state" style="padding:30px;">加载中...</div></div>
      <div class="chat-area">
        <div class="chat-header" id="chat-header">选择一个对话开始聊天</div>
        <div class="chat-body" id="chat-body"></div>
        <div class="chat-input" id="chat-input" style="display:none;">
          <input id="msg-input" placeholder="输入消息..." />
          <button class="btn btn-primary" id="btn-send">发送</button>
        </div>
      </div>
    </div>
  `;
  app.querySelector(".back-btn").onclick = () => navigate("home");
  loadConversations();

  function loadConversations() {
    API.get("/api/messages").then(d => {
      const list = document.getElementById("conv-list");
      if (!d.conversations || !d.conversations.length) {
        list.innerHTML = `<div class="empty-state" style="padding:30px;"><div class="icon" style="font-size:40px;">💭</div><p>还没有私信记录</p></div>`;
        return;
      }
      list.innerHTML = d.conversations.map(c => `
        <div class="conv-item ${activeConv === c.other_id ? "active" : ""}" data-id="${c.other_id}" data-name="${escapeHtml(c.other_name)}">
          <div class="conv-name">👤 ${escapeHtml(c.other_name)}</div>
          <div class="conv-count">${c.msg_count} 条消息 · ${formatTime(c.last_time)}</div>
        </div>
      `).join("");
      list.querySelectorAll(".conv-item").forEach(el => {
        el.onclick = () => openConversation(Number(el.dataset.id), el.dataset.name);
      });
    });
  }

  window._loadConversations = loadConversations;

  function openConversation(otherId, otherName) {
    activeConv = otherId;
    document.querySelectorAll(".conv-item").forEach(el => {
      el.classList.toggle("active", Number(el.dataset.id) === otherId);
    });
    document.getElementById("chat-header").innerHTML = `
      <span>与 <strong>${escapeHtml(otherName)}</strong> 的对话</span>
      <button class="btn btn-sm btn-secondary" id="btn-refresh">刷新</button>
    `;
    document.getElementById("btn-refresh").onclick = () => loadMessages(otherId, otherName);
    document.getElementById("chat-input").style.display = "flex";
    loadMessages(otherId, otherName);
  }

  function loadMessages(otherId, otherName) {
    API.get(`/api/messages?other_id=${otherId}`).then(d => {
      const body = document.getElementById("chat-body");
      if (!d.messages.length) {
        body.innerHTML = `<div class="empty-state" style="padding:20px;">开始聊天吧~</div>`;
      } else {
        body.innerHTML = d.messages.map(m => {
          const sent = m.sender_id === currentUser.id;
          return `<div class="msg ${sent ? "sent" : "received"}">
            ${escapeHtml(m.content)}
            <div class="msg-time">${formatTime(m.created_at)}</div>
          </div>`;
        }).join("");
        body.scrollTop = body.scrollHeight;
      }
      const inp = document.getElementById("msg-input");
      const bs = document.getElementById("btn-send");
      bs.onclick = sendMsg;
      inp.onkeydown = (e) => { if (e.key === "Enter") sendMsg(); };
      function sendMsg() {
        const txt = inp.value.trim();
        if (!txt) return;
        API.post("/api/messages", {
          receiver_id: otherId, content: txt,
        }).then(() => {
          inp.value = "";
          loadMessages(otherId, otherName);
          loadConversations();
        }).catch(e => toast(e.message, "error"));
      }
    }).catch(e => toast(e.message, "error"));
  }
});

// ========== Modals ==========
function closeModal() {
  document.getElementById("modal").classList.add("hidden");
}
document.getElementById("modal").addEventListener("click", (e) => {
  if (e.target.id === "modal") closeModal();
});

function openMessageModal(otherId, otherName, itemId = null, itemTitle = null) {
  if (!requireLogin()) return;
  const mc = document.getElementById("modal-content");
  mc.innerHTML = `
    <div class="modal-header">
      <h3>💬 私信 ${escapeHtml(otherName)}</h3>
      <button class="modal-close">&times;</button>
    </div>
    <div id="mm-body">
      ${itemTitle ? `<div style="padding:10px;background:#eef2ff;border-radius:8px;margin-bottom:14px;font-size:13px;">
        关联物品：<strong>${escapeHtml(itemTitle)}</strong>
      </div>` : ""}
      <div id="mm-list" style="max-height:300px;overflow-y:auto;padding:10px;background:#fafbff;border-radius:8px;margin-bottom:14px;">
        <div style="color:#9ca3af;text-align:center;padding:20px;">正在加载...</div>
      </div>
      <div style="display:flex;gap:8px;">
        <input id="mm-input" style="flex:1;padding:10px 12px;border:1px solid #d1d5db;border-radius:8px;font-size:14px;" placeholder="输入消息..." />
        <button class="btn btn-primary" id="mm-send">发送</button>
      </div>
    </div>
  `;
  document.getElementById("modal").classList.remove("hidden");
  mc.querySelector(".modal-close").onclick = closeModal;

  API.get(`/api/messages?other_id=${otherId}`).then(d => {
    const list = document.getElementById("mm-list");
    if (!d.messages.length) {
      list.innerHTML = `<div style="color:#9ca3af;text-align:center;padding:20px;">还没有消息，打个招呼吧~</div>`;
    } else {
      list.innerHTML = d.messages.map(m => {
        const sent = m.sender_id === currentUser.id;
        return `<div style="margin-bottom:10px;text-align:${sent ? "right" : "left"};">
          <div style="display:inline-block;max-width:70%;padding:8px 12px;border-radius:8px;
            background:${sent ? "#6366f1;color:#fff;" : "#fff;border:1px solid #e5e7eb;"};
            font-size:13px;word-wrap:break-word;">
            ${escapeHtml(m.content)}
            <div style="font-size:10px;opacity:0.7;margin-top:4px;">${formatTime(m.created_at)}</div>
          </div>
        </div>`;
      }).join("");
      list.scrollTop = list.scrollHeight;
    }
  }).catch(e => {
    document.getElementById("mm-list").innerHTML = `<div style="color:#ef4444;text-align:center;padding:20px;">${escapeHtml(e.message)}</div>`;
  });

  const inp = document.getElementById("mm-input");
  function send() {
    const txt = inp.value.trim();
    if (!txt) return;
    API.post("/api/messages", {
      receiver_id: otherId, content: txt, item_id: itemId || null,
    }).then(() => {
      inp.value = "";
      openMessageModal(otherId, otherName, itemId, itemTitle);
    }).catch(e => toast(e.message, "error"));
  }
  document.getElementById("mm-send").onclick = send;
  inp.onkeydown = (e) => { if (e.key === "Enter") send(); };
}

function openOrderModal(item) {
  if (!requireLogin()) return;
  const mc = document.getElementById("modal-content");
  const canSell = item.trade_type === "sell" || item.trade_type === "both";
  const canEx = item.trade_type === "exchange" || item.trade_type === "both";
  const defaultType = canSell ? "sell" : "exchange";

  mc.innerHTML = `
    <div class="modal-header">
      <h3>🛒 下单 - ${escapeHtml(item.title)}</h3>
      <button class="modal-close">&times;</button>
    </div>
    <form id="order-form">
      <div class="form-group">
        <label>交易方式</label>
        <select name="trade_type" id="o-tt">
          ${canSell ? `<option value="sell">购买 ${money(item.price)}</option>` : ""}
          ${canEx ? `<option value="exchange" ${!canSell ? "selected" : ""}>以物换物</option>` : ""}
        </select>
      </div>
      <div class="form-group" id="o-price-group">
        <label>出价（元）</label>
        <input name="offer_price" type="number" step="0.01" min="0" value="${item.price || 0}">
        <div style="font-size:12px;color:#6b7280;margin-top:4px;">卖家标价：${money(item.price)}</div>
      </div>
      <div class="form-group" id="o-ex-group" style="display:none;">
        <label>我想用来换</label>
        <input name="offer_exchange" placeholder="请说明用什么换，例如：华为手环">
        ${item.want_exchange ? `<div style="font-size:12px;color:#10b981;margin-top:4px;">卖家想换：${escapeHtml(item.want_exchange)}</div>` : ""}
      </div>
      <button type="submit" class="btn btn-primary btn-block">提交订单</button>
    </form>
  `;
  document.getElementById("modal").classList.remove("hidden");
  mc.querySelector(".modal-close").onclick = closeModal;

  const tt = document.getElementById("o-tt");
  const pg = document.getElementById("o-price-group");
  const eg = document.getElementById("o-ex-group");
  function toggle() {
    const t = tt.value;
    pg.style.display = t === "sell" ? "block" : "none";
    eg.style.display = t === "exchange" ? "block" : "none";
  }
  tt.onchange = toggle;
  toggle();

  document.getElementById("order-form").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = { item_id: item.id, trade_type: fd.get("trade_type") };
    if (payload.trade_type === "sell") {
      payload.offer_price = Number(fd.get("offer_price"));
    } else {
      payload.offer_exchange = fd.get("offer_exchange");
    }
    try {
      const d = await API.post("/api/transactions", payload);
      closeModal();
      toast("订单已提交，等待卖家确认！", "success");
      navigate("transaction", { id: d.transaction.id });
    } catch (err) { toast(err.message, "error"); }
  };
}

// ========== Boot ==========
(async function boot() {
  try { meta = (await API.get("/api/meta")) || meta; } catch (e) {}
  await loadCurrentUser();

  // Determine initial route from query params or default home
  const item = new URLSearchParams(location.search).get("item");
  if (item) {
    history.replaceState({ route: "item", data: { id: Number(item) } }, "", location.pathname);
    renderRoute("item", { id: Number(item) });
  } else {
    renderRoute("home");
  }
})();
