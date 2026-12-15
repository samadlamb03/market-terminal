# The index trend bot (Alpaca PAPER)

## What it does

The bot looks after a pretend $10,000 slice of your Alpaca **paper** account.

- **Every weekday at 5:30 pm Eastern**, Windows Task Scheduler runs a check. The task is called "Market Terminal - Trend Bot (paper)".
- **On the last trading day of each month**, it looks at five index funds:

  | Fund | What it holds |
  |---|---|
  | SPY | US stocks |
  | EFA | International stocks |
  | IEF | US Treasuries |
  | VNQ | Real estate |
  | DBC | Commodities |

  Each fund closing above its 200-day average gets a 20% slice. Each fund below its average has its slice moved into BIL, a T-bill fund that is close to cash.
- Orders are sent after the close and fill at the next morning's open. The next day's check confirms the fills.
- **Other days it only watches.**
  - If the slice falls 8% below its peak, it alerts you.
  - At 12% below its peak, it pauses itself.
  - **Every trading evening it sends one update:** the slice's value, today's change in dollars and percent, and the change since the start.

It trades about 10 times a year (checking weekly was tested and did worse: `docs/results/weekly_experiment.md`), so the day-trading rule never applies. Results so far: `docs/results/trend_holdout.md`.

## Phone messages (Telegram, free)

1. Install Telegram on your phone. Message **@BotFather**, send `/newbot`, and pick a name. It gives you a token.
2. Put the token in `.env` as `TELEGRAM_BOT_TOKEN=...`. Never paste it in chat.
3. Open your new bot in Telegram and send it `hi`.
4. Run `python scripts/bot.py telegram-setup`. It prints your chat id. Put it in `.env` as `TELEGRAM_CHAT_ID=...`.
5. Run `python scripts/bot.py test-message`. Your phone should buzz.

Until this is set up, messages are written to `storage/bot/messages.log`.

## Commands

Text these to your bot, or run them on the PC:

| Text | PC command | Effect |
|---|---|---|
| `status` | `python scripts/bot.py status` | Holdings and value |
| `pause` | `python scripts/bot.py pause` | No orders until resumed |
| `resume` | `python scripts/bot.py resume` | Back to normal. After a 12% pause, losses are counted from the current value again |
| | `python scripts/bot.py preview` | What it would buy and sell if today were month-end (sends nothing) |
| | `python scripts/bot.py run --dry-run` | Today's check without sending or saving |

Texts are read at the next 5:30 pm check, before any order is sent. A `pause` sent any time before then stops that evening's orders.

## Things to know

- **The PC must be on**, signed in, and connected to the internet at 5:30 pm. If it was off, the check runs when the PC is next on. A missed month-end is caught up within 3 trading days.
- It tracks only its own $10,000 slice. Anything else in the paper account is ignored. If something it holds was sold by hand, it warns you.
- Files are kept in `storage/bot/`:
  - `state.json`: what the bot remembers.
  - `journal.jsonl`: every run.
  - `task.log`: scheduler output.
  - `messages.log`: every message.
- To stop it completely: open Task Scheduler and disable or delete the task.
- **Paper only.** The code refuses any Alpaca address other than the paper one. Moving to real money would be a separate decision for you, after months of paper results.
