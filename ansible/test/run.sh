#!/usr/bin/env bash
# Sets up a real Ubuntu with systemd in a container over SSH, twice, and checks what the key of CI can do. Needs only Docker.
set -euo pipefail
cd "$(dirname "$0")/../.."

docker build -q -t infra-test-server -f ansible/test/server.Dockerfile ansible/test > /dev/null
docker build -q -t infra-test-ansible -f ansible/test/ansible.Dockerfile ansible/test > /dev/null

work="$(mktemp -d)"
cleanup() {
  docker rm -fv infra-test-server > /dev/null 2>&1 || true
  docker network rm infra-test > /dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT

ssh-keygen -q -t ed25519 -N '' -f "$work/admin"
ssh-keygen -q -t ed25519 -N '' -f "$work/ci"
python3 scripts/new_secrets.py "$work/secrets.yml" > /dev/null
python3 - "$work" << 'PY'
import pathlib, sys
work = pathlib.Path(sys.argv[1])
text = (work / "secrets.yml").read_text()
for old, new in {
    'acme_email: ""': 'acme_email: "admin@example.test"',
    'deploy_public_key: ""': f'deploy_public_key: "{(work / "ci.pub").read_text().strip()}"',
    'address: "ghcr.io/"': 'address: "ghcr.io/Example"',
    'repository: ""': 'repository: "s3:https://storage.example.test/backups"',
    'EMAIL: ""': 'EMAIL: "admin@example.test"',
}.items():
    assert old in text, old
    text = text.replace(old, new)
(work / "secrets.yml").write_text(text)
PY

docker network create infra-test > /dev/null
docker run -d --name infra-test-server --hostname server --network infra-test --privileged --cgroupns private \
  --tmpfs /run --tmpfs /tmp -v /var/lib/docker -v /var/lib/containerd infra-test-server > /dev/null
docker exec -i infra-test-server sh -c 'cat > /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys' < "$work/admin.pub"

controller() {
  docker run --rm --network infra-test -v "$PWD:/repo:ro" -v "$work:/work" -e ANSIBLE_HOST_KEY_CHECKING=false -e ANSIBLE_FORCE_COLOR=false infra-test-ansible "$@"
}
play() {
  controller ansible-playbook -i 'infra-test-server,' -u root --private-key /work/admin site.yml \
    -e '{"domain": "example.test", "secrets_file": "/work/secrets.yml", "start_platform": false, "kernel_settings": false, "swap_gb": 0}' "$@"
}
sed 's/^  hosts: server$/  hosts: all/' ansible/site.yml > "$work/site.yml"
cp -R ansible "$work/ansible" && cp "$work/site.yml" "$work/ansible/site.yml" && cp -R platform apps ops incidents "$work/"
controller() {
  docker run --rm --network infra-test -v "$work:/work" -w /work/ansible -e ANSIBLE_HOST_KEY_CHECKING=false infra-test-ansible "$@"
}

for _ in $(seq 30); do docker exec infra-test-server systemctl is-active -q ssh.socket ssh 2> /dev/null && break; sleep 1; done
play
echo "--- second run"
play | tee "$work/second"
grep -Eq 'changed=0 .*failed=0' "$work/second" || { echo "FAIL: the second run changed something"; exit 1; }
echo "OK: the second run changes nothing"

ci() { controller ssh -i /work/ci -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR deploy@infra-test-server "$@"; }
ci status | grep -q '^support-agent' || { echo "FAIL: CI cannot see the status"; exit 1; }
echo "OK: the key of CI sees the status"
for command in "" "bash" "deploy support-agent 1; id" "backup" "cat /etc/platform/platform.env" "restore support-agent latest --yes"; do
  if output="$(ci "$command" 2>&1)" || ! grep -q '^Allowed:' <<< "$output"; then echo "FAIL: CI could run '$command': $output"; exit 1; fi
done
if controller sftp -b /dev/null -i /work/ci -o StrictHostKeyChecking=no deploy@infra-test-server 2> /dev/null; then echo "FAIL: CI can copy files"; exit 1; fi
echo "OK: the key of CI cannot do anything else"

inside() { docker exec infra-test-server sh -c "$1" 2>&1; }
must() { output="$(inside "$2")" || { echo "FAIL: $1: $output"; exit 1; }; }
must_not() { if inside "$2" > /dev/null; then echo "FAIL: $1"; exit 1; fi; }
must "SSH accepts passwords" 'test "$(sshd -T | grep -ciE "^(passwordauthentication no|permitrootlogin (without|prohibit)-password|x11forwarding no)$")" = 3'
must "secrets are readable for others" 'test -z "$(find /etc/platform -type f -perm /077)"'
must_not "the user of CI reads secrets" 'su -s /bin/sh deploy -c "cat /etc/platform/platform.env"'
must_not "the user of CI starts other commands" 'su -s /bin/sh deploy -c "sudo -n /usr/local/bin/ops backup"'
must "the backup is not scheduled" 'systemctl is-enabled ops-backup.timer && systemctl list-timers ops-backup.timer | grep -q 03:'
must "the units have errors" 'systemd-analyze verify /etc/systemd/system/ops-backup.service /etc/systemd/system/ops-backup.timer'
echo "OK: passwords are off, secrets are closed, the backup is scheduled"
