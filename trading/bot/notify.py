"""Phone messages through Telegram (free), plus the pause/resume/status commands.

Setup (once): in Telegram, message @BotFather, send /newbot, and put the token it gives you
in .env as TELEGRAM_BOT_TOKEN. Then send any message to your new bot and run
`python scripts/bot.py telegram-setup`, which finds your chat id for TELEGRAM_CHAT_ID.

Only messages from that one chat id are obeyed. Without Telegram set up, messages are
written to storage/bot/messages.log instead.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime

from trading.config import STORAGE, secrets

LOG = STORAGE / "bot" / "messages.log"
COMMANDS = {"pause", "resume", "status"}


def _api(method: str, **params) -> dict:
    token = secrets().telegram_bot_token
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=20) as r:
        out = json.loads(r.read())
    if not out.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {out.get('description')}")
    return out


class Telegram:
    def __init__(self):
        s = secrets()
        self.ready = bool(s.telegram_bot_token and s.telegram_chat_id)
        self.chat = str(s.telegram_chat_id)

    def send(self, text: str) -> None:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"--- {datetime.now():%Y-%m-%d %H:%M}\n{text}\n")
        if self.ready:
            _api("sendMessage", chat_id=self.chat, text=text)

    def commands(self, offset: int) -> tuple[list[str], int]:
        """New commands from your chat since `offset`; returns (commands, next offset)."""
        if not self.ready:
            return [], offset
        updates = _api("getUpdates", offset=offset, timeout=0)["result"]
        cmds = []
        for u in updates:
            offset = max(offset, u["update_id"] + 1)
            msg = u.get("message") or {}
            if str(msg.get("chat", {}).get("id")) != self.chat:
                continue                                   # ignore anyone else
            word = (msg.get("text") or "").strip().lstrip("/").lower()
            if word in COMMANDS:
                cmds.append(word)
        return cmds, offset


def find_chats() -> list[tuple[str, str]]:
    """Chats that have messaged the bot: (chat id, name). Used once during setup."""
    seen = {}
    for u in _api("getUpdates", timeout=0)["result"]:
        c = (u.get("message") or {}).get("chat") or {}
        if c:
            seen[str(c["id"])] = c.get("first_name") or c.get("title") or ""
    return list(seen.items())
