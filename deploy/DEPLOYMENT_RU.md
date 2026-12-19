# Развёртывание BSUT Schedule

Обновлено 19 декабря 2026. Это гайд для четырёх GitHub-репозиториев `hxjensu` и Docker Hub namespace `hxjensu`. Перед каждым релизом сверяйте актуальные ветки и workflow, так как образы публикуются по SHA конкретного коммита.

## Текущее развёртывание

Сервер: `100.113.87.60`, пользователь Docker/SSH `bsutdeploy`, checkout infrastructure: `/home/bsutdeploy/bsut_schedule_infrastructure`. Не сохраняйте ключи или production secrets в Git.

Проверенные immutable image tags на сервере:

| Сервис | Tag |
| --- | --- |
| Rails frontend | `hxjensu/bsut-schedule-frontend:sha-c792905ba4047239e3429632a8d26aa5846f37d9` |
| API и workers | `hxjensu/bsut-schedule-api:sha-38e6a50d2f920d8bf820357c0c4ee14c67a3485f` |
| Excel processor | `hxjensu/bsut-schedule-excel-processor:sha-149d61ddb6d180f676d4a1932a14ebbe4ec91f9c` |
| Infrastructure services | `hxjensu/table-{scheduler,redis,postgres,clamav-signatures,minio-init,edge}:sha-76f809ab6a16e3ee6c621ba867f1b3f09020f714` |
| MinIO server | `xjensu/table-minio@sha256:a1a8bd4ac40ad7881a245bab97323e18f971e4d4cba2c2007ec1bedd21cbaba2` |

Проверка после релиза 19.12.2026: корневой HTTP endpoint — 200, API `/readyz` — `ready`, Rails `/readyz` — `ready` с `redis:true` и `api:true`, Excel `/health` — 200. Database migration version: `20261204130000_fix_excel_file_timestamp_defaults`. Rails, API, Excel, workers, scheduler, Nginx, PostgreSQL, Redis и MinIO имеют Docker status `healthy`. `clamav_signatures` может оставаться `starting`/`unhealthy`; владелец временно исключил virus scanning из эксплуатации. Infrastructure PR #21 слит в `main` (merge SHA `76f809ab6a16e3ee6c621ba867f1b3f09020f714`); Actions run `50526127060` завершился `success`, включая publish/deploy. Release runtime security summary прошёл с явным `--ignore-runtime-service clamav_signatures`; остальные configured и external runtime checks прошли.

На production сделан защищённый snapshot в `backups/automatic/server-20261219T182547Z` (PostgreSQL dump и globals, MinIO volume archive и нужные MinIO credentials). Все 5 SHA-256 совпали; PostgreSQL восстановлен в отдельную временную БД, проверено 73 таблицы, затем временная БД удалена. Production DB не перезаписывалась. MinIO архив проверен по checksum и составу, но полное восстановление MinIO в отдельном экземпляре пока не проводилось. Единственная копия backup находится на том же сервере — до копирования в отдельное зашифрованное хранилище она не защищает от потери диска/сервера. См. [подробный backup/restore guide](../docs/POSTGRES_MINIO_BACKUP_RESTORE_GUIDE_RU.md).

На сервере 3.3 ГБ свободно из 14 ГБ. Не запускайте `docker system prune -a`, `docker volume prune`, `compose down -v` и не удаляйте именованные volumes: контейнеры и образы не являются резервными копиями данных.

## Как работает CI/CD

1. Разработка и review идут в PR четырёх отдельных репозиториев: frontend (`bsut_schedule_frontend`), API (`bsut_schedule_api`), Excel (`bsut_schedule_excel_processor`) и infrastructure (`bsut_schedule_infrastructure`).
2. Обязательный GitHub check — `Required checks`. До merge дождитесь завершения всех Required checks и image/dependency/configuration gates. Успешный PR CI ещё не означает публикацию образа.
3. После merge в `main` release workflow собирает соответствующие образы, проверяет Trivy baseline и установленные release gates, затем публикует immutable tag `sha-<commit>` в Docker Hub.
4. Автодеплой выполняется только если repository environment `production` имеет variable `AUTO_DEPLOY=true` и есть доступные production secrets. Для Docker Hub нужны `DOCKERHUB_USERNAME` и `DOCKERHUB_TOKEN`; для сервера workflow использует `DEPLOY_SSH_PRIVATE_KEY` и Tailscale secrets, перечисленные в соответствующем workflow. Значение секретов не выводить в logs.
5. Infrastructure repo содержит Compose, `deploy/bin/deploy.sh`, `deploy/bin/deploy-image.sh` и `persist-release-images.py`. При успешном выпуске скрипт обновляет на сервере `.env.local` проверенными image tags, поэтому ручной restart не откатывает приложение на старые defaults.
6. Не включайте `AUTO_DEPLOY=true`, пока GitHub protection, production environment secrets, Tailscale/SSH и backup plan не проверены. Не допускайте production secrets в PR-код.

## Обновление уже работающего сервера

Перед релизом проверьте PR, исходный SHA, успешные проверки и наличие immutable image tag. Для изменений API, которые требуют миграции/затрагивают production data, создайте backup по инструкции выше и убедитесь, что есть restore plan. Не запускайте миграцию до доступности нужного API image и backup.

### Автоматически через GitHub Actions

- Слейте прошедший review PR в `main` только после проверки Required checks и image gates.
- Дождитесь main release workflow, включая publish и deploy jobs. `skipped` означает, что соответствующий этап не выполнялся; не считайте его успешной публикацией или деплоем.
- Проверьте в run: SHA, опубликованные tags/digests, job status, Tailscale/SSH deploy и runtime verification. Если deploy упал, не повторяйте `compose up` вслепую и не откатывайте `.env.local` к старым тегам.

### Вручную с сервера

Выполнять только для уже опубликованного проверенного immutable tag из checkout infrastructure:

```bash
cd /home/bsutdeploy/bsut_schedule_infrastructure
git status --short
git pull --ff-only origin main
python3 deploy/bin/check-private-config.py --require-file-secrets
./deploy/bin/compose.sh config --quiet
```

Для обновления одного прикладного образа используйте его точный Docker Hub tag из release run:

```bash
API_IMAGE=hxjensu/bsut-schedule-api:sha-<проверенный-sha> ./deploy/bin/deploy-image.sh api
WEB_IMAGE=hxjensu/bsut-schedule-frontend:sha-<проверенный-sha> ./deploy/bin/deploy-image.sh web
EXCEL_IMAGE=hxjensu/bsut-schedule-excel-processor:sha-<проверенный-sha> ./deploy/bin/deploy-image.sh excel
```

Для согласованного обновления всего стека используйте только reviewed infrastructure revision и проверенные `.env.local` image overrides:

```bash
./deploy/bin/deploy.sh
```

Скрипт проверяет private config, применяет migration, обновляет Compose services, проверяет API/Rails readiness и Nginx configuration, затем сохраняет выбранные release tags. Полный rollout может вызвать короткую недоступность. Не запускайте несколько deploy одновременно.

## Проверка после релиза

```bash
./deploy/bin/compose.sh ps
./deploy/bin/compose.sh exec -T nginx nginx -t
./deploy/bin/compose.sh exec -T api_geteway curl -fsS http://127.0.0.1:2300/readyz
./deploy/bin/compose.sh exec -T --index 1 schedule_web curl -fsS http://127.0.0.1:3000/readyz
./deploy/bin/compose.sh exec -T excel_processor python -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:5000/health", timeout=5).status)'
curl -fsS -o /dev/null -w 'HTTP %{http_code}\n' http://127.0.0.1/
python3 deploy/bin/compose-security-summary.py --check-runtime --ignore-runtime-service clamav_signatures
df -h /
```

ClamAV service может оставаться `unhealthy` пока virus scanning выключен; не отключайте runtime проверки других сервисов. Если пользователи снова начнут передавать файлы, отдельно решите вопрос с антивирусной проверкой и обновлением signatures. Не вводите широкие исключения в image vulnerability baseline.

## Новый сервер

Для чистого развёртывания сначала скопируйте проверенную конфигурацию без секретов, создайте отдельного Docker deployment user, настройте SSH/Tailscale и GitHub `production` environment, затем выполните `deploy/bin/init-env.py`, заполните `.env.local` и file secrets, проверьте `deploy/bin/check-private-config.py --require-file-secrets` и Compose config. Первый запуск `deploy/bin/deploy.sh` требует доступных image tags, PostgreSQL/MinIO storage и проверки сетевых адресов. Полные шаги настройки сервера описаны в [server auto-deploy guide](../docs/SERVER_AUTO_DEPLOY_SETUP_RU.md).

Для production не копируйте локальные базы или случайные файлы проекта. Не загружайте credentials, secrets, backup archives или отчёты в GitHub/Docker Hub. Отчёты о работах остаются локальными и не коммитятся.
