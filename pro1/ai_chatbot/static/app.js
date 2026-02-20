const form = document.getElementById("chat-form");
const messageInput = document.getElementById("message");
const chatEl = document.getElementById("chat");
const sendBtn = document.getElementById("send-btn");
const statusEl = document.getElementById("status");

const authPanel = document.getElementById("auth-panel");
const userPanel = document.getElementById("user-panel");
const sideActions = document.getElementById("side-actions");
const adminPanelBtn = document.getElementById("admin-panel-btn");
const usernameLabel = document.getElementById("username-label");
const logoutBtn = document.getElementById("logout-btn");
const clearHistoryBtn = document.getElementById("clear-history-btn");

const loginForm = document.getElementById("login-form");
const registerForm = document.getElementById("register-form");
const showLoginBtn = document.getElementById("show-login-btn");
const showRegisterBtn = document.getElementById("show-register-btn");
const themeToggleBtn = document.getElementById("theme-toggle");
const themeToggleLabel = document.getElementById("theme-toggle-label");
const sidebarOpenBtn = document.getElementById("sidebar-open");
const sidebarCloseBtn = document.getElementById("sidebar-close");
const appShell = document.querySelector(".app-shell");

let currentUser = null;
let activeTheme = "light";

function setStatus(message) {
  statusEl.textContent = message || "";
}

function appendMessage(role, content) {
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

function setAuthUI(user) {
  currentUser = user;
  const loggedIn = Boolean(user);
  authPanel.classList.toggle("hidden", loggedIn);
  userPanel.classList.toggle("hidden", !loggedIn);
  sideActions.classList.toggle("hidden", !loggedIn);
  form.classList.toggle("hidden", !loggedIn);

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
    resetChat();
    appendMessage("assistant", "Log in or register to start chatting.");
  }
}

function setAuthMode(mode) {
  const loginMode = mode === "login";
  loginForm.classList.toggle("hidden", !loginMode);
  registerForm.classList.toggle("hidden", loginMode);
  showLoginBtn.classList.toggle("active", loginMode);
  showRegisterBtn.classList.toggle("active", !loginMode);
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
  let payload = {};
  try {
    payload = await response.json();
  } catch {
    payload = {};
  }
  if (!response.ok) {
    let detail = "Request failed";
    if (typeof payload.detail === "string") {
      detail = payload.detail;
    } else if (Array.isArray(payload.detail) && payload.detail.length > 0) {
      detail = payload.detail.map((d) => d.msg || "Invalid input").join("; ");
    }
    throw new Error(detail);
  }
  return payload;
}

async function loadHistory() {
  const data = await api("/api/history");
  resetChat();
  if (!data.messages.length) {
    appendMessage("assistant", "Hello! Ask me anything.");
    return;
  }
  for (const message of data.messages) {
    appendMessage(message.role, message.content);
  }
}

async function refreshSession() {
  try {
    const me = await api("/api/auth/me", { method: "GET" });
    setAuthUI(me);
    await loadHistory();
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
    await loadHistory();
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
    await loadHistory();
    registerForm.reset();
  } catch (error) {
    setStatus(error.message);
  }
});

showLoginBtn.addEventListener("click", () => {
  setStatus("");
  setAuthMode("login");
});

showRegisterBtn.addEventListener("click", () => {
  setStatus("");
  setAuthMode("register");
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
  try {
    await api("/api/history/clear", { method: "POST", body: "{}" });
    await loadHistory();
    setStatus("History cleared");
  } catch (error) {
    setStatus(error.message);
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const message = messageInput.value.trim();
  if (!message || !currentUser) {
    return;
  }

  appendMessage("user", message);
  messageInput.value = "";
  sendBtn.disabled = true;
  const typingEl = appendMessage("assistant typing", "");

  try {
    const payload = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message }),
    });
    typingEl.remove();
    await typeAssistantMessage(payload.reply);
    setStatus("");
  } catch (error) {
    typingEl.remove();
    appendMessage("assistant", `Error: ${error.message}`);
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
