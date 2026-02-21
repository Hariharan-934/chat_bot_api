const usersBody = document.getElementById("users-body");
const historyTitle = document.getElementById("history-title");
const historyBox = document.getElementById("history-box");
const clearHistoryBtn = document.getElementById("clear-user-history-btn");
const statusEl = document.getElementById("status");
const refreshBtn = document.getElementById("refresh-btn");
const backBtn = document.getElementById("back-btn");
const metricUsers = document.getElementById("metric-users");
const metricMessages = document.getElementById("metric-messages");
const metricActiveUsers = document.getElementById("metric-active-users");
const metricLatency = document.getElementById("metric-latency");
const dailyList = document.getElementById("daily-list");
const topUsersList = document.getElementById("top-users-list");

let selectedUserId = null;

function setStatus(message) {
  statusEl.textContent = message || "";
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    credentials: "include",
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });

  let payload = {};
  try {
    payload = await response.json();
  } catch {
    payload = {};
  }

  if (!response.ok) {
    const detail = typeof payload.detail === "string" ? payload.detail : "Request failed";
    throw new Error(detail);
  }

  return payload;
}

function renderUsers(users) {
  usersBody.innerHTML = "";
  for (const user of users) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${user.username}</td>
      <td>${user.is_admin ? "admin" : "user"}</td>
      <td>${user.message_count}</td>
      <td><button data-user-id="${user.id}">View</button></td>
    `;
    const btn = tr.querySelector("button");
    btn.addEventListener("click", () => loadUserHistory(user.id, user.username));
    usersBody.appendChild(tr);
  }
}

function renderMessages(messages) {
  historyBox.innerHTML = "";
  if (!messages.length) {
    historyBox.textContent = "No messages for this user.";
    return;
  }

  for (const message of messages) {
    const item = document.createElement("div");
    item.className = `history-msg ${message.role}`;
    item.innerHTML = `
      <div class="history-role">${message.role}</div>
      <div>${message.content}</div>
    `;
    historyBox.appendChild(item);
  }
}

async function loadUsers() {
  const data = await api("/api/admin/users");
  renderUsers(data.users);
}

function renderAnalytics(data) {
  const totals = data.totals || {};
  metricUsers.textContent = String(totals.users ?? 0);
  metricMessages.textContent = String(totals.messages ?? 0);
  metricActiveUsers.textContent = String(totals.active_24h_users ?? 0);
  metricLatency.textContent = `${totals.avg_latency_ms ?? 0} ms`;

  dailyList.innerHTML = "";
  for (const row of data.daily_activity || []) {
    const li = document.createElement("li");
    li.innerHTML = `<span>${row.day}</span><span>${row.total}</span>`;
    dailyList.appendChild(li);
  }
  if (!dailyList.children.length) {
    const li = document.createElement("li");
    li.innerHTML = "<span>No activity</span><span>0</span>";
    dailyList.appendChild(li);
  }

  topUsersList.innerHTML = "";
  for (const row of data.top_users || []) {
    const li = document.createElement("li");
    li.innerHTML = `<span>@${row.username}</span><span>${row.message_count}</span>`;
    topUsersList.appendChild(li);
  }
  if (!topUsersList.children.length) {
    const li = document.createElement("li");
    li.innerHTML = "<span>No users</span><span>0</span>";
    topUsersList.appendChild(li);
  }
}

async function loadAnalytics() {
  const data = await api("/api/admin/analytics");
  renderAnalytics(data);
}

async function loadUserHistory(userId, username) {
  const data = await api(`/api/admin/history/${userId}`);
  selectedUserId = userId;
  historyTitle.textContent = `History: ${username}`;
  clearHistoryBtn.disabled = false;
  renderMessages(data.messages);
}

clearHistoryBtn.addEventListener("click", async () => {
  if (!selectedUserId) {
    return;
  }
  try {
    await api(`/api/admin/history/${selectedUserId}/clear`, { method: "POST", body: "{}" });
    await loadUserHistory(selectedUserId, historyTitle.textContent.replace("History: ", ""));
    await loadUsers();
    await loadAnalytics();
    setStatus("History cleared");
  } catch (error) {
    setStatus(error.message);
  }
});

refreshBtn.addEventListener("click", async () => {
  try {
    await loadUsers();
    await loadAnalytics();
    setStatus("Refreshed");
  } catch (error) {
    setStatus(error.message);
  }
});

backBtn.addEventListener("click", () => {
  window.location.href = "/";
});

(async function init() {
  try {
    const me = await api("/api/auth/me");
    if (!me.is_admin) {
      throw new Error("Admin access required");
    }
    await loadUsers();
    await loadAnalytics();
    setStatus("");
  } catch (error) {
    setStatus(error.message);
    historyBox.textContent = "Access denied. Log in as admin.";
  }
})();
