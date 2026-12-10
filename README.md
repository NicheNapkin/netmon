# netmon

![tests](https://github.com/<YOUR-USERNAME>/netmon/actions/workflows/tests.yml/badge.svg)

A small Python tool for network administrators that watches a list of servers, routers
and other devices, and tells you the moment one becomes unreachable.

- **Monitors multiple IP addresses or hostnames**, all pinged in parallel
- **Checks availability with ping** (works on Windows, macOS and Linux)
- **Measures response time** in milliseconds
- **Records downtime**: start, end and duration of every outage, saved in SQLite
- **Live status table** in the terminal, colour-coded and refreshed every few seconds
- **Alerts** by email (SMTP) and desktop notification when a device goes down, and again when it recovers

```
╭──────────────────────────── netmon network monitor ────────────────────────────╮
│ UP 3   DOWN 1   last check 12:19:33   next in 7s (every 10s)   Ctrl+C to quit │
│ ┃ Device      ┃ Host          ┃ Status ┃ Response ┃ Uptime ┃ Down for ┃ Details       ┃
│ │ Google DNS  │ 8.8.8.8       │ ● UP   │  14.0 ms │ 100.0% │ —        │               │
│ │ Home router │ 192.168.1.1   │ ● UP   │   1.0 ms │ 100.0% │ —        │               │
│ │ NAS         │ 192.168.1.20  │ ● DOWN │        — │  92.3% │ 3m 12s   │ Request timed │
│ ╭─ Recent alerts ─────────────────────────────╮                                  │
│ │ 12:16:21 DOWN: NAS (192.168.1.20)           │                                  │
```

## Requirements

- Python 3.9 or newer
- The `ping` command (built into Windows, macOS and Linux; on minimal Linux installs: `sudo apt install iputils-ping`)

## Installation

```bash
git clone https://github.com/nichenapkin/netmon.git
cd netmon
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
cp config.example.yaml config.yaml # Windows: Copy-Item config.example.yaml config.yaml
```

## Configuration

Edit `config.yaml`. It is git-ignored, so your device list and passwords stay on your machine.

```yaml
interval_seconds: 10 # how often to check every device
timeout_seconds: 2 # how long to wait for one reply
failure_threshold: 2 # failed checks in a row before a device counts as DOWN
database: netmon.db # downtime history

devices:
  - name: Home router
    host: 192.168.1.1
  - name: GitHub
    host: github.com

alerts:
  desktop: true
  email:
    enabled: true
    smtp_host: smtp.gmail.com
    smtp_port: 587 # 587 = STARTTLS, 465 = implicit TLS
    use_tls: true
    username: you@gmail.com
    password: "" # leave empty, use NETMON_SMTP_PASSWORD instead
    from_addr: you@gmail.com
    to_addrs: [you@gmail.com]
```

### Email password

Set the SMTP password as an environment variable instead of writing it in the file:

```bash
export NETMON_SMTP_PASSWORD="your-app-password"        # macOS / Linux
$env:NETMON_SMTP_PASSWORD = "your-app-password"        # Windows PowerShell
```

For Gmail, use an [App Password](https://myaccount.google.com/apppasswords)
(requires 2-Step Verification), not your normal password.

## Usage

```bash
python -m netmon                 # live monitor (Ctrl+C to stop)
python -m netmon --once          # check every device once and print the table
python -m netmon --test-alert    # send a test alert on every enabled channel
python -m netmon --history       # show the last 20 recorded outages
python -m netmon --history 50    # ...or the last 50
python -m netmon -c other.yaml   # use a different config file
```

Alerts and errors are also written to `netmon.log`.

## How it works

```
config.yaml ─▶ config.py ─▶ main.py loop (every interval_seconds)
                               │
                               ├─▶ pinger.py   ping all hosts in parallel → reply? + ms
                               ├─▶ tracker.py  UP / DOWN state machine   → events
                               │      └─▶ storage.py  SQLite: checks + outages
                               ├─▶ alerts.py   email + desktop on each event
                               └─▶ display.py  live rich table
```

Each device is a small state machine:

```
UNKNOWN ──reply──▶ UP ──N failures in a row──▶ DOWN ──reply──▶ UP
                                     (alert + open outage)   (alert + close outage)
```

One lost packet is normal on real networks, so a device only counts as DOWN after
`failure_threshold` failed checks in a row. The outage start time is the first failed
check, so recorded downtime is accurate.

The SQLite database has two tables: `checks` (every ping result) and `outages`
(`started_at`, `ended_at`, `duration_seconds`, `reason`). Open it with any SQLite tool,
for example [DB Browser for SQLite](https://sqlitebrowser.org).

## Running the tests

```bash
python -m pytest -v
```

The tests never touch the real network or a real mail server: `subprocess.run` and
`smtplib.SMTP` are replaced with fakes. GitHub Actions runs them on Windows, macOS and
Linux for every push and pull request (`.github/workflows/tests.yml`).

## Project layout

```
netmon/
├── netmon/              the Python package
│   ├── __main__.py      makes `python -m netmon` work
│   ├── main.py          command-line options and the monitoring loop
│   ├── config.py        loads config.yaml
│   ├── pinger.py        cross-platform ping + response time parsing
│   ├── tracker.py       UP/DOWN state machine
│   ├── storage.py       SQLite persistence
│   ├── alerts.py        email and desktop notifications
│   └── display.py       live terminal table
├── tests/               pytest tests
├── config.example.yaml  config template (copy to config.yaml)
├── requirements.txt
└── pyproject.toml
```

## Ideas for later

- Slack, Discord or Telegram alerts (add a class with a `send(subject, body)` method in `alerts.py`)
- TCP port checks for devices that block ping (e.g. "is port 443 open?")
- Automatically prune old rows from the `checks` table
- A small web dashboard reading the same SQLite database

## License

MIT, see [LICENSE](LICENSE).
