"""Index trend bot (Alpaca PAPER). See trading/bot/core.py for what it does.

  python scripts/bot.py run              daily check (Task Scheduler runs this at 5:30 pm)
  python scripts/bot.py run --dry-run    show what it would do today; sends and saves nothing
  python scripts/bot.py preview          dry run as if today were month-end: the orders it would place
  python scripts/bot.py status           the bot's holdings and value
  python scripts/bot.py pause | resume   same as texting "pause" / "resume"
  python scripts/bot.py telegram-setup   find your chat id after messaging your new bot
  python scripts/bot.py test-message     send a test message to your phone
"""
from __future__ import annotations

import sys

from trading.bot import runner


def main(argv: list[str]) -> None:
    cmd = argv[0] if argv else "status"
    if cmd == "run":
        runner.main(dry_run="--dry-run" in argv)
    elif cmd == "preview":
        runner.main(dry_run=True, force_review=True)
    elif cmd in ("pause", "resume"):
        s = runner.load_state()
        s.paused, s.pause_reason = (True, "paused from the computer") if cmd == "pause" else (False, None)
        runner.save_state(s)
        print(f"{cmd}d.")
    elif cmd == "status":
        s = runner.load_state()
        print(f"cash ${s.cash:,.2f}  holdings {s.holdings or 'none'}  peak ${s.peak:,.2f}")
        print(f"paused: {s.paused} ({s.pause_reason})  last review: {s.last_review}  unconfirmed orders: {len(s.pending)}")
    elif cmd == "telegram-setup":
        from trading.bot.notify import find_chats
        chats = find_chats()
        if not chats:
            print("No messages found. Open your new bot in Telegram, send it 'hi', then run this again.")
        for cid, name in chats:
            print(f"chat id {cid}  ({name})  -> put TELEGRAM_CHAT_ID={cid} in .env")
    elif cmd == "test-message":
        from trading.bot.notify import Telegram
        t = Telegram()
        t.send("Trend bot (paper): test message. Commands: pause, resume, status.")
        print("sent" if t.ready else "Telegram is not set up yet; written to storage/bot/messages.log")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
