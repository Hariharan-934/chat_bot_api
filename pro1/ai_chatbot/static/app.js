const form = document.getElementById("chat-form");
const messageInput = document.getElementById("message");
const chatEl = document.getElementById("chat");
const sendBtn = document.getElementById("send-btn");
const statusEl = document.getElementById("status");

const authPanel = document.getElementById("auth-panel");
const userPanel = document.getElementById("user-panel");
const sideActions = document.getElementById("side-actions");
const conversationPanel = document.getElementById("conversation-panel");
const adminPanelBtn = document.getElementById("admin-panel-btn");
const usernameLabel = document.getElementById("username-label");
const logoutBtn = document.getElementById("logout-btn");
const clearHistoryBtn = document.getElementById("clear-history-btn");

const loginForm = document.getElementById("login-form");
const registerForm = document.getElementById("register-form");
const forgotForm = document.getElementById("forgot-form");
const goRegisterBtn = document.getElementById("go-register-btn");
const goLoginBtn = document.getElementById("go-login-btn");
const goForgotBtn = document.getElementById("go-forgot-btn");
const goLoginFromForgotBtn = document.getElementById("go-login-from-forgot-btn");
const resetPasswordBtn = document.getElementById("reset-password-btn");

const themeToggleBtn = document.getElementById("theme-toggle");
const themeToggleLabel = document.getElementById("theme-toggle-label");
const sidebarOpenBtn = document.getElementById("sidebar-open");
const sidebarCloseBtn = document.getElementById("sidebar-close");
const appShell = document.querySelector(".app-shell");

const conversationListEl = document.getElementById("conversation-list");
const newConversationBtn = document.getElementById("new-conversation-btn");
const historySearchInput = document.getElementById("history-search-input");
const historySearchBtn = document.getElementById("history-search-btn");

let currentUser = null;
let activeTheme = "light";
let currentConversationId = null;
let conversations = [];

function setStatus(message) {
  statusEl.textContent = message || "";
}

function isErrorBubbleText(content) {
  return typeof content === "string" && /^Error:/i.test(content.trim());
}

function appendMessage(role, content) {
  if (isErrorBubbleText(content)) {
    setStatus(content.replace(/^Error:\s*/i, "").trim());
    return null;
  }
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  div.textContent = content;
  chatEl.appendChild(div);
  chatEl.scrollTop = chatEl.scrollHeight;
  return div;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function typeAssistantMessage(content) {
  const bubble = appendMessage("assistant", "");
  bubble.classList.add("typing-live");
  const text = content || "";
  const targetMs = 1900;
  const steps = Math.max(1, Math.min(text.length, 70));
  const chunkSize = Math.max(1, Math.ceil(text.length / steps));
  const delayMs = Math.max(1, Math.floor(targetMs / steps));

  for (let i = 0; i < text.length; i += chunkSize) {
    bubble.textContent += text.slice(i, i + chunkSize);
    chatEl.scrollTop = chatEl.scrollHeight;
    await sleep(delayMs);
  }
  bubble.classList.remove("typing-live");
  chatEl.scrollTop = chatEl.scrollHeight;
}

function resetChat() {
  chatEl.innerHTML = "";
}

function setAuthMode(mode) {
  loginForm.classList.toggle("hidden", mode !== "login");
  registerForm.classList.toggle("hidden", mode !== "register");
  forgotForm.classList.toggle("hidden", mode !== "forgot");
}

function setTheme(theme) {
  activeTheme = theme === "dark" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", activeTheme);
  localStorage.setItem("chatbot_theme", activeTheme);
  const isDark = activeTheme === "dark";
  themeToggleBtn.classList.toggle("is-dark", isDark);
  themeToggleBtn.setAttribute("aria-pressed", String(isDark));
  themeToggleLabel.textContent = isDark ? "Light" : "Dark";
}

function setSidebarOpen(isOpen) {
  appShell.classList.toggle("sidebar-open", isOpen);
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

  const responseClone = response.clone();
  let payload = {};
  let rawText = "";
  try {
    payload = await response.json();
  } catch {
    try {
      rawText = await responseClone.text();
    } catch {
      rawText = "";
    }
    payload = {};
  }

  if (!response.ok) {
    let detail = "";
    if (typeof payload.detail === "string") {
      detail = payload.detail;
    } else if (Array.isArray(payload.detail) && payload.detail.length > 0) {
      detail = payload.detail.map((d) => d.msg || "Invalid input").join("; ");
    } else if (payload.detail) {
      detail = JSON.stringify(payload.detail);
    } else if (rawText) {
      detail = rawText.slice(0, 400);
    }
    if (!detail) {
      detail = `Request failed (HTTP ${response.status})`;
    }
    throw new Error(detail);
  }

  return payload;
}

function renderConversationList() {
  conversationListEl.innerHTML = "";
  for (const convo of conversations) {
    const li = document.createElement("li");
    li.className = "conversation-item";
    if (convo.id === currentConversationId) {
      li.classList.add("active");
    }

    const titleBtn = document.createElement("button");
    titleBtn.className = "conversation-title-btn";
    titleBtn.textContent = convo.title;
    titleBtn.addEventListener("click", () => selectConversation(convo.id));

    const renameBtn = document.createElement("button");
    renameBtn.className = "mini-btn";
    renameBtn.type = "button";
    renameBtn.title = "Rename conversation";
    renameBtn.setAttribute("aria-label", "Rename conversation");
    renameBtn.innerHTML = `
      <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <path d="M3 17.25V21h3.75L17.8 9.94l-3.75-3.75L3 17.25zm14.71-9.04a1 1 0 0 0 0-1.41l-1.5-1.5a1 1 0 0 0-1.41 0l-1.13 1.13 3.75 3.75 1.29-1.97z"></path>
      </svg>
    `;
    renameBtn.addEventListener("click", async () => {
      const newTitle = prompt("Rename conversation", convo.title);
      if (!newTitle || !newTitle.trim()) {
        return;
      }
      try {
        await api(`/api/conversations/${convo.id}/rename`, {
          method: "POST",
          body: JSON.stringify({ title: newTitle.trim() }),
        });
        await loadConversations(convo.id);
      } catch (error) {
        setStatus(error.message);
      }
    });

    const deleteBtn = document.createElement("button");
    deleteBtn.className = "mini-btn";
    deleteBtn.type = "button";
    deleteBtn.title = "Delete conversation";
    deleteBtn.setAttribute("aria-label", "Delete conversation");
    deleteBtn.innerHTML = `
      <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <path d="M9 3h6l1 2h4v2H4V5h4l1-2zm1 6h2v9h-2V9zm4 0h2v9h-2V9zM7 9h2v9H7V9z"></path>
      </svg>
    `;
    deleteBtn.addEventListener("click", async () => {
      if (!confirm("Delete this conversation and all messages?")) {
        return;
      }
      try {
        await api(`/api/conversations/${convo.id}`, { method: "DELETE" });
        await loadConversations();
      } catch (error) {
        setStatus(error.message);
      }
    });

    li.appendChild(titleBtn);
    li.appendChild(renameBtn);
    li.appendChild(deleteBtn);
    conversationListEl.appendChild(li);
  }
}

async function loadConversations(preferredId = null) {
  const data = await api("/api/conversations", { method: "GET" });
  conversations = data.conversations || [];
  if (!conversations.length) {
    currentConversationId = null;
    renderConversationList();
    return;
  }

  const existsPreferred = preferredId && conversations.some((c) => c.id === preferredId);
  const existsCurrent = currentConversationId && conversations.some((c) => c.id === currentConversationId);

  if (existsPreferred) {
    currentConversationId = preferredId;
  } else if (!existsCurrent) {
    currentConversationId = conversations[0].id;
  }

  renderConversationList();
  await loadHistory();
}

async function selectConversation(conversationId) {
  currentConversationId = conversationId;
  renderConversationList();
  await loadHistory();
}

async function loadHistory() {
  if (!currentConversationId) {
    resetChat();
    appendMessage("assistant", "Create a conversation to begin.");
    return;
  }

  const data = await api(`/api/history?conversation_id=${currentConversationId}`);
  resetChat();
  if (!data.messages.length) {
    appendMessage("assistant", "Hello! Ask me anything.");
    return;
  }
  for (const message of data.messages) {
    if (isErrorBubbleText(message.content)) {
      continue;
    }
    appendMessage(message.role, message.content);
  }
}

async function searchHistory() {
  const query = historySearchInput.value.trim();
  if (!query || !currentConversationId) {
    return;
  }

  try {
    const data = await api(
      `/api/history/search?q=${encodeURIComponent(query)}&conversation_id=${currentConversationId}`,
      { method: "GET" }
    );
    resetChat();
    if (!data.results.length) {
      appendMessage("assistant", "No matches found.");
      return;
    }
    for (const row of data.results.slice().reverse()) {
      if (isErrorBubbleText(row.content)) {
        continue;
      }
      appendMessage(row.role, row.content);
    }
    setStatus(`Found ${data.results.length} matches`);
  } catch (error) {
    setStatus(error.message);
  }
}

async function initializeUserWorkspace() {
  conversationPanel.classList.remove("hidden");
  await loadConversations();
}

function setAuthUI(user) {
  currentUser = user;
  const loggedIn = Boolean(user);
  authPanel.classList.toggle("hidden", loggedIn);
  userPanel.classList.toggle("hidden", !loggedIn);
  sideActions.classList.toggle("hidden", !loggedIn);
  conversationPanel.classList.toggle("hidden", !loggedIn);
  form.classList.toggle("hidden", !loggedIn);
  chatEl.classList.toggle("hidden", !loggedIn);

  if (loggedIn) {
    usernameLabel.textContent = `@${user.username}`;
    adminPanelBtn.classList.toggle("hidden", !user.is_admin);
    messageInput.disabled = false;
    sendBtn.disabled = false;
  } else {
    usernameLabel.textContent = "";
    adminPanelBtn.classList.add("hidden");
    messageInput.disabled = true;
    sendBtn.disabled = true;
    setSidebarOpen(false);
    currentConversationId = null;
    conversations = [];
    conversationListEl.innerHTML = "";
    historySearchInput.value = "";
    resetChat();
    appendMessage("assistant", "Log in or register to start chatting.");
  }
}

async function refreshSession() {
  try {
    const me = await api("/api/auth/me", { method: "GET" });
    setAuthUI(me);
    await initializeUserWorkspace();
  } catch {
    setAuthUI(null);
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const username = document.getElementById("login-username").value.trim();
  const password = document.getElementById("login-password").value;

  try {
    const user = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    setStatus("Logged in");
    setAuthUI(user);
    await initializeUserWorkspace();
    loginForm.reset();
  } catch (error) {
    setStatus(error.message);
  }
});

registerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const username = document.getElementById("register-username").value.trim();
  const password = document.getElementById("register-password").value;

  try {
    const user = await api("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    setStatus("Account created");
    setAuthUI(user);
    await initializeUserWorkspace();
    registerForm.reset();
  } catch (error) {
    setStatus(error.message);
  }
});

forgotForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const username = document.getElementById("forgot-username").value.trim();
  try {
    const payload = await api("/api/auth/forgot-password", {
      method: "POST",
      body: JSON.stringify({ username }),
    });
    if (payload.reset_token) {
      document.getElementById("reset-token").value = payload.reset_token;
      setStatus(`Reset token generated: ${payload.reset_token}`);
    } else {
      setStatus("If account exists, reset token has been generated.");
    }
  } catch (error) {
    setStatus(error.message);
  }
});

resetPasswordBtn.addEventListener("click", async () => {
  const username = document.getElementById("forgot-username").value.trim();
  const token = document.getElementById("reset-token").value.trim();
  const newPassword = document.getElementById("reset-password").value;
  if (!username || !token || !newPassword) {
    setStatus("Enter username, token, and new password.");
    return;
  }

  try {
    await api("/api/auth/reset-password", {
      method: "POST",
      body: JSON.stringify({ username, token, new_password: newPassword }),
    });
    setStatus("Password reset successful. Please login.");
    setAuthMode("login");
  } catch (error) {
    setStatus(error.message);
  }
});

goLoginBtn.addEventListener("click", () => {
  setStatus("");
  setAuthMode("login");
});

goRegisterBtn.addEventListener("click", () => {
  setStatus("");
  setAuthMode("register");
});

goForgotBtn.addEventListener("click", () => {
  setStatus("");
  setAuthMode("forgot");
});

goLoginFromForgotBtn.addEventListener("click", () => {
  setStatus("");
  setAuthMode("login");
});

logoutBtn.addEventListener("click", async () => {
  try {
    await api("/api/auth/logout", { method: "POST", body: "{}" });
  } finally {
    setStatus("Logged out");
    setAuthUI(null);
  }
});

clearHistoryBtn.addEventListener("click", async () => {
  if (!currentConversationId) {
    return;
  }
  try {
    await api(`/api/history/clear?conversation_id=${currentConversationId}`, { method: "POST", body: "{}" });
    await loadHistory();
    await loadConversations(currentConversationId);
    setStatus("Conversation history cleared");
  } catch (error) {
    setStatus(error.message);
  }
});

newConversationBtn.addEventListener("click", async () => {
  try {
    const created = await api("/api/conversations", {
      method: "POST",
      body: JSON.stringify({ title: "New Chat" }),
    });
    await loadConversations(created.id);
    setStatus("New conversation created");
  } catch (error) {
    setStatus(error.message);
  }
});

historySearchBtn.addEventListener("click", async () => {
  await searchHistory();
});

historySearchInput.addEventListener("keydown", async (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    await searchHistory();
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const message = messageInput.value.trim();
  if (!message || !currentUser || !currentConversationId) {
    return;
  }

  appendMessage("user", message);
  messageInput.value = "";
  sendBtn.disabled = true;
  const typingEl = appendMessage("assistant typing", "");

  try {
    const payload = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message, conversation_id: currentConversationId }),
    });
    typingEl.remove();
    await typeAssistantMessage(payload.reply);
    await loadConversations(currentConversationId);
    setStatus("");
  } catch (error) {
    typingEl.remove();
    setStatus(error.message);
  } finally {
    sendBtn.disabled = false;
    messageInput.focus();
  }
});

messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

themeToggleBtn.addEventListener("click", () => {
  setTheme(activeTheme === "dark" ? "light" : "dark");
});

sidebarOpenBtn.addEventListener("click", () => {
  setSidebarOpen(true);
});

sidebarCloseBtn.addEventListener("click", () => {
  setSidebarOpen(false);
});

adminPanelBtn.addEventListener("click", () => {
  window.location.href = "/admin";
});

setAuthUI(null);
setAuthMode("login");
setTheme(localStorage.getItem("chatbot_theme") || "light");
setSidebarOpen(false);
refreshSession();
