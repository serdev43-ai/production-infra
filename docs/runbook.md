# Runbook: what to do when it is down

[Українською](runbook.uk.md)

Read the second Telegram message first: it names the probable cause. Then:

```bash
ssh root@<address>
ops status
docker ps -a --format 'table {{.Names}}\t{{.Status}}'
```

**Rule number one: if it broke after a release, roll back first and think later.** `ops rollback <app>` takes about 10 seconds and is safe to repeat: the second time it returns to the newer version.

| Alert | First step |
|---|---|
| [SiteDown, ManyErrors](#a-site-does-not-answer) | rollback, then logs |
| [ContainerStopped, ContainerRestarts](#a-worker-stopped) | its logs |
| [ContainerMemory, MemoryAlmostGone](#not-enough-memory) | `docker stats --no-stream` |
| [DiskAlmostFull](#the-disk-is-full) | `docker system df` |
| [BackupFailed, BackupTooOld](#no-backup) | `ops backup <app>` |
| [CertificateExpires](#a-certificate-expires) | logs of Caddy |
| [MonitoringPartDown, AlertRulesBroken](#monitoring-is-broken) | its logs |
| [Silence from the watchdog](#the-whole-server-is-silent) | Hetzner console |

## A site does not answer

1. `ops status`. Released within the last hour? `ops rollback <app>`.
2. Grafana → One application → Errors in the logs. Or `docker logs --tail 100 <container>`.
3. Is the database alive? `docker logs --tail 50 <app>-data-db-1`.
4. Only one site is down, and its containers are healthy: `docker logs --tail 50 caddy`.
5. All sites are down: `docker ps`, then `docker restart caddy`.

## A release failed

Nothing happened to visitors: the old version still works. The reason and the last 30 log lines are in the output of the CI job. If a migration failed, look at the database before the next attempt.

If CI shows an error after "visitors are on", the new version works, but workers did not start. See below.

## A worker stopped

```bash
docker logs --tail 100 <app>-jobs-<service>-1
docker start <app>-jobs-<service>-1
```

Messages wait in the queue. If it stops again, `ops rollback <app>`.

## Not enough memory

`docker stats --no-stream` shows who takes it. Restart that container. If it repeats, raise `mem_limit` in `apps/<app>/app.yml`, or choose a larger `server_type` in Terraform: the server restarts, data stay.

## The disk is full

```bash
df -h
docker system df
docker image prune -a --filter until=168h
```

The last command removes unused images older than a week. An older version is then downloaded again if a rollback needs it. **Never use `docker system prune --volumes`: volumes are the databases.**

## No backup

`ops backup <app>` shows the reason. Usual ones: a wrong key of the storage, a full disk, a stopped database. Two days without a copy is a reason to drop other work.

## Data are lost or damaged

```bash
ops snapshots <app>
ops restore <app> <snapshot>
```

Choose a snapshot by its time, not `latest`: before a restore the present data are saved too, and that copy becomes the latest. The application is stopped for the restore, usually for less than a minute. If the present database cannot even be read, add `--broken`.

## A certificate expires

Caddy renews certificates a month in advance, so something prevents it. `docker logs caddy 2>&1 | grep -i certificate`. Usual reasons: DNS leads elsewhere, port 80 is closed, a CAA record forbids it.

## Monitoring is broken

`docker logs --tail 50 platform-<service>-1`. For broken rules: `docker logs platform-prometheus-1 2>&1 | grep -i rule`. Alerts may be missing until this is fixed, so check the sites by hand.

## The whole server is silent

1. Hetzner console: is the server on? Is there an incident at status.hetzner.com?
2. Turn it on, or restart it. All containers start by themselves.
3. No SSH, but the server is on: use the console in the browser.
4. The server is lost: next section.

## A new server from nothing

You need this repository, `ansible/secrets.yml` from the password manager, and the storage with backups.

1. Terraform protects the server on purpose. Remove `prevent_destroy` and both protections in `terraform/main.tf`, then `terraform apply -replace=hcloud_server.main`. The address stays, so DNS does not change.
2. `ansible-playbook site.yml`.
3. Change `DEPLOY_KNOWN_HOSTS` in GitHub: the server has a new key. Then, in each project, run the last successful job `deploy` again.
4. For each application: `ops snapshots <app>`, then `ops restore <app> <snapshot>` with the last snapshot marked `daily` or `before-deploy`, made before the accident.

Expect one to two hours. Nobody has measured this on a real server yet: do it once as a drill.

## A key leaked

| | |
|---|---|
| Key of CI | new `ssh-keygen`, `deploy_public_key`, `ansible-playbook site.yml --tags platform`, new secret in GitHub |
| Claude, Telegram | revoke it at the provider first, then `secrets.yml`, Ansible, and a release of the application |
| Password of a database | `ALTER USER` in the database, then `secrets.yml`, Ansible, and a release |
| Password of backups | `restic key` adds a new password and removes the old one. Old copies stay readable |

## After every incident

Three lines in the team chat: what happened, how long, what will prevent it. If the runbook did not help, change it the same day.
