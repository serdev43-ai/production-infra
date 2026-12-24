# Від нуля до робочого сервера

[English](setup.md)

Потрібні: акаунт Hetzner, домен, п'ять репозиторіїв на GitHub, а на вашому комп'ютері Terraform, Docker і Python. Кроки 1 і 5 платні.

## 1. Сервер

Створіть токен API у консолі Hetzner (проєкт → Security → API tokens, читання й запис).

```bash
cd terraform && cp terraform.tfvars.example terraform.tfvars
```

Впишіть туди свій домен і публічний SSH-ключ. Далі:

```bash
export HCLOUD_TOKEN=...
terraform init
terraform apply
terraform output -raw ansible_inventory > ../ansible/inventory.ini
```

Якщо тариф розкуплено, виберіть інший `server_type` або `location`. Потім вкажіть у реєстратора домену сервери імен із `terraform output dns`. Якщо DNS лишається там, де є, поставте `manage_dns = false` і додайте записи вручну.

## 2. Telegram і сторож

- Створіть бота через @BotFather. Напишіть йому, відкрийте `https://api.telegram.org/bot<token>/getUpdates` і візьміть `chat.id`.
- Створіть перевірку на healthchecks.io чи в подібному сервісі: період 1 хвилина, запас 5 хвилин. Підключіть там той самий Telegram. Саме він помітить, що лежить увесь сервер.

## 3. Секрети

```bash
ssh-keygen -t ed25519 -N '' -C ci -f deploy_key
python3 scripts/new_secrets.py
```

У `ansible/secrets.yml` уже є випадкові паролі. Заповніть порожні рядки. Збережіть файл у менеджері паролів: **без `backups.password` копії не прочитати.** Обидва файли git ігнорує.

## 4. Усе всередині сервера

Дочекайтеся, поки `dig +short grafana.<домен>` покаже адресу сервера, інакше сертифіката не буде. Один раз підключіться через `ssh root@<адреса>` і порівняйте відбиток ключа з тим, що в консолі Hetzner.

```bash
cd ansible
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/ansible-playbook site.yml
```

Відкрийте `https://grafana.<домен>`. Застосунків там ще немає.

Запускайте останню команду після кожної зміни в цьому репозиторії або в `secrets.yml`. Нові налаштування застосунку починають діяти з його наступним оновленням.

## 5. Резервні копії

Створіть сховище в Object Storage, в іншому місті, ніж сервер. Його ключі впишіть у `ansible/secrets.yml` до кроку 4. Перша копія робиться з другим оновленням, далі щоночі.

## 6. Оновлення

У кожному проєкті на GitHub, Settings → Environments → `production`:

| | |
|---|---|
| Secret `DEPLOY_KEY` | файл `deploy_key` |
| Variable `DEPLOY_HOST` | адреса сервера |
| Variable `DEPLOY_KNOWN_HOSTS` | `ssh-keyscan -t ed25519 <адреса>`, порівняйте з консоллю |

`DEPLOY_HOST` має бути також змінною репозиторію або організації: завдання читає її до входу в середовище. Те саме зробіть у цьому репозиторії для кнопки «Roll back».

Зробіть push у `main`. CI виконає тести, збере образи й викладе їх. Для приватних образів потрібен `registry.token` у `secrets.yml`: або зробіть пакети публічними, або створіть токен лише для читання пакетів.

## 7. Доведіть, що працює

```bash
ssh root@<адреса> 'ops status && ops backup'
```

Зупиніть один воркер: `docker stop support-agent-jobs-worker-1`. Приблизно за дві хвилини в Telegram прийдуть два повідомлення. Запустіть його знову через `docker start`.
