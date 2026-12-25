# Production Infra

[![CI](https://github.com/serdev43-ai/production-infra/actions/workflows/ci.yml/badge.svg)](https://github.com/serdev43-ai/production-infra/actions/workflows/ci.yml)

[Українською](README.uk.md)

One server that runs four automation projects the way a real company would: HTTPS, releases without downtime, rollback with one command, monitoring, alerts explained by an LLM, and backups that are proven to restore. Everything is code: Terraform, Ansible, Docker Compose, GitHub Actions.

**[Live demo](https://serdev43-ai.github.io/production-infra/)**: a recording of a real run on the local stand: a release, a broken version and a rollback under load, an incident, lost data. There you can also paste a log and see what the incident service would hide and say.

![Grafana: sites, errors, versions and backups on one page](docs/screenshots/overview.jpg)

It runs [Lead Triage](https://github.com/serdev43-ai/lead-triage), [Invoice Processing](https://github.com/serdev43-ai/invoice-processing), [Job Market Analytics](https://github.com/serdev43-ai/job-market-analytics) and [Support Agent](https://github.com/serdev43-ai/support-agent). Their code lives in their own repositories.

## The problem

A small team has several useful tools on a server that one person set up by hand. Nobody updates them on a Friday, because an update means downtime. Nobody knows whether the backups work. Customers are the ones who report that a site is down.

| | Before | After |
|---|---|---|
| Release | SSH, 20 min by hand, the site is down for a while | `git push`, visitors notice nothing |
| Bad release | an evening of repairs | never gets visitors, or `ops rollback <app>` in 10–20 s |
| A site is down | a customer calls | a Telegram message in about 2 min, with the probable cause |
| Backups | "there should be some" | every copy is restored and compared table by table |
| New server | from memory, a day or two | Terraform, Ansible, restore |

**The "before" column is an estimate, not a measurement.** At 20 releases a month: 20 × 20 min = about 7 hours a month, without the evenings of repairs. Replace the numbers with your own.

## Try it on a laptop

Only Docker is needed. No domain, no keys, no cost.

```bash
docker compose up
```

- Grafana: <http://grafana.localhost:8100>, `admin` / `demo-password`
- A demo application: <http://demo.localhost:8100>
- What would arrive in Telegram: <http://telegram.localhost:8100>

Then, in another terminal:

```bash
python3 scripts/zero_downtime.py
```

```bash
python3 scripts/incident_drill.py
```

```bash
python3 scripts/backup_drill.py
```

The first releases, breaks and rolls back versions while visitors keep coming. The second makes the application fail and waits for the explanation. The third loses the data and brings them back. The same three run in CI.

## How it works

```mermaid
flowchart LR
  dev[git push] --> ci[GitHub Actions<br/>tests, images]
  ci -->|images| reg[(GHCR)]
  ci -->|SSH key that can<br/>only deploy| ops
  user((Visitors)) -->|HTTPS| caddy

  subgraph server[One VPS: Terraform + Ansible]
    ops[ops: deploy, rollback, backup]
    caddy[Caddy] --> blue[Version N]
    caddy -.-> green[Version N+1]
    blue --> db[(PostgreSQL<br/>of this application)]
    green --> db
    jobs[Workers, bots] --> db
    ops --> green
    alloy[Alloy: metrics, logs, sites] --> prom[Prometheus] --> am[Alertmanager]
    alloy --> loki[(Loki)]
    prom --> graf[Grafana]
    loki --> graf
    loki --> inc[Incident service<br/>Claude or rules]
    am --> inc
  end

  reg --> ops
  ops -->|encrypted, verified| s3[(Storage outside<br/>of the server)]
  am -->|alert| tg[Telegram]
  inc -->|probable cause,<br/>what to check| tg
  am -->|every minute| hc[Outside watchdog] -->|silence = the server is down| tg
```

Decisions worth knowing about:

- **Two colours.** The new version starts next to the old one, answers three health checks, and only then gets visitors. The old one finishes its requests and stops. Workers and bots run in one copy, so they pause for a few seconds; their messages wait in the queue.
- **The switch is a file, not a reload.** Reloading Caddy closed a few connections out of thousands: 325 in 40 forced reloads under heavy load. Now Caddy reads the active version from a file on every request. 200 switches under the same load: 23,659 requests, none lost.
- **CI holds a key that can do almost nothing.** It can deploy a version, roll back and read the status. No shell, no files, no backups. The deployment tool checks names and versions before using them.
- **A backup counts only after a restore.** Dump and row counts come from the same frozen moment. The copy goes to the storage, comes back, is restored into an empty database without a network, and every table is compared.
- **The alert does not wait for the LLM.** It goes to Telegram directly, the explanation follows as a second message. Without Claude simple rules explain. There is a limit per hour.
- **The incident service only reads.** It has no tools and runs no commands. Passwords, tokens, e-mails, phones and addresses are cut from the logs before they leave the server. Logs are treated as text written by strangers.
- **Silence is an alarm too.** A dead server cannot complain, so an outside service expects a call every minute. A rule that Prometheus cannot compute raises its own alert.

![Two messages in Telegram: the alert and its explanation](docs/screenshots/telegram.jpg)

## On a real server

[Step by step](docs/setup.md): about an hour, most of it waiting for DNS. You need a Hetzner account, a domain, GitHub and a Telegram bot.

| | Per month, without VAT |
|---|---|
| CX33: 4 vCPU, 8 GB, 80 GB | from €8.99 |
| Object Storage for backups, 1 TB | €6.49 |
| Claude, if turned on | per explanation, at most 10 an hour |

Prices of [Hetzner](https://www.hetzner.com/cloud/) on 24 December 2026. That day CX33 was shown as sold out, so the plan is a variable. Any S3 storage will do for backups. Memory in the demo mode: 1.0 GB for the platform, 2.5 GB for all four applications.

Commands on the server:

| | |
|---|---|
| `ops status` | versions |
| `ops deploy <app> <version>` | what CI does |
| `ops rollback <app>` | the previous version, also a button in GitHub: Actions → Roll back |
| `ops backup`, `ops snapshots <app>`, `ops restore <app> <snapshot>` | data |

Something broke? [Runbook](docs/runbook.md).

## What is checked

- 34 tests of the deployment tool and 26 of the incident service: order of steps, failures at every step, secrets in logs, a storm of alerts, no answer from Claude.
- Alert rules with invented histories: `promtool test rules`.
- Terraform without an account: open ports, DNS, protection from deletion.
- Ansible on a real Ubuntu with systemd, over SSH, twice: the second run must change nothing. The key of CI tries six forbidden commands.
- All four applications were released, updated and rolled back under load on the stand. A backup of each was restored and compared.

**Not checked:** a real server at Hetzner, certificates of Let's Encrypt, a release from GitHub Actions to a server, Telegram and explanations by Claude. They need accounts and keys.

## Limits

- One server means one point of failure. If it is lost, a new one is built from code and the last copy, so up to a day of new data is lost.
- A rollback returns the code, not the database. Migrations must only add; a copy is made before every release.
- Images are built for x86. ARM plans need one more line in CI.
- Backups are daily. For minutes instead of a day, add archiving of the PostgreSQL log.

## Repository

| | |
|---|---|
| [terraform](terraform) | server, address, firewall, DNS |
| [ansible](ansible) | everything inside the server |
| [platform](platform) | Caddy, Prometheus, Alertmanager, Loki, Alloy, Grafana |
| [apps](apps) | one folder per application |
| [ops](ops) | releases, rollbacks, backups |
| [incidents](incidents) | explanations of alerts |
| [scripts](scripts) | drills and checks |

A new application is a new folder in `apps`, a subdomain in Terraform and a `deploy` job in its CI.
