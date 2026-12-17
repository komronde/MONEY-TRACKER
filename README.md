# MONEY TRACKER (updated)

## Features
- Income and expense entries
- Balance
- Free / Premium / Pro access levels
- Premium monthly statistics
- Pro Excel and PDF exports
- Admin-only manual plan activation

## Setup (Windows PowerShell)
Run commands from the folder containing bot.py:

```powershell
# If your virtual environment is in the parent folder:
..\venv\Scripts\python.exe -m pip install -r requirements.txt

# Copy environment template and edit .env
Copy-Item .env.example .env

# Start
..\venv\Scripts\python.exe bot.py
```

Put your Telegram bot token in `.env`. Never share `.env`.

## Admin setup
Add your own Telegram numeric user ID to ADMIN_IDS in `.env`:
ADMIN_IDS=123456789

After checking a customer's payment outside the bot, activate a plan:
`/activate USER_ID premium 30`
`/activate USER_ID pro 30`

This is **manual activation only**. No payment provider is connected yet, so do not claim automatic payment is enabled.
