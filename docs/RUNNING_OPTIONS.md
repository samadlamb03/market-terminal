# Where the bot runs: checked 2026-12-17

## What happens today (Windows PC, scheduled task)

| PC state at 5:30 pm | Does the bot run? | Evidence |
|---|---|---|
| On and signed in | Yes, on time | Dec 16 ran at 5:30 pm and the message was delivered |
| Asleep | Should wake up and run | The task is set to wake the computer, and this PC allows wake timers when plugged in. Not tested by putting it to sleep; checking the armed timer needs admin rights |
| Never sleeps on its own | n/a | Sleep and hibernate are set to "never" on this desktop |
| Off, crashed or lost power | **No.** It runs late, when the PC is next on and signed in | Dec 15: Windows logged an unexpected shutdown. The PC came back at 1:12 am on Dec 16 and the bot ran at 1:16 am |
| On but nobody signed in (e.g. after a Windows Update restart) | **No**, until you sign in | The task is set to "run only when user is logged on" |

Consequences:
- A late run still works: orders queue for the next open, and a missed month-end is caught up within 3 trading days.
- The evening update arrives late, or not at all on days the PC stays off.
- If the PC is off for more than 3 trading days after a month-end, that month's review is skipped.

## Options

Prices were checked on 2026-12-17 from third-party pricing summaries. Confirm them on the provider's own page before paying.

| Option | Cost | Runs on time? | Effort | Notes |
|---|---|---|---|---|
| **A. Keep the PC**, plus two free tweaks | $0 | Only when the PC is on | 5 minutes, done by you | (1) Set the task to "run whether user is logged on or not": Task Scheduler asks for your Windows password, which you type yourself. (2) Set Windows Update active hours to cover 5-6 pm. Power cuts and crashes still stop it |
| **B. GitHub Actions** (GitHub's free scheduled jobs) | $0 for a public repo (standard runners are free and unmetered) | Usually within minutes, but GitHub does not guarantee the start time: scheduled jobs can start late at busy times or occasionally be skipped | About an hour to set up | Keys are stored as encrypted GitHub Secrets, never in the code. The bot would commit its paper state and journal to the repo each day, which gives recruiters a public track record and keeps the schedule active (GitHub turns off schedules after 60 days without commits) |
| **C. Small cloud server** | DigitalOcean from $4/month (512 MB; the $6 plan with 1 GB is safer). Hetzner from about â‚¬5.49/month (EU locations; US locations cost much more) | Yes, exactly on time, 24/7 | 1-2 hours, then occasional security updates | The most reliable. You'd manage a small Linux server. Needs a card |
| **D. PythonAnywhere** | About $10/month (new free accounts no longer get scheduled tasks) | Yes | About 30 minutes | Easiest hosted Python, but costs more than a server |

Sources:
- GitHub: [runners.io](https://www.runners.io/blog/github-actions-pricing-2026), [superci.dev](https://superci.dev/blog/github-actions-free-minutes)
- DigitalOcean: [actualdatabase.com](https://actualdatabase.com/digitalocean-droplets-price-per-month/), [costbrake.com](https://costbrake.com/guides/digitalocean-pricing)
- Hetzner: [trackvps.com](https://trackvps.com/hetzner-cloud-pricing), [ployz.dev](https://ployz.dev/blog/hetzner-pricing)
- PythonAnywhere: [blog.pythonanywhere.com](https://blog.pythonanywhere.com/190/), [agentdeals.dev](https://agentdeals.dev/vendor/pythonanywhere)

Run the bot in one place only. Two copies would keep two separate records of the same paper money. The unique order ids stop duplicate orders, but the records would drift apart.

**Chosen 2026-12-17: B, GitHub Actions.**
- Set up and tested: run #2 sent the test message and committed the record.
- The Windows task was disabled the same day.
- Two fixes found in testing:
  - Python needs to be told where the project code is.
  - Each run must start from the latest saved record.
