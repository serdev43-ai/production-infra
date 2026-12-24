# Demo video, about 100 seconds

Before recording: `docker compose up`, wait for the demo application, open Grafana, <http://telegram.localhost:8100> and a terminal. Run `python3 scripts/incident_drill.py` once, two minutes before the start, so the messages are already there.

| Time | Screen | Say |
|---|---|---|
| 0:00 | Grafana, All applications | "Four AI automation projects, one small server. This is everything around them that makes them production." |
| 0:10 | README, the diagram | "The server, its settings and its monitoring are code. A lost server is rebuilt from this repository and a backup." |
| 0:22 | Terminal: `python3 scripts/zero_downtime.py` | "Visitors keep coming while I release a new version, then a broken one, then roll back." |
| 0:40 | The result: thousands of requests, 0 failed | "Not a single request is lost, and the broken version never reached a visitor." |
| 0:50 | The Telegram page | "When something breaks, an alert arrives. A second message says what probably happened and what to check. Secrets are cut out first, and the service cannot run commands." |
| 1:08 | Terminal: `python3 scripts/backup_drill.py` | "A backup nobody restored is only a hope. Here every copy is restored and compared, table by table." |
| 1:22 | Runbook | "And for a bad night, there is a page that says what to do." |
| 1:30 | README, What is checked | "Everything starts on a laptop with one command, free. On a real server it costs about fifteen euros a month." |
