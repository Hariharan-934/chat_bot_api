import hashlib
import os
import secrets
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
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


class ChatResponse(BaseModel):
    reply: str


class AuthResponse(BaseModel):
    username: str
    is_admin: bool


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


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
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_user_id ON messages(user_id)")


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


@app.get("/api/history")
def get_history(request: Request) -> dict[str, list[dict[str, str]]]:
    user = get_current_user(request)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT role, content FROM messages WHERE user_id = ? ORDER BY id ASC LIMIT 500",
            (user["id"],),
        ).fetchall()

    return {"messages": [{"role": row["role"], "content": row["content"]} for row in rows]}


@app.post("/api/history/clear")
def clear_history(request: Request) -> dict[str, str]:
    user = get_current_user(request)
    with get_db() as conn:
        conn.execute("DELETE FROM messages WHERE user_id = ?", (user["id"],))
    return {"status": "ok"}


@app.post("/api/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, request: Request) -> ChatResponse:
    user = get_current_user(request)

    if not HF_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="HF_API_KEY is missing. Add it to pro1/ai_chatbot/.env",
        )

    with get_db() as conn:
        context_rows = conn.execute(
            "SELECT role, content FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT 12",
            (user["id"],),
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
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(f"{HF_BASE_URL}/chat/completions", headers=headers, json=body)
        response.raise_for_status()
        data = response.json()
        reply = data["choices"][0]["message"]["content"].strip()
        if not reply:
            raise HTTPException(status_code=502, detail="Model returned an empty response")

        with get_db() as conn:
            conn.execute(
                "INSERT INTO messages(user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (user["id"], "user", payload.message, utc_now()),
            )
            conn.execute(
                "INSERT INTO messages(user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (user["id"], "assistant", reply, utc_now()),
            )
        return ChatResponse(reply=reply)
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=exc.response.text) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Network error: {exc}") from exc
    except (KeyError, IndexError, TypeError) as exc:
        raise HTTPException(status_code=502, detail="Unexpected response format from model") from exc
