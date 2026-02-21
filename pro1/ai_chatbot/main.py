import hashlib
import os
import secrets
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

HF_API_KEY = os.getenv("HF_API_KEY", "")
HF_MODEL = os.getenv("HF_MODEL", "meta-llama/Llama-3.1-8B-Instruct")
HF_BASE_URL = os.getenv("HF_BASE_URL", "https://router.huggingface.co/v1")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin12345")
SYSTEM_PROMPT = os.getenv(
    "SYSTEM_PROMPT",
    "You are a concise, helpful AI assistant.",
)
COOKIE_NAME = "chatbot_session"
DB_PATH = BASE_DIR / "chatbot.db"

app = FastAPI(title="AI Chatbot")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


class Credentials(BaseModel):
    username: str
    password: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None


class ChatResponse(BaseModel):
    reply: str


class AuthResponse(BaseModel):
    username: str
    is_admin: bool


class ForgotPasswordRequest(BaseModel):
    username: str


class ResetPasswordRequest(BaseModel):
    username: str
    token: str
    new_password: str = Field(min_length=6, max_length=128)


class ConversationCreateRequest(BaseModel):
    title: str = Field(default="New Chat", min_length=1, max_length=80)


class ConversationRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=80)


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def estimate_tokens(text: str) -> int:
    # Simple approximation for analytics purposes.
    return max(1, len(text) // 4)


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        columns = [row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()]
        if "is_admin" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS password_resets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                conversation_id INTEGER,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                token_count INTEGER NOT NULL DEFAULT 0,
                latency_ms INTEGER,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id),
                FOREIGN KEY(conversation_id) REFERENCES conversations(id)
            )
            """
        )
        message_columns = [row["name"] for row in conn.execute("PRAGMA table_info(messages)").fetchall()]
        if "conversation_id" not in message_columns:
            conn.execute("ALTER TABLE messages ADD COLUMN conversation_id INTEGER")
        if "token_count" not in message_columns:
            conn.execute("ALTER TABLE messages ADD COLUMN token_count INTEGER NOT NULL DEFAULT 0")
        if "latency_ms" not in message_columns:
            conn.execute("ALTER TABLE messages ADD COLUMN latency_ms INTEGER")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_user_id ON messages(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation_id ON messages(conversation_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_conversations_user_id ON conversations(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_password_resets_user_id ON password_resets(user_id)")


def ensure_default_admin() -> None:
    username = ADMIN_USERNAME.strip().lower()
    password = ADMIN_PASSWORD
    if not username or len(password) < 6:
        return

    with get_db() as conn:
        existing = conn.execute("SELECT id, is_admin FROM users WHERE username = ?", (username,)).fetchone()
        if existing:
            if existing["is_admin"] == 0:
                conn.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (existing["id"],))
            return

        salt = secrets.token_hex(16)
        password_hash = hash_password(password, salt)
        conn.execute(
            "INSERT INTO users(username, password_hash, salt, is_admin, created_at) VALUES (?, ?, ?, 1, ?)",
            (username, password_hash, salt, utc_now()),
        )


def ensure_user_default_conversation(user_id: int) -> int:
    with get_db() as conn:
        row = conn.execute(
            "SELECT id FROM conversations WHERE user_id = ? ORDER BY id ASC LIMIT 1",
            (user_id,),
        ).fetchone()
        if row:
            return row["id"]
        now = utc_now()
        cursor = conn.execute(
            "INSERT INTO conversations(user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (user_id, "General", now, now),
        )
        return int(cursor.lastrowid)


def ensure_conversation_backfill() -> None:
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT m.user_id
            FROM messages m
            LEFT JOIN conversations c ON c.id = m.conversation_id
            WHERE m.conversation_id IS NULL OR c.id IS NULL
            """
        ).fetchall()

    for row in rows:
        user_id = row["user_id"]
        conversation_id = ensure_user_default_conversation(user_id)
        with get_db() as conn:
            conn.execute(
                "UPDATE messages SET conversation_id = ? WHERE user_id = ? AND conversation_id IS NULL",
                (conversation_id, user_id),
            )


def get_conversation_for_user(user_id: int, conversation_id: int | None) -> int:
    if conversation_id is None:
        return ensure_user_default_conversation(user_id)
    with get_db() as conn:
        row = conn.execute(
            "SELECT id FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return row["id"]


def hash_reset_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()


def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with get_db() as conn:
        conn.execute(
            "INSERT INTO sessions(token, user_id, created_at) VALUES (?, ?, ?)",
            (token, user_id, utc_now()),
        )
    return token


def get_user_by_token(token: str | None) -> sqlite3.Row | None:
    if not token:
        return None
    with get_db() as conn:
        return conn.execute(
            """
            SELECT u.id, u.username
                 , u.is_admin
            FROM users u
            JOIN sessions s ON s.user_id = u.id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()


def get_current_user(request: Request) -> sqlite3.Row:
    token = request.cookies.get(COOKIE_NAME)
    user = get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Please log in")
    return user


def require_admin(request: Request) -> sqlite3.Row:
    user = get_current_user(request)
    if user["is_admin"] != 1:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=60 * 60 * 24 * 7,
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME)


def normalize_credentials(payload: Credentials) -> tuple[str, str]:
    username = payload.username.strip().lower()
    password = payload.password

    if not username:
        raise HTTPException(status_code=400, detail="Username is required")
    if len(username) < 3:
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters")
    if len(username) > 32:
        raise HTTPException(status_code=400, detail="Username must be at most 32 characters")
    if not username.replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail="Username can use letters, numbers, and underscore only")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    if len(password) > 128:
        raise HTTPException(status_code=400, detail="Password must be at most 128 characters")

    return username, password


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    ensure_default_admin()
    ensure_conversation_backfill()


@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("index.html", {"request": request, "model": HF_MODEL})


@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("admin.html", {"request": request})


@app.post("/api/auth/register", response_model=AuthResponse)
def register(payload: Credentials, response: Response) -> AuthResponse:
    username, password = normalize_credentials(payload)
    salt = secrets.token_hex(16)
    password_hash = hash_password(password, salt)

    try:
        with get_db() as conn:
            conn.execute(
                "INSERT INTO users(username, password_hash, salt, is_admin, created_at) VALUES (?, ?, ?, 0, ?)",
                (username, password_hash, salt, utc_now()),
            )
            row = conn.execute("SELECT id, is_admin FROM users WHERE username = ?", (username,)).fetchone()
            user_id = row["id"]
            is_admin = row["is_admin"] == 1
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Username already exists") from exc

    ensure_user_default_conversation(user_id)
    token = create_session(user_id)
    set_session_cookie(response, token)
    return AuthResponse(username=username, is_admin=is_admin)


@app.post("/api/auth/login", response_model=AuthResponse)
def login(payload: Credentials, response: Response) -> AuthResponse:
    username, password = normalize_credentials(payload)
    with get_db() as conn:
        row = conn.execute(
            "SELECT id, username, password_hash, salt, is_admin FROM users WHERE username = ?",
            (username,),
        ).fetchone()

    if not row:
        raise HTTPException(status_code=401, detail="Invalid username or password")

    if hash_password(password, row["salt"]) != row["password_hash"]:
        raise HTTPException(status_code=401, detail="Invalid username or password")

    ensure_user_default_conversation(row["id"])
    token = create_session(row["id"])
    set_session_cookie(response, token)
    return AuthResponse(username=row["username"], is_admin=row["is_admin"] == 1)


@app.post("/api/auth/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        with get_db() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    clear_session_cookie(response)
    return {"status": "ok"}


@app.get("/api/auth/me", response_model=AuthResponse)
def me(request: Request) -> AuthResponse:
    user = get_current_user(request)
    return AuthResponse(username=user["username"], is_admin=user["is_admin"] == 1)


@app.post("/api/auth/forgot-password")
def forgot_password(payload: ForgotPasswordRequest) -> dict[str, str]:
    username = payload.username.strip().lower()
    if not username:
        raise HTTPException(status_code=400, detail="Username is required")

    with get_db() as conn:
        user = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if not user:
            return {"status": "ok"}
        token = secrets.token_urlsafe(24)
        conn.execute(
            """
            INSERT INTO password_resets(user_id, token_hash, expires_at, used_at, created_at)
            VALUES (?, ?, ?, NULL, ?)
            """,
            (
                user["id"],
                hash_reset_token(token),
                (datetime.now(UTC) + timedelta(minutes=15)).replace(microsecond=0).isoformat(),
                utc_now(),
            ),
        )
    # In production, this should be emailed. Returned here for demo/local usage.
    return {"status": "ok", "reset_token": token}


@app.post("/api/auth/reset-password")
def reset_password(payload: ResetPasswordRequest) -> dict[str, str]:
    username = payload.username.strip().lower()
    if len(payload.new_password) < 6 or len(payload.new_password) > 128:
        raise HTTPException(status_code=400, detail="Password must be between 6 and 128 characters")

    with get_db() as conn:
        user = conn.execute(
            "SELECT id FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if not user:
            raise HTTPException(status_code=400, detail="Invalid reset request")
        now = datetime.now(UTC).replace(microsecond=0).isoformat()
        reset = conn.execute(
            """
            SELECT id FROM password_resets
            WHERE user_id = ? AND token_hash = ? AND used_at IS NULL AND expires_at >= ?
            ORDER BY id DESC LIMIT 1
            """,
            (user["id"], hash_reset_token(payload.token.strip()), now),
        ).fetchone()
        if not reset:
            raise HTTPException(status_code=400, detail="Invalid or expired reset token")

        salt = secrets.token_hex(16)
        password_hash = hash_password(payload.new_password, salt)
        conn.execute(
            "UPDATE users SET password_hash = ?, salt = ? WHERE id = ?",
            (password_hash, salt, user["id"]),
        )
        conn.execute(
            "UPDATE password_resets SET used_at = ? WHERE id = ?",
            (utc_now(), reset["id"]),
        )
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))

    return {"status": "ok"}


@app.get("/api/conversations")
def list_conversations(request: Request) -> dict[str, list[dict[str, object]]]:
    user = get_current_user(request)
    ensure_user_default_conversation(user["id"])
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT c.id, c.title, c.created_at, c.updated_at, COUNT(m.id) AS message_count
            FROM conversations c
            LEFT JOIN messages m ON m.conversation_id = c.id
            WHERE c.user_id = ?
            GROUP BY c.id
            ORDER BY c.updated_at DESC, c.id DESC
            """,
            (user["id"],),
        ).fetchall()
    return {
        "conversations": [
            {
                "id": row["id"],
                "title": row["title"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "message_count": row["message_count"] or 0,
            }
            for row in rows
        ]
    }


@app.post("/api/conversations")
def create_conversation(payload: ConversationCreateRequest, request: Request) -> dict[str, object]:
    user = get_current_user(request)
    title = payload.title.strip() or "New Chat"
    now = utc_now()
    with get_db() as conn:
        cursor = conn.execute(
            "INSERT INTO conversations(user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (user["id"], title, now, now),
        )
        conversation_id = int(cursor.lastrowid)
    return {"id": conversation_id, "title": title, "created_at": now, "updated_at": now, "message_count": 0}


@app.post("/api/conversations/{conversation_id}/rename")
def rename_conversation(conversation_id: int, payload: ConversationRenameRequest, request: Request) -> dict[str, str]:
    user = get_current_user(request)
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Title is required")
    with get_db() as conn:
        row = conn.execute(
            "SELECT id FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Conversation not found")
        conn.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            (title, utc_now(), conversation_id),
        )
    return {"status": "ok"}


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: int, request: Request) -> dict[str, str]:
    user = get_current_user(request)
    with get_db() as conn:
        row = conn.execute(
            "SELECT id FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Conversation not found")
        conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
        conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
    ensure_user_default_conversation(user["id"])
    return {"status": "ok"}


@app.get("/api/admin/users")
def admin_users(request: Request) -> dict[str, list[dict[str, object]]]:
    require_admin(request)
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT u.id, u.username, u.is_admin, u.created_at, COUNT(m.id) AS message_count
            FROM users u
            LEFT JOIN messages m ON m.user_id = u.id
            GROUP BY u.id
            ORDER BY u.created_at DESC
            """
        ).fetchall()

    users = [
        {
            "id": row["id"],
            "username": row["username"],
            "is_admin": row["is_admin"] == 1,
            "created_at": row["created_at"],
            "message_count": row["message_count"],
        }
        for row in rows
    ]
    return {"users": users}


@app.get("/api/admin/history/{user_id}")
def admin_user_history(user_id: int, request: Request) -> dict[str, object]:
    require_admin(request)
    with get_db() as conn:
        user = conn.execute(
            "SELECT id, username, is_admin, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        messages = conn.execute(
            "SELECT role, content, created_at FROM messages WHERE user_id = ? ORDER BY id ASC LIMIT 1000",
            (user_id,),
        ).fetchall()

    return {
        "user": {
            "id": user["id"],
            "username": user["username"],
            "is_admin": user["is_admin"] == 1,
            "created_at": user["created_at"],
        },
        "messages": [
            {"role": row["role"], "content": row["content"], "created_at": row["created_at"]}
            for row in messages
        ],
    }


@app.post("/api/admin/history/{user_id}/clear")
def admin_clear_user_history(user_id: int, request: Request) -> dict[str, str]:
    require_admin(request)
    with get_db() as conn:
        user = conn.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        conn.execute("DELETE FROM messages WHERE user_id = ?", (user_id,))
    return {"status": "ok"}


@app.get("/api/admin/analytics")
def admin_analytics(request: Request) -> dict[str, object]:
    require_admin(request)
    cutoff_24h = (datetime.now(UTC) - timedelta(hours=24)).replace(microsecond=0).isoformat()
    cutoff_7d = (datetime.now(UTC) - timedelta(days=6)).date().isoformat()
    with get_db() as conn:
        total_users = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        total_messages = conn.execute("SELECT COUNT(*) AS c FROM messages").fetchone()["c"]
        assistant_messages = conn.execute(
            "SELECT COUNT(*) AS c FROM messages WHERE role = 'assistant'"
        ).fetchone()["c"]
        active_24h_users = conn.execute(
            "SELECT COUNT(DISTINCT user_id) AS c FROM messages WHERE created_at >= ?",
            (cutoff_24h,),
        ).fetchone()["c"]
        avg_latency_row = conn.execute(
            "SELECT AVG(latency_ms) AS avg_ms FROM messages WHERE role = 'assistant' AND latency_ms IS NOT NULL"
        ).fetchone()
        avg_latency_ms = int(avg_latency_row["avg_ms"]) if avg_latency_row["avg_ms"] is not None else 0

        daily_rows = conn.execute(
            """
            SELECT substr(created_at, 1, 10) AS day,
                   COUNT(*) AS total,
                   SUM(CASE WHEN role = 'user' THEN 1 ELSE 0 END) AS user_messages,
                   SUM(CASE WHEN role = 'assistant' THEN 1 ELSE 0 END) AS assistant_messages
            FROM messages
            WHERE substr(created_at, 1, 10) >= ?
            GROUP BY substr(created_at, 1, 10)
            ORDER BY day ASC
            """,
            (cutoff_7d,),
        ).fetchall()

        top_user_rows = conn.execute(
            """
            SELECT u.id, u.username,
                   COUNT(m.id) AS message_count,
                   SUM(m.token_count) AS token_count,
                   AVG(CASE WHEN m.role = 'assistant' THEN m.latency_ms END) AS avg_latency_ms
            FROM users u
            LEFT JOIN messages m ON m.user_id = u.id
            GROUP BY u.id
            ORDER BY message_count DESC, token_count DESC
            LIMIT 10
            """
        ).fetchall()

    return {
        "totals": {
            "users": total_users,
            "messages": total_messages,
            "assistant_messages": assistant_messages,
            "active_24h_users": active_24h_users,
            "avg_latency_ms": avg_latency_ms,
        },
        "daily_activity": [
            {
                "day": row["day"],
                "total": row["total"],
                "user_messages": row["user_messages"] or 0,
                "assistant_messages": row["assistant_messages"] or 0,
            }
            for row in daily_rows
        ],
        "top_users": [
            {
                "id": row["id"],
                "username": row["username"],
                "message_count": row["message_count"] or 0,
                "token_count": row["token_count"] or 0,
                "avg_latency_ms": int(row["avg_latency_ms"]) if row["avg_latency_ms"] is not None else 0,
            }
            for row in top_user_rows
        ],
    }


@app.get("/api/history")
def get_history(request: Request, conversation_id: int | None = Query(default=None)) -> dict[str, object]:
    user = get_current_user(request)
    conversation_id = get_conversation_for_user(user["id"], conversation_id)
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, role, content, created_at
            FROM messages
            WHERE user_id = ? AND conversation_id = ?
            ORDER BY id ASC
            LIMIT 1000
            """,
            (user["id"], conversation_id),
        ).fetchall()

    return {
        "conversation_id": conversation_id,
        "messages": [
            {"id": row["id"], "role": row["role"], "content": row["content"], "created_at": row["created_at"]}
            for row in rows
        ],
    }


@app.post("/api/history/clear")
def clear_history(request: Request, conversation_id: int | None = Query(default=None)) -> dict[str, str]:
    user = get_current_user(request)
    conversation_id = get_conversation_for_user(user["id"], conversation_id)
    with get_db() as conn:
        conn.execute(
            "DELETE FROM messages WHERE user_id = ? AND conversation_id = ?",
            (user["id"], conversation_id),
        )
    return {"status": "ok"}


@app.get("/api/history/search")
def search_history(
    request: Request,
    q: str = Query(min_length=1, max_length=200),
    conversation_id: int | None = Query(default=None),
) -> dict[str, object]:
    user = get_current_user(request)
    conversation_id = get_conversation_for_user(user["id"], conversation_id)
    keyword = f"%{q.strip()}%"
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, role, content, created_at
            FROM messages
            WHERE user_id = ? AND conversation_id = ? AND content LIKE ?
            ORDER BY id DESC
            LIMIT 200
            """,
            (user["id"], conversation_id, keyword),
        ).fetchall()
    return {
        "conversation_id": conversation_id,
        "results": [
            {"id": row["id"], "role": row["role"], "content": row["content"], "created_at": row["created_at"]}
            for row in rows
        ],
    }


@app.post("/api/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, request: Request) -> ChatResponse:
    user = get_current_user(request)
    conversation_id = get_conversation_for_user(user["id"], payload.conversation_id)

    if not HF_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="HF_API_KEY is missing. Add it to pro1/ai_chatbot/.env",
        )

    with get_db() as conn:
        context_rows = conn.execute(
            """
            SELECT role, content
            FROM messages
            WHERE user_id = ? AND conversation_id = ?
            ORDER BY id DESC
            LIMIT 12
            """,
            (user["id"], conversation_id),
        ).fetchall()
    recent_history = [{"role": row["role"], "content": row["content"]} for row in reversed(context_rows)]

    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + recent_history + [
        {"role": "user", "content": payload.message}
    ]

    headers = {
        "Authorization": f"Bearer {HF_API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "model": HF_MODEL,
        "messages": messages,
        "temperature": 0.7,
    }

    try:
        start = time.perf_counter()
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(f"{HF_BASE_URL}/chat/completions", headers=headers, json=body)
        response.raise_for_status()
        data = response.json()
        reply = data["choices"][0]["message"]["content"].strip()
        latency_ms = int((time.perf_counter() - start) * 1000)
        if not reply:
            raise HTTPException(status_code=502, detail="Model returned an empty response")

        with get_db() as conn:
            conn.execute(
                "INSERT INTO messages(user_id, conversation_id, role, content, token_count, latency_ms, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    user["id"],
                    conversation_id,
                    "user",
                    payload.message,
                    estimate_tokens(payload.message),
                    None,
                    utc_now(),
                ),
            )
            conn.execute(
                "INSERT INTO messages(user_id, conversation_id, role, content, token_count, latency_ms, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    user["id"],
                    conversation_id,
                    "assistant",
                    reply,
                    estimate_tokens(reply),
                    latency_ms,
                    utc_now(),
                ),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (utc_now(), conversation_id),
            )
        return ChatResponse(reply=reply)
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=exc.response.text) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Network error: {exc}") from exc
    except (KeyError, IndexError, TypeError) as exc:
        raise HTTPException(status_code=502, detail="Unexpected response format from model") from exc
