# AI Chatbot App

This app now includes:
- User registration and login
- Cookie-based sessions
- Persistent chat history per user (SQLite)
- Admin panel for viewing users and managing any user's chat history

## 1) One-time key setup (automated)

Run once:

```powershell
.\pro1\ai_chatbot\set-hf-key.ps1
```

Or pass token directly:

```powershell
.\pro1\ai_chatbot\set-hf-key.ps1 -ApiKey "hf_..."
```

This stores `HF_API_KEY` in your Windows **User** environment, so you don't set it every run.

## 2) Optional local `.env`

If you want local config overrides, copy `.env.example` to `.env`:

```powershell
Copy-Item pro1\ai_chatbot\.env.example pro1\ai_chatbot\.env
```

Then edit `pro1\ai_chatbot\.env` and add `HF_API_KEY`.

## 3) Run

```powershell
.\env1\Scripts\Activate.ps1
.\pro1\ai_chatbot\run.ps1
```

Open http://127.0.0.1:8000

## Notes
- User and chat data are stored in `pro1\ai_chatbot\chatbot.db`.
- Use the **Clear History** button to remove your own stored messages.
- Default API endpoint is Hugging Face router: `https://router.huggingface.co/v1`.
- Admin UI is at `/admin`.
- Admin account is bootstrapped from `ADMIN_USERNAME` and `ADMIN_PASSWORD` in `.env`.
