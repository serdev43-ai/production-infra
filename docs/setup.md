# From nothing to a working server

[Українською](setup.uk.md)

You need: a Hetzner account, a domain, the five repositories on GitHub, Terraform, Docker and Python on your computer. Steps 1 and 5 cost money.

## 1. The server

Create an API token in the Hetzner console (project → Security → API tokens, read and write).

```bash
cd terraform && cp terraform.tfvars.example terraform.tfvars
```

Write your domain and your public SSH key there. Then:

```bash
export HCLOUD_TOKEN=...
terraform init
terraform apply
terraform output -raw ansible_inventory > ../ansible/inventory.ini
```

If the plan is sold out, choose another `server_type` or `location`. Then set the name servers from `terraform output dns` at your registrar. If DNS stays where it is, use `manage_dns = false` and add the records by hand.

## 2. Telegram and the watchdog

- Create a bot with @BotFather. Write to it, open `https://api.telegram.org/bot<token>/getUpdates` and take `chat.id`.
- Create a check at healthchecks.io or a similar service: period 1 minute, grace 5 minutes. Connect the same Telegram there. This is what notices that the whole server is down.

## 3. Secrets

```bash
ssh-keygen -t ed25519 -N '' -C ci -f deploy_key
python3 scripts/new_secrets.py
```

`ansible/secrets.yml` now has random passwords. Fill in the empty lines. Copy the file to a password manager: **without `backups.password` the backups cannot be read.** Git ignores both files.

## 4. Everything inside the server

Wait until `dig +short grafana.<domain>` shows the address of the server, otherwise there will be no certificate. Connect once with `ssh root@<address>` and compare the fingerprint of the key with the one in the Hetzner console.

```bash
cd ansible
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/ansible-playbook site.yml
```

Open `https://grafana.<domain>`. The page of applications is still empty.

Run the last command again after every change in this repository or in `secrets.yml`. New settings of an application start working with its next release.

## 5. Backups

Create a bucket in Object Storage, in another location than the server. Its keys go to `ansible/secrets.yml` before step 4. The first copy is made with the second release, then every night.

## 6. Releases

In each project on GitHub, Settings → Environments → `production`:

| | |
|---|---|
| Secret `DEPLOY_KEY` | the file `deploy_key` |
| Variable `DEPLOY_HOST` | address of the server |
| Variable `DEPLOY_KNOWN_HOSTS` | `ssh-keyscan -t ed25519 <address>`, compared with the console |

`DEPLOY_HOST` must also be a variable of the repository or the organisation: the job reads it before it enters the environment. Do the same in this repository for the button "Roll back".

Push to `main`. CI runs the tests, builds the images and releases them. Private images need `registry.token` in `secrets.yml`; make packages public or create a token that can only read packages.

## 7. Prove it

```bash
ssh root@<address> 'ops status && ops backup'
```

Stop one worker with `docker stop support-agent-jobs-worker-1`. In about two minutes two messages arrive in Telegram. Start it again with `docker start`.
