# Paper trading record (index trend bot)

The bot writes these files after each daily check and commits them. They make a public, timestamped track record:

| File | What it is |
|---|---|
| `journal.jsonl` | One line per run: time, messages sent, orders placed, cash and holdings |
| `messages.log` | Every message sent to the owner's phone |
| `state.json` | What the bot remembers between runs: its $10,000 paper slice, holdings, peak, pause status |

Everything here is **paper money** on Alpaca's paper account. No keys or personal details are stored. The bot runs on GitHub Actions (`.github/workflows/trend-bot.yml`); see `docs/BOT.md`.
