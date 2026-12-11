# Infrastructure Monitor

A lightweight Linux operations lab with a browser-based monitoring dashboard and a FastAPI/psutil collector.

## Public demo

The static demo uses deterministic, synthetic metrics. It never contacts an actual server. It is suitable for the public portfolio.

## Local live mode

Run on a Linux host using Python 3.10+:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
MONITOR_SERVICES=ssh.service,cron.service uvicorn app:app --host 127.0.0.1 --port 8030
```

Open http://127.0.0.1:8030/?live=1 locally. On a remote VPS, use an SSH tunnel from your workstation:

```bash
ssh -N -L 8030:127.0.0.1:8030 YOUR_USER@YOUR_VPS
```

Do not bind the unauthenticated collector to a public interface. Do not expose or proxy its API through the public portfolio. The app does not interact with trading accounts, brokers, databases or agent processes. No elevated privileges are required.

## Features
- CPU, memory, root filesystem and network throughput
- Host uptime, timestamp and stale-sample health endpoint
- Configurable allowlisted systemd service state checks
- Rolling in-memory history (240 samples, approximately one hour)
- Threshold alerts (CPU/RAM 85%, disk 90%) and service state transitions
- Recovery events, no duplicate alerts while an incident remains active
- Read-only local dashboard, no service management controls

## Limits
History and events reset when the collector restarts. Alerts are displayed in the dashboard, not sent externally. Single-process deployment; no authentication, persistent database or remote host monitoring yet. The public demo is illustrative, not evidence of live service availability.

## Smoke check

```bash
curl -f http://127.0.0.1:8030/health
curl -f http://127.0.0.1:8030/api/metrics
```

Architecture: Linux / psutil + systemctl → collector → FastAPI JSON → responsive HTML dashboard.
