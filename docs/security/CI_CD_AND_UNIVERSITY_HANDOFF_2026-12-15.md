# GitHub Actions, CI/CD и перенос в репозитории университета

Дата: 15 декабря 2026 года. Документ описывает настройки четырёх текущих репозиториев, выпуск контейнерных образов и автоматический deploy на Linux-сервер. Он не утверждает, что production уже обновлён: для этого нужны секреты GitHub, подготовленный сервер и успешные Actions.

## Что подготовлено

| Репозиторий | Что проверяет Actions | Что публикует и разворачивает |
| --- | --- | --- |
| Инфраструктура (`milk_schedule_infrastructure`) | Python compile, Bandit, Semgrep, Gitleaks, Trivy для Docker/Compose конфигурации; опционально SonarQube | Scheduler, Redis, PostgreSQL, ClamAV signatures, MinIO initializer, Nginx; затем полный deploy |
| API (`milk_schedule_api`) | Ruby syntax, bundler-audit, Semgrep, Gitleaks, RSpec; опционально SonarQube | `xjensu/table-api`, затем миграции и связанные API workers |
| Excel processor (`milk_schedule_excel_processor`) | compileall, Bandit, pip-audit, Semgrep, pytest, Gitleaks; опционально SonarQube | `xjensu/excel-processor` |
| Rails frontend (`milk_schedule_frontend`) | Brakeman, importmap audit, RuboCop, Rails tests, Semgrep, Gitleaks; опционально SonarQube | `xjensu/table-bsut-by` |

После проверки исходников workflow собирает образ с неизменяемым тегом `sha-<полный commit SHA>`, проверяет его Docker Scout на Critical/High CVE, публикует в Docker Hub только при успешном сканировании и может вызвать серверный deploy. Любая упавшая обязательная проверка блокирует публикацию/развёртывание. `AUTO_DEPLOY` выключен, пока вы явно не включите его.

## Перед включением автоматического deploy

1. Убедитесь, что репозитории содержат только разрешённый для передачи исходный код, файлы приложения, необходимые deployment-файлы и актуальные отчёты. Не публикуйте `.env`, `.env.local`, `deploy/generated`, резервные копии, дампы, пользовательские данные и ключи. Не переписывайте историю личного GitHub поверх университетского репозитория, если университет ожидает чистую историю.
2. Проверьте, что GitHub Actions для каждого репозитория разрешены организационной политикой, а Docker Hub namespace и сервер доступны из GitHub-hosted runners.
3. На сервере сначала один раз вручную выполните подготовку ОС, firewall, systemd recovery/signature timers и Compose. Используйте актуальный `deploy/DEPLOYMENT_GUIDE.md`, настройте `.env.local`, `deploy/generated/compose.env`, резервное копирование и восстановление. Автоматический job не устанавливает системные службы с правами root.
4. Первое включение автоматического deploy делайте после успешных CI проверок, проверки Docker Hub тегов, проверки PostgreSQL/MinIO backups и rehearsal восстановления. До этого оставьте `AUTO_DEPLOY` отсутствующим или `false`.
5. Учтите: пользователь Linux, имеющий доступ к Docker socket/группе `docker`, фактически обладает root-эквивалентными возможностями на Docker-хосте. Выделите отдельного пользователя для deploy, не используйте персональный SSH-ключ, ограничьте GitHub Environment, защищайте ветку и немедленно отзывайте ключ при утечке.

## Настройка GitHub в каждом репозитории

Повторите шаги для инфраструктуры, API, Excel и Rails frontend. GitHub Secrets не разделяются автоматически между четырьмя репозиториями.

### 1. Создать Environment

Откройте `Settings → Environments → New environment`, создайте `production`. При необходимости добавьте required reviewers и ограничьте разрешённые deployment branches только `main` (или временной release-веткой, которую вы сознательно используете). Environment secrets доступны только job-ам с `environment: production`.

В `Settings → Secrets and variables → Actions → Variables` создайте repository variable:

| Variable | Значение |
| --- | --- |
| `AUTO_DEPLOY` | Начните с `false`; задайте `true`, только когда готовы к немедленному deploy каждого commit в целевой ветке. Это repository variable, потому что workflow читает его до старта job-а Environment. |
| `SONAR_HOST_URL` | Необязательно. URL вашего SonarQube Server или SonarQube Cloud endpoint. Пока variable отсутствует, Sonar job будет skipped. |

В `Settings → Secrets and variables → Actions → Environment secrets` для `production` добавьте:

| Secret | Содержание |
| --- | --- |
| `DOCKERHUB_USERNAME` | Отдельный Docker Hub robot/service account username, если доступен; не используйте личный пароль. |
| `DOCKERHUB_TOKEN` | Docker Hub access token с правом push к требуемым репозиториям. |
| `DEPLOY_HOST` | DNS-имя или публичный IP вашего сервера. |
| `DEPLOY_USER` | Отдельный Linux deploy user. |
| `DEPLOY_PORT` | SSH порт, обычно `22`. |
| `DEPLOY_PATH` | Абсолютный путь существующего инфраструктурного checkout, например `/srv/milk_schedule`. Путь не должен содержать пробелы. |
| `DEPLOY_SSH_PRIVATE_KEY` | Отдельный приватный SSH deploy key. Не помещайте ключ в репозиторий или `.env`. |
| `DEPLOY_KNOWN_HOSTS` | Проверенная строка `known_hosts` для сервера (`host ssh-ed25519 ...`), полученная/сверенная через доверенный канал. Не выключайте проверку host key. |
| `SONAR_TOKEN` | Необязательно. Токен соответствующего Sonar project; нужен при заданном `SONAR_HOST_URL`. |

Откройте доступ на push в Docker Hub только тем репозиториям, которые workflow публикует. Для инфраструктуры это `table-scheduler`, `table-redis`, `table-postgres`, `table-clamav-signatures`, `table-minio-init`, `table-edge`; для приложений — `table-api`, `excel-processor`, `table-bsut-by`.

### 2. SonarQube

Создайте отдельные Sonar projects по project key из `sonar-project.properties` каждого репозитория. Добавьте `SONAR_HOST_URL` как Actions variable, `SONAR_TOKEN` как `production` secret. Workflow ожидает Quality Gate и завершится ошибкой при его провале. Sonar необязателен для запуска базового workflow; Brakeman/Semgrep/dependency scanners от него не зависят.

### 3. Защита ветки

На странице `Settings → Rules → Rulesets` (или `Branches`) для `main` включите pull request перед merge, обязательные статические проверки, запрет force push и удаление ветки. Запретите изменения workflow без review. Если нужно автоматическое развёртывание каждого commit, merge/push в `main` запускает его сразу; включённый Environment reviewer может задержать выполнение до одобрения.

Workflows сейчас также содержат имена текущих `codex/...` веток. Для передачи проекта университету сделайте `main` default branch и в соответствующих `on.push.branches` и deploy `if` оставьте `main`. Не добавляйте feature-ветки в production allowlist.

## Настройка сервера

### 1. Базовый checkout и SSH доступ

На сервере должен быть подготовленный каталог приложения с инфраструктурным checkout и настроенным remote `infrastructure`. Например:

```bash
sudo install -d -o milkdeploy -g milkdeploy -m 0750 /srv/milk_schedule
sudo -u milkdeploy git clone --branch main git@github.com:UNIVERSITY/milk_schedule_infrastructure.git /srv/milk_schedule
sudo -u milkdeploy git -C /srv/milk_schedule remote add infrastructure git@github.com:UNIVERSITY/milk_schedule_infrastructure.git
```

Если каталог уже является клоном, не клонируйте поверх него: проверьте `git remote -v`, рабочие изменения и настроенный `infrastructure` remote. В Actions `DEPLOY_PATH` указывает на этот путь. Deploy job делает `git fetch infrastructure <branch>` и `git reset --hard FETCH_HEAD`; поэтому этот checkout должен быть выделен под автоматический deploy, а все секреты/генерируемые настройки должны лежать в игнорируемых файлах `deploy/generated` и `.env.local`.

Нужны **два разных SSH направления**: `DEPLOY_SSH_PRIVATE_KEY` даёт runner-у доступ к серверу; отдельно серверный `milkdeploy` должен уметь читать infrastructure GitHub repository, потому что `git fetch` выполняет сам сервер. Создайте на сервере отдельный read-only key и добавьте его как read-only deploy key инфраструктурного GitHub repository:

```bash
sudo -u milkdeploy ssh-keygen -t ed25519 -f /home/milkdeploy/.ssh/infra_readonly -N ''
sudo cat /home/milkdeploy/.ssh/infra_readonly.pub
```

Добавьте выведенный public key в `Settings → Deploy keys` нужного infrastructure repo без write access. В `/home/milkdeploy/.ssh/config` укажите host alias `github-infra` с `HostName github.com`, `User git`, `IdentityFile /home/milkdeploy/.ssh/infra_readonly` и `IdentitiesOnly yes`; защитите config и private key правами `0600`. Установите remote с alias и проверьте fetch:

```bash
sudo -u milkdeploy git -C /srv/milk_schedule remote set-url infrastructure git@github-infra:UNIVERSITY/milk_schedule_infrastructure.git
sudo -u milkdeploy git -C /srv/milk_schedule fetch infrastructure main
```

Добавьте публичную часть отдельного deploy key в `~milkdeploy/.ssh/authorized_keys`; права `.ssh` и файла должны быть `0700` и `0600`. Используйте проверенную запись сервера в `DEPLOY_KNOWN_HOSTS`. SSH доступ с этим ключом позволяет запускать deployment от имени `milkdeploy`; ограничьте ключ и аккаунт средствами вашего SSH сервера и не используйте его для интерактивной админской учётной записи.

### 2. Docker и приватные файлы

Установите совместимые Docker Engine и Compose plugin. Пользователь `milkdeploy` должен запускать `docker compose` без интерактивного `sudo`; это обычно требует доступа к Docker socket, который надо считать root-эквивалентным. Владелец checkout и `deploy/generated` должен быть `milkdeploy`. Не запускайте меняющиеся из Git файлы `deploy.sh`/Compose как root из CI.

Подготовьте `.env.local` и `deploy/generated/compose.env` по deployment guide. Ограничьте их режимом `0600`, каталоги с секретами — `0700`; настройте значения и проверку `deploy/bin/check-private-config.py`. Настройте Docker Hub pull credentials для deploy user, если образы закрытые. Не добавляйте рабочие env файлы в Git.

До production запуска проверьте:

```bash
cd /srv/milk_schedule
git status --short
./deploy/bin/compose.sh config --quiet
./deploy/bin/compose.sh ps
./deploy/bin/compose.sh exec -T db pg_isready
./deploy/bin/compose.sh exec -T minio /usr/bin/silo healthcheck ready
```

Настройте расписание PostgreSQL и MinIO backup и выполните restore rehearsal на изолированной среде. Держите копии вне Docker volumes и вне единственного сервера. Автоматический API deploy создаёт и проверяет PostgreSQL dump перед миграциями; это не заменяет отдельный MinIO backup и проверенное восстановление.

### 3. Первая ручная установка

На сервере вручную запустите уже существующие шаги установки firewall/recovery/signature timers и согласованный первоначальный deployment по `deploy/DEPLOYMENT_GUIDE.md`. Эти OS-level операции требуют `sudo`; выполнять их из GitHub Actions не нужно. Проверьте `/readyz`, Nginx, API, Rails и Excel health endpoints, затем посмотрите логи и расписания systemd timers.

Обратите внимание: первая установка также должна обеспечить на сервере актуальный `deploy/bin/deploy-image.sh`, который используют workflows API, Rails и Excel. Он поставляется инфраструктурным репозиторием. Сначала разверните инфраструктурную ветку, затем включайте app deploy.

## Как устроен автоматический выпуск

1. Push и pull request запускают проверки исходников. Pull request не публикует образы и не имеет доступа к production deploy secrets.
2. После успешных проверок push в разрешённую ветку и `AUTO_DEPLOY=true` собирает image с тегом `sha-<commit SHA>`.
3. Docker Scout сканирует image. При Critical/High результатах job останавливается; image не публикуется и сервер не меняется. Не отключайте этот блок, чтобы «протащить» сборку. Сначала обновите базовый пакет/image или документируйте и сознательно пересмотрите конкретный сигнал.
4. После успешного scan image отправляется в Docker Hub; затем SSH job обновляет инфраструктурный checkout и вызывает `deploy.sh` либо `deploy-image.sh`.
5. API deploy делает проверенный PostgreSQL backup и запускает миграции перед заменой API и его workers. Web/Excel deployment меняет только соответствующий сервис. Rollback не автоматический: применяйте проверенный предыдущий immutable tag и учитывайте совместимость уже применённых DB migrations.

Автоматические deploy доступны только из перечисленных в workflow веток. Чтобы сразу деплоить любой commit в production, отправляйте его в целевую защищённую ветку `main`; не открывайте deploy для произвольных веток.

## Настройка нового чистого набора GitHub repositories для университета

1. С университетом выберите владельца/organization, приватность, лицензии и точные имена четырёх repositories. Не создавайте public repositories до проверки прав на исходники, университетские данные, дипломные материалы и секреты. Секреты, файлы студентов и базы не должны попадать в Git вообще.
2. Создайте пустые repositories в GitHub без автогенерации README/license, чтобы избежать конфликта первого push. Имена и remote URLs замените на согласованные значения.
3. Сначала закоммитьте и запушьте разрешённые изменения в текущие репозитории. Затем создайте отдельную staging-копию **только текущих tracked файлов** для каждого проекта (не переносите `.git`, ignored файлы или untracked data), проверьте её содержимое, инициализируйте новую историю и отправьте её в университетский remote:

```bash
git clone --depth 1 --branch main git@github.com:Xjensu/milk_schedule_infrastructure.git university-infra
cd university-infra
rm -rf .git
git init -b main
git add -A
git status --short
git diff --cached --name-only
git diff --cached --check
git commit -m "Initial university project import"
git remote add origin git@github.com:UNIVERSITY/milk_schedule_infrastructure.git
git push -u origin main
```

Повторите отдельно с корректными source URL для API, Excel и Rails. Если исходная рабочая ветка ещё не `main`, замените `--branch main` её согласованным именем. Перед `git add -A` откройте `.gitignore`, проверьте `git status` и staged filenames. Эта процедура создаёт новую историю из последнего snapshot; она не переносит прошлые commits и намеренно не скрывает историю простым `git filter-branch`. Нельзя запускать эту процедуру в единственной рабочей копии: `rm -rf .git` удаляет локальную историю этой staging-копии.

4. После первого push в каждом новом репозитории проверьте наличие `.github/workflows`, `sonar-project.properties`, `dependabot.yml`, Dockerfile, lockfiles и нужных deployment files. Для нового владельца обновите `DOCKERHUB` namespace, image names, registry tags, project keys SonarQube, ветки в workflow и server remote URLs до включения Actions.
5. Настройте `production` Environment, variables/secrets, branch protection, Dependabot и секреты по разделам выше. Обновите server checkout на инфраструктурный репозиторий университета и его SSH remote `infrastructure`.
6. Сначала выполните пробный push, дождитесь CI, соберите и проверьте образы без deploy. Только после тестового restore и осмотра тега включите `AUTO_DEPLOY=true`. Для новой организации повторно проверьте Actions organization policy и разрешённые GitHub Actions.

## Устранение проблем

- **Нет Docker Hub push:** проверьте Environment secrets и токен с write permission к каждому image repository.
- **SSH `Host key verification failed`:** пересверьте `DEPLOY_KNOWN_HOSTS` независимым каналом; не отключайте `StrictHostKeyChecking`.
- **Remote branch не найден:** проверьте, что серверный remote `infrastructure` ведёт в нужный университетский репозиторий и содержит deploy branch.
- **`deploy-image.sh` отсутствует:** сначала обновите инфраструктурный репозиторий на сервере, где поставляется этот скрипт.
- **Scout блокирует image:** ознакомьтесь с SARIF в GitHub Code Scanning и обновите базовый image/пакет. Существующие результаты Docker Scout 13 декабря содержали оставшиеся High сигналы; они устаревшие и должны быть подтверждены свежим scan, а не объявлены автоматически устранёнными.
- **Sonar skipped:** это нормально, пока `SONAR_HOST_URL` не задан. Чтобы включить Sonar, создайте Sonar projects и добавьте host variable вместе с token secret.
- **Healthcheck не проходит:** смотрите logs только нужного сервиса, readiness, заполненность диска, Docker events и доступ к зависимостям. Не очищайте volumes как способ восстановления.

## Текущий статус и ограничения

Workflow-файлы готовы в четырёх рабочих репозиториях, но push, GitHub secrets, Sonar server, server SSH key и server-side rollout не выполняются автоматически этой документацией. Публичные GitHub Actions API можно проверить только после push; без `gh` CLI результат надо смотреть во вкладке `Actions` каждого репозитория. Известные scanner findings могут блокировать выпуск; это ожидаемое безопасное поведение. Полный список findings и статусы fixes приведены в `FINAL_SECURITY_REPORT_2026-12-15.md`.
