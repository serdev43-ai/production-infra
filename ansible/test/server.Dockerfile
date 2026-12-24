FROM ubuntu:24.04
RUN apt-get update -q && apt-get install -yq --no-install-recommends systemd systemd-sysv openssh-server python3 sudo tzdata >/dev/null && mkdir -p /run/sshd /root/.ssh
CMD ["/sbin/init"]
