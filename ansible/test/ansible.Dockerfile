FROM python:3.14-slim
RUN apt-get update -q && apt-get install -yq --no-install-recommends openssh-client >/dev/null && pip install -q --no-cache-dir "ansible-core>=2.20,<2.22" ansible-lint
WORKDIR /repo/ansible
