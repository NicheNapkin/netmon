# netmon

A small Python tool that pings a list of devices, shows their status live in the terminal,
records downtime, and alerts you by email or desktop notification when a device goes down.

_Work in progress: the full guide is written in the last step._

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp config.example.yaml config.yaml   # Windows: copy config.example.yaml config.yaml
```
