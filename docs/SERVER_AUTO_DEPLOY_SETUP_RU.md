# Настройка сервера для автоматического деплоя GitHub Actions

Актуально на 19 декабря 2026 для новых репозиториев `hxjensu`. Перед изменением workflow перепроверяйте актуальные требования в `.github/workflows` каждого репозитория. GitHub Actions деплоит только release из `main`, после успешных обязательных checks; PR сам production не меняет.

## 1. Текущая инфраструктура

| Параметр | Текущее значение |
| --- | --- |
| Сервер | `100.113.87.60`, доступ через Tailscale |
| Deploy user | `bsutdeploy` |
| Checkout | `/home/bsutdeploy/bsut_schedule_infrastructure` |
| Git remote alias | `infrastructure` → `git@github.com:hxjensu/bsut_schedule_infrastructure.git` или поддерживаемый HTTPS URL |
| GitHub deploy tag | `tag:bsut-ci` |
| Production Docker namespace | `hxjensu` |

Deploy user должен иметь доступ к Docker daemon. Членство в группе `docker` фактически эквивалентно root; защищайте SSH key и учётную запись. Не используйте root для GitHub SSH deploy.

Проверенное состояние после Infrastructure main release `50526127060`: stack развернут на commit `76f809ab6a16e3ee6c621ba867f1b3f09020f714`, `Required checks`, static/config checks, шесть image build/scan/publish и deploy успешны. На `/` HTTP 200, API/Rails readiness и Excel health успешны. Подробности tag-ов — в [основном deployment guide](../deploy/DEPLOYMENT_RU.md).

## 2. Настройте отдельного пользователя и SSH на сервере

Проверьте учётную запись из серверной консоли администратора. Если пользователя ещё нет, создайте его, выдайте необходимые права Docker и создайте `~/.ssh/authorized_keys` с публичным deploy key:

```bash
sudo adduser --disabled-password --gecos "" bsutdeploy
sudo usermod -aG docker bsutdeploy
sudo install -d -m 0700 -o bsutdeploy -g bsutdeploy /home/bsutdeploy/.ssh
sudo install -m 0600 -o bsutdeploy -g bsutdeploy /dev/null /home/bsutdeploy/.ssh/authorized_keys
```

Добавьте в `authorized_keys` только публичную часть ключа, приватная часть остаётся GitHub Environment secret. Проверьте `id bsutdeploy`, `docker ps` под deploy user, SSH login по ключу и ограничения firewall. Не оставляйте парольный SSH вход без необходимости.

Получите SSH host public key сервера из доверенного источника/консоли провайдера и проверьте fingerprint независимо. Только после проверки запишите корректную строку `known_hosts`; одного непроверенного `ssh-keyscan` недостаточно.

## 3. Подготовьте clean infrastructure checkout

Workflow использует существующий проектный каталог и откажется продолжать, если он не Git checkout нужного репозитория, имеет незакоммиченные изменения, Redis data directory отсутствует/пустой/лежит внутри checkout или Compose config невалидна.

```bash
sudo -u bsutdeploy git clone --branch main git@github.com:hxjensu/bsut_schedule_infrastructure.git /home/bsutdeploy/bsut_schedule_infrastructure
sudo -u bsutdeploy git -C /home/bsutdeploy/bsut_schedule_infrastructure status --short --branch
sudo -u bsutdeploy git -C /home/bsutdeploy/bsut_schedule_infrastructure remote add infrastructure git@github.com:hxjensu/bsut_schedule_infrastructure.git
```

Если checkout уже существует, не удаляйте его и не запускайте `git reset --hard` вручную, пока не проверены локальные данные, bind mounts и secrets. Удалённый workflow fetches точный release SHA и обновляет tracked source. Он не должен быть хранилищем Redis data, backups или секретов.

SSH remote `infrastructure` требует отдельный GitHub deploy key с минимальным read-only доступом к infrastructure repository. Публичный ключ добавьте в GitHub repo deploy keys; приватный храните в `~bsutdeploy/.ssh/` с правами `0600` и укажите в SSH config для GitHub. Проверьте host key GitHub доверенным способом и выполните `sudo -u bsutdeploy ssh -T git@github.com` и `git -C ... fetch infrastructure main`. Не переиспользуйте GitHub Actions → server key для Server → GitHub.

Храните Redis bind-mounted data directory вне checkout, непустым и на постоянном диске. Не переносите туда пустую папку и не удаляйте её. До переноса существующей Redis persistence сделайте отдельную копию и проверьте восстановление.

Настройте `.env.local`, `deploy/generated/compose.env`, file secrets и private directories от `bsutdeploy` с правами `0600`/`0700`, в соответствии с [основным гайдлайном deployment](../deploy/DEPLOYMENT_RU.md) и скриптом `deploy/bin/init-env.py`. Не добавляйте реальные secret files в Git. Поскольку автоматический update делает checkout update, все необходимые приватные файлы и постоянные volumes должны быть вне tracked-файлов и сохранены.

Проверки от `bsutdeploy`:

```bash
cd /home/bsutdeploy/bsut_schedule_infrastructure
git status --short --branch
python3 deploy/bin/check-private-config.py --require-file-secrets
./deploy/bin/compose.sh config --quiet
./deploy/bin/compose.sh config --images
```

`config --images` безопасен для отображения, но не публикуйте полную Compose config/env output: они могут содержать секреты.

## 4. Настройте Tailscale GitHub OIDC

Infrastructure workflow задаёт `permissions: id-token: write`, подключает runner через `tailscale/github-action` и просит тег `tag:bsut-ci`. Настройте доверенный OIDC client в Tailscale Admin Console, разрешите этому client выдавать только tag `tag:bsut-ci`, а в ACL/grants разрешите `tag:bsut-ci` соединение с IP сервера и SSH-портом. Не разрешайте общий доступ ко всей tailnet. Держите Tailscale auth/ACL ключи вне приложения и не публикуйте их.

В GitHub `production` Environment добавляются два values из Tailscale OIDC конфигурации:

- `TS_OAUTH_CLIENT_ID`
- `TS_AUDIENCE`

Проверяйте их в environment workflow через ручной infrastructure `Server connectivity preflight`, если он доступен в текущем `main`; он проверяет SSH/Docker/Compose, не выполняя deploy. Не пишите значения в логи или чат. Убедитесь, что сервер и GitHub runner действительно видят друг друга в tailnet.

## 5. Настройте GitHub Environments, secrets и variables

Повторите `production` Environment в каждом из четырёх репозиториев:

- `hxjensu/bsut_schedule_infrastructure`
- `hxjensu/bsut_schedule_api`
- `hxjensu/bsut_schedule_frontend`
- `hxjensu/bsut_schedule_excel_processor`

### Secrets

Workflow ожидает эти secret names:

| Secret | Назначение |
| --- | --- |
| `DOCKERHUB_USERNAME` | Docker Hub login user |
| `DOCKERHUB_TOKEN` | новый Docker Hub access token/PAT с правом push нужных images |
| `DEPLOY_HOST` | Tailscale IP сервера или приватный DNS name |
| `DEPLOY_USER` | `bsutdeploy` |
| `DEPLOY_PATH` | `/home/bsutdeploy/bsut_schedule_infrastructure` |
| `DEPLOY_PORT` | SSH порт, обычно `22` |
| `DEPLOY_SSH_PRIVATE_KEY` | приватный deploy key, публичная часть в `authorized_keys` |
| `DEPLOY_KNOWN_HOSTS` | проверенная строка host key для SSH known_hosts |
| `TS_OAUTH_CLIENT_ID` | Tailscale GitHub OIDC client ID |
| `TS_AUDIENCE` | audience этого OIDC client |

Добавляйте secrets одинаково в каждом Environment, где workflow их использует. Для новых values пользуйтесь GitHub `Settings → Environments → production → Environment secrets`; никогда не вставляйте токен или private key в чат. Уже опубликованный/раскрытый Docker token должен быть revoked, после чего новый token сохраняется только как secret.

### Variable

`AUTO_DEPLOY` — **Environment variable**, не secret. `false` разрешает проверку/публикацию release по workflow, но пропускает SSH rollout. `true` включает автодеплой после successful release gate. Установите `true` только в тех repos, которые уже проверены; не создавайте duplicate `AUTO_DEPLOY` одновременно в repository-level variables и environment variable.

Перед включением проверьте все secret names, доступ к Tailnet, правильный deploy user/path, чистый checkout, private configuration, disk headroom, PostgreSQL/MinIO backups и миграционные ограничения. У пользователя ранее было `AUTO_DEPLOY=true` для API и frontend; инфраструктурный run #130 также выполнил deploy. Текущее состояние values проверяйте через GitHub Settings, сами значения не публикуйте.

## 6. Защитите `main` и проверьте CI

В каждом репозитории установите ruleset/branch protection для `main`:

1. Require pull request before merging.
2. Require status checks to pass; выберите check именно `Required checks` для соответствующего репозитория.
3. Block force pushes и branch deletion.
4. Разрешите обновление ветки из актуального `main` до merge.
5. Не обходите protections прямым push в `main`.

PR check не публикует production image и не deploy. После merge в `main` release workflow проходит checks, строит образ по commit SHA, сканирует image относительно committed Trivy baseline, публикует immutable tag `sha-<full-commit-SHA>`, затем при `AUTO_DEPLOY=true` выполняет deploy из инфраструктурного checkout. `skipped` означает, что этап не выполнялся.

Для инфраструктуры выпускаются `table-scheduler`, `table-redis`, `table-postgres`, `table-clamav-signatures`, `table-minio-init`, `table-edge`. Rails, API, Excel images публикуются workflow соответствующих репозиториев. Сохраните registry digest из release/artifact логов при каждом релизе; теги SHA должны быть защищены от перезаписи через Docker Hub permissions.

## 7. Проверка после включения

После слияния тестового небольшого PR дождитесь полного main workflow, включая publication/deploy. С сервера проверьте:

```bash
cd /home/bsutdeploy/bsut_schedule_infrastructure
./deploy/bin/compose.sh ps
./deploy/bin/compose.sh exec -T nginx nginx -t
./deploy/bin/compose.sh exec -T api_geteway curl -fsS http://127.0.0.1:2300/readyz
./deploy/bin/compose.sh exec -T --index 1 schedule_web curl -fsS http://127.0.0.1:3000/readyz
./deploy/bin/compose.sh exec -T excel_processor python -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:5000/health", timeout=5).status)'
curl -fsS -o /dev/null -w 'HTTP %{http_code}\n' http://127.0.0.1/
python3 deploy/bin/compose-security-summary.py --check-runtime --ignore-runtime-service clamav_signatures
df -h /
```

Ожидается `HTTP 200`, API `ready`, Rails `ready` (`redis:true`, `api:true`), Excel `200`, runtime summary passed для остальных services. `clamav_signatures` может быть `starting`/`unhealthy` до возвращения antivirus scanning; он исключён отдельным именем, все остальные runtime checks остаются включены. Не исключайте сервисы шире без отдельного review.

## 8. Восстановление при неудачном деплое

1. Откройте неуспешный Actions job и определите точный этап (publish, Tailscale/SSH, миграция, readiness, runtime summary).
2. Не запускайте второй деплой одновременно. Не делайте `compose down -v`, `volume prune`, `reset --hard` на незнакомом checkout или массовый Docker prune.
3. Проверьте `docker ps`, `docker compose logs` без печати secrets, `df -h /`, `.env.local` permissions и Compose image selection.
4. Если миграция уже прошла, не подменяйте приложение предыдущим image без проверки schema compatibility. Используйте совместимый rollback plan и проверенную backup копию.
5. Успешный `compose up` не заменяет PostgreSQL и MinIO restore drill. В текущей репетиции PostgreSQL dump восстановлен в отдельную временную DB на том же серверном instance; production DB оставлена без изменений. MinIO archive проверен по checksum, но отдельное MinIO restore rehearsal ещё требуется.

Текущий PostgreSQL warning: база создана с collation 2.31, серверная ОС предоставляет 2.41. Не запускайте `ALTER DATABASE ... REFRESH COLLATION VERSION` автоматически; сначала спланируйте индексы/maintenance. Текущий root disk 14 GB и после публикации использовано около 12 GB; проверяйте свободное место до каждого image rollout.
