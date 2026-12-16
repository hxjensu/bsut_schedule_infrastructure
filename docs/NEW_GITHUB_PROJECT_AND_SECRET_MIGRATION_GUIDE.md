# Запуск новых GitHub-репозиториев и настройка деплоя

**Обновлено: 16 декабря 2026 года.** Руководство начинается с текущего состояния: GitHub-аккаунт и четыре пустых репозитория уже созданы, исходники перенесены в них отдельными чистыми снимками `main`. Историю старых веток не переносили: в ней есть устаревшие рабочие ветки и срабатывания сканера секретов. После переноса каждый репозиторий нужно клонировать заново; старые локальные checkout и их `origin` указывают на прежние личные репозитории.

## 1. Новые репозитории

| Назначение | GitHub-репозиторий | Исходный локальный проект |
| --- | --- | --- |
| Инфраструктура и деплой | [`bsut_schedule_infrastructure`](https://github.com/hxjensu/bsut_schedule_infrastructure) | корень старой рабочей папки |
| API | [`bsut_schedule_api`](https://github.com/hxjensu/bsut_schedule_api) | `apps/api_geteway` |
| Веб-приложение Rails | [`bsut_schedule_frontend`](https://github.com/hxjensu/bsut_schedule_frontend) | `apps/schedule_web` |
| Обработка Excel | [`bsut_schedule_excel_processor`](https://github.com/hxjensu/bsut_schedule_excel_processor) | `apps/excel_processor` |

Веб-репозиторием является Rails checkout: в нём находится актуальный интерфейс и декабрьский редизайн админ-панели. Старый React checkout `apps/frontend` не заменяет Rails-приложение и в этот релиз не включён.

Новые снимки `main` включают только отслеживаемые файлы выбранных исходных ревизий. Они не включают старую Git-историю, `.env*`, ключи, локальные базы, резервные копии, неотслеживаемые университетские материалы и незакоммиченные изменения. Старая локальная папка не переключена на новые remote: используйте новые клоны из этого руководства.

## 2. Что делать дальше: клонировать и проверить

Создайте на своём компьютере чистую рабочую папку и клонируйте четыре репозитория:

```bash
mkdir -p "$HOME/bsut-schedule"
cd "$HOME/bsut-schedule"
git clone git@github.com:hxjensu/bsut_schedule_infrastructure.git infrastructure
git clone git@github.com:hxjensu/bsut_schedule_api.git api
git clone git@github.com:hxjensu/bsut_schedule_frontend.git frontend
git clone git@github.com:hxjensu/bsut_schedule_excel_processor.git excel_processor
```

Проверьте, что основной веткой в каждом клоне стала `main`, а удалённый адрес относится к новому аккаунту:

```bash
for repo in infrastructure api frontend excel_processor; do
  printf '\n--- %s ---\n' "$repo"
  git -C "$repo" status --short --branch
  git -C "$repo" remote -v
done
```

Откройте GitHub и проверьте, что в каждом проекте есть исходники, `main` выбрана основной веткой, а в истории виден первоначальный импорт. Не копируйте в новые клоны старую папку `deploy/generated`, `.env.local`, `storage`, `backups`, `node_modules` или `vendor/bundle`.

## 3. Подготовить репозитории GitHub

В каждом проекте откройте **Settings → Branches** и защитите `main`: запретите прямой push, потребуйте pull request и успешные проверки CI/security. Дайте `GITHUB_TOKEN` только необходимые права; workflow должны запрашивать дополнительные разрешения на уровне отдельных job.

В **Settings → Actions → General** включите Actions и проверьте политику разрешённых actions организации. Если действия заблокированы на аккаунте или организацией, попросите администратора университета или GitHub Support подтвердить допустимое решение. Не используйте новый аккаунт для обхода блокировки прежнего аккаунта.

В каждом репозитории, который собирает или выкладывает образы, создайте Environment `production`, ограничьте его веткой `main` и сначала оставьте автоматический деплой выключенным. Возможности защиты Environment и хранения его секретов зависят от тарифа GitHub и видимости репозитория; проверьте актуальные [условия Environment](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).

Задайте Actions Variables по мере необходимости:

| Variable | Значение на первом этапе |
| --- | --- |
| `AUTO_DEPLOY` | `false` |
| `CODE_SCANNING_ENABLED` | `true`, только если Code Scanning доступен и включён; иначе не задавать |
| `SONAR_HOST_URL` | URL SonarQube, если он настроен; иначе не задавать |

`CODE_SCANNING_ENABLED` и `SONAR_HOST_URL` задавайте как **repository Variables**: задания сканирования не используют Environment `production`, поэтому Environment Variables им не видны. `SONAR_TOKEN` для этих заданий храните как repository Secret. `AUTO_DEPLOY` можно задать как Variable в Environment `production`: публикация образов будет идти после успешного CI, а шаг деплоя останется пропущен, пока значение не станет `true`.

Создайте Environment Secrets только в репозиториях, чьи workflow их используют:

| Secret | Назначение |
| --- | --- |
| `DOCKERHUB_USERNAME` | отдельная учётная запись автоматизации Docker Hub |
| `DOCKERHUB_TOKEN` | отзываемый токен с правом push только нужных образов |
| `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_PORT`, `DEPLOY_PATH` | SSH-подключение workflow к серверу и путь checkout |
| `DEPLOY_SSH_PRIVATE_KEY` | приватный ключ runner → сервер |
| `DEPLOY_KNOWN_HOSTS` | проверенный ключ хоста сервера |
| `SONAR_TOKEN` | токен SonarQube, только если задан `SONAR_HOST_URL` |

Docker Hub — отдельная система: имя GitHub `hxjensu` не определяет имя Docker Hub. Укажите существующий namespace, где будут публиковаться образы, и согласуйте его с Compose-файлами, workflow, скриптами деплоя и манифестами релизов. Создайте Docker Hub access token вместо пароля аккаунта; используйте [минимальные права токена](https://docs.docker.com/security/access-tokens/).

Для новых workflow заданы такие образы:

| Назначение | Docker Hub image |
| --- | --- |
| Rails web | `hxjensu/bsut-schedule-frontend` |
| API | `hxjensu/bsut-schedule-api` |
| Excel worker | `hxjensu/bsut-schedule-excel-processor` |
| Инфраструктурные компоненты | `hxjensu/table-*` |

Теги приложений и компонентов неизменяемые: `sha-<Git commit>`. Первый успешный push в `main` соберёт и опубликует образы, но не запустит production deploy, пока `AUTO_DEPLOY=false`.

**Ротация Docker Hub token:** токен был вставлен в переписку и теперь считается раскрытым. Отзовите его в Docker Hub, выпустите новый с правами push только к нужным репозиториям и замените Environment Secret `DOCKERHUB_TOKEN` во всех четырёх GitHub-репозиториях. Значение токена не вставляйте в файлы, команды с аргументами или переписку. Если Docker CLI использовал этот токен локально, выполните `docker logout`, затем войдите с новым токеном через безопасный ввод.

SSH-доверие настраивается двумя независимыми ключами:

1. Runner GitHub Actions → сервер: `DEPLOY_SSH_PRIVATE_KEY` и независимо проверенный `DEPLOY_KNOWN_HOSTS`.
2. Сервер → GitHub: отдельный read-only deploy key для инфраструктурного репозитория, установленный пользователю деплоя.

Не отключайте `StrictHostKeyChecking` и не используйте один приватный ключ для обоих соединений. См. [инструкцию по deploy keys](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys).

## 4. Настроить сервер и устранить блокировку секретов

Следующие действия выполняет администратор Linux-сервера. Не отправляйте пароли и секреты в чат, GitHub Issues или логи CI. Основные команды установки Docker, создания `.env.local`, БД и MinIO описаны в [русском руководстве по развёртыванию](../deploy/DEPLOYMENT_RU.md) и [основном руководстве](../deploy/DEPLOYMENT_GUIDE.md).

### 4.1 Сначала резервные копии и проверка восстановления

До ротации секретов или обновления создайте резервные копии PostgreSQL и MinIO вне Docker volumes и вне каталога checkout. Проверьте восстановление в изолированной среде. Ключ шифрования резервных копий храните отдельно. Автоматический снимок PostgreSQL не включает MinIO и не заменяет проверку восстановления.

В предыдущем локальном аудите значения из конфигурации могли попасть в диагностический вывод. Считайте затронутые локальные учётные данные раскрытыми. Меняйте пароль/ключ и в сервисе, и во всех его клиентах согласованно: PostgreSQL, Redis, MinIO, подпись JWT/сессий и учётные записи администраторов. Выполняйте это в окне обслуживания после проверки резервных копий.

### 4.2 Перенести секреты в защищённые файлы

Текущие deploy-скрипты по умолчанию отказываются запускать production-деплой, пока не включены файловые секреты с root-owned каталогом. На сервере перейдите в новый инфраструктурный checkout и проверьте, что группа с GID `60000` свободна:

```bash
cd /srv/bsut_schedule_infrastructure
getent group 60000
```

Если команда вывела существующую группу — остановитесь. Не используйте её повторно: выберите свободный GID и согласованно измените константы в коде и Compose. Если вывода нет, продолжайте:

```bash
sudo groupadd --system --gid 60000 milk-secrets
sudo ./deploy/bin/check-private-config.py
```

Устраните ошибки прав доступа, не выводя содержимое файлов. Затем выполните однократную миграцию:

```bash
sudo ./deploy/bin/migrate-env-secrets.py
```

Скрипт создаёт закрытый каталог секретов и резервные root-only копии, удаляет перенесённые значения из приватных env-файлов и включает Compose overlay с file secrets. Сервисы он не перезапускает. Проверьте режим и модель Compose:

```bash
python3 ./deploy/bin/check-private-config.py --require-file-secrets
./deploy/bin/compose.sh --profile operations config --quiet
./deploy/bin/compose.sh --profile operations config --services
```

Не публикуйте вывод `docker inspect`, обычного `docker compose config`, `.env.local` или `compose.env`: он может раскрыть секреты. При ошибке строгой проверки остановите деплой и исправьте проблему по инструкции скрипта. `MILK_REQUIRE_FILE_SECRETS=0` допустим только для изолированной локальной разработки, никогда на сервере.

### 4.3 Один ручной запуск

Пока `AUTO_DEPLOY=false`, выполните один контролируемый деплой от выделенного пользователя:

```bash
cd /srv/bsut_schedule_infrastructure
./deploy/bin/check-private-config.py --require-file-secrets
./deploy/bin/compose.sh --profile operations config --quiet
./deploy/bin/deploy.sh
./deploy/bin/compose.sh ps
curl -fsS http://127.0.0.1/readyz
python3 deploy/bin/compose-security-summary.py --check-runtime
```

Проверьте вход в систему, API, загрузку и обработку Excel, загрузку/скачивание файлов MinIO и фоновые задачи. При сбое остановитесь и следуйте откату из руководства деплоя; не удаляйте named volumes. Оставьте root-only копии миграции до приёмки результата.

## 5. Проверить CI, затем включить автоматический деплой

Сначала отправьте изменения в защищённую `main`, оставив `AUTO_DEPLOY=false`. В GitHub Actions каждого проекта проверьте:

1. Workflow запустился для `main`, использует новый репозиторий и не содержит ссылок на старые личные ветки.
2. Сборка, тесты и линтеры завершились ожидаемо.
3. Brakeman/Bandit/Semgrep, аудит зависимостей, Gitleaks, Trivy, Docker Scout и настроенный Sonar показывают реальный результат, а не пропущенную проверку.
4. SARIF и артефакты просмотрены. Baseline может разрешать только прежние явно описанные находки; новые или повышенные Critical/High должны блокировать выпуск.
5. Docker Hub публикует образы с неизменяемым тегом `sha-<commit>` в выбранном namespace.
6. Ручной деплой из предыдущего раздела проверен, сервисы готовы, логи чисты от ошибок.

Только после успешной проверки поставьте `AUTO_DEPLOY=true` в тех репозиториях, которым разрешён деплой в production. Изменение одного сервиса запускает его workflow; парный релиз инфраструктуры, API и веба может требовать согласованного порядка выкладки.

Для branch protection сначала дождитесь успешного PR workflow в каждом репозитории. Затем в **Settings → Rules → Rulesets** выберите появившийся обязательный status check **Required checks**. Это агрегирующий job: он завершится успехом только после успешных тестов, SAST и image gates (Sonar считается необязательным, если он не настроен). Не выбирайте динамические matrix-job имена для Trivy.

## 6. Повседневная работа с новыми репозиториями

Изменяйте только нужный сервис в его отдельном клоне. Создайте ветку, отправьте её на GitHub, откройте pull request в `main`, дождитесь обязательных проверок и слияния:

```bash
cd "$HOME/bsut-schedule/frontend" # или api, excel_processor, infrastructure
git switch -c fix/short-description
# внесите и локально проверьте изменения
git add <нужные-файлы>
git diff --cached --check
git commit -m "Describe the change"
git push -u origin fix/short-description
```

Не используйте `git add -A` вслепую; перед commit проверяйте `git status` и `git diff --cached --name-only`. Не добавляйте `.env*`, секреты, базы, резервные копии, `node_modules`, `vendor/bundle`, файлы из `deploy/generated` или локальные отчёты с секретными значениями.

Обновляйте серверный checkout инфраструктуры отдельно:

```bash
cd /srv/bsut_schedule_infrastructure
git status --short --branch
git pull --ff-only origin main
```

Если деплой идёт через Actions, не запускайте параллельно второй ручной rollout. Сверьте commit SHA, образ и состояние сервиса в Actions и на сервере.

## 7. Если что-то не работает

- **Actions не запускается:** проверьте право организации запускать Actions, политику разрешённых actions, имя ветки и ограничения аккаунта.
- **Строгая проверка секретов не проходит:** выполните настройку группы и миграцию в разделе 4.2. Не выключайте проверку на production.
- **Docker Hub отвечает `denied`:** проверьте namespace, токен и права push на каждый image repository; GitHub username и Docker Hub username могут отличаться.
- **SSH деплой завершается ошибкой:** проверьте пользователя, порт, права ключа runner и независимо подтверждённый ключ сервера.
- **Trivy/Scout блокирует выпуск:** откройте отчёт для конкретного image digest. Исправьте находку или внесите узкое исключение с обоснованием, владельцем и сроком; не добавляйте общий ignore.
- **Падают тесты:** оставьте `AUTO_DEPLOY=false`, разберите отчёт и повторите проверки. Старые локальные результаты не заменяют проверку нового GitHub commit.
- **Изменения не попадают в новые проекты:** проверьте, что редактируете клоны под `$HOME/bsut-schedule`, а не прежние checkout с remote на старый аккаунт.

## Ссылки

- [Создание GitHub-репозитория](https://docs.github.com/en/repositories/creating-and-managing-repositories/creating-a-new-repository)
- [Секреты GitHub Actions](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)
- [Безопасное использование GitHub Actions](https://docs.github.com/en/actions/reference/security/secure-use)
- [GitHub deploy keys](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys)
- [Docker Hub access tokens](https://docs.docker.com/security/access-tokens/)
