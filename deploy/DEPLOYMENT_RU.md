# Развёртывание BSUT Schedule и настройка сервера

Обновлено 18 декабря 2026. Это руководство относится к новым репозиториям `hxjensu`; frontend — Rails-приложение.

**Состояние выпуска на 18 декабря:** четыре PR с изменениями CI остаются открыты и не включены в `main`. Последние `Required checks` прошли для PR heads, перечисленных ниже. В PR jobs Docker Scout намеренно отложен, так как такие jobs не получают production secrets; PR scan использует Trivy и остальные проверки. В release jobs добавлена явная передача `DOCKERHUB_USERNAME` и `DOCKERHUB_TOKEN` Scout после защищённого Docker Hub login. Release job ещё не запускался с новым токеном, поэтому успешная авторизация Scout и наличие опубликованных образов не подтверждены. Перед слиянием проверьте `AUTO_DEPLOY=true` и backup/restore; при готовности только тестировать CI временно отключите автодеплой. См. [отчёт](../docs/security/CI_CD_SECURITY_REPORT_2026-12-17_RU.md).

## Компоненты и образы

| Сервис | Репозиторий Docker Hub |
| --- | --- |
| Rails frontend | `hxjensu/bsut-schedule-frontend` |
| API и фоновые обработчики API | `hxjensu/bsut-schedule-api` |
| Обработчик Excel | `hxjensu/bsut-schedule-excel-processor` |
| Планировщик | `hxjensu/table-scheduler` |
| Redis | `hxjensu/table-redis` |
| PostgreSQL | `hxjensu/table-postgres` |
| Обновление сигнатур ClamAV | `hxjensu/table-clamav-signatures` |
| Инициализация хранилища | `hxjensu/table-minio-init` |
| Nginx / edge | `hxjensu/table-edge` |

Все девять Docker Hub репозиториев существуют; шесть инфраструктурных созданы 17 декабря. Это не подтверждает наличие образов. Приложения собираются из четырёх независимых GitHub-репозиториев, поэтому их SHA различаются. Infrastructure workflow использует `sha-<SHA infrastructure commit>` для своих шести образов; остальные workflow используют SHA своего репозитория. Запишите registry digest каждого проверенного образа.

Последние проверенные PR heads: infrastructure `a220fd1bd1cf94ff67ac722703fa63932c9c0d1b`, API `d3ebdec10a72fb2404b7a4a0cc69eb4123af67c9`, frontend `71aae27aa17f3a5462608ebf9d07570e1427d27f`, Excel `cdacafdae2e81beca31144fc19fb9e855e53e165`. Их PR Required checks завершились успешно. Это SHA исходного кода PR, а не опубликованные release tags. Перед выпуском повторно проверьте актуальный head SHA, проверки, принятые риски и образы в registry.

## GitHub и Docker Scout

Владелец установил `AUTO_DEPLOY=true` в `production` API и frontend. При следующем успешном выпуске из `main` это может запустить SSH deploy; готовность сервера и восстановление backup не подтверждены. До проверки этих условий безопаснее использовать `false`; изменение значения остаётся за владельцем. `DOCKERHUB_USERNAME` и новый `DOCKERHUB_TOKEN` хранятся в Environment secrets. Владелец сообщил, что раскрывшийся токен отозван и заменён в четырёх репозиториях; работоспособность новых secrets пока не подтверждена запуском. Не передавайте secrets в PR workflow, который выполняет непроверенный код.

Scout требует Docker Hub login: [документация Scout Action](https://github.com/docker/scout-action#authentication). Ранее PR jobs запускали Scout без credentials и завершались ошибкой `githubactions not entitled`; это не подтверждало анализ. Текущие PR jobs больше не запускают Scout, а явно сообщают, что он отложен до доверенного release job. В release job на `main` настроены Docker login и прямые `dockerhub-user`/`dockerhub-password` inputs из production secrets. Так как этот job ещё не запускался после изменения, проверьте фактическое наличие Scout inventory и отсутствие ошибки auth после безопасной подготовки релиза. Не передавайте production credentials PR job.

Используйте Docker Hub PAT с необходимыми правами, храня его только в защищённом GitHub Environment `production`. Владелец сообщил, что ранее раскрытый токен отозван и новый сохранён в четырёх production Environments; его реальную работоспособность release run ещё не подтвердил. [Docker о токенах и правах](https://docs.docker.com/security/access-tokens/).

Проверьте ruleset `main` каждого репозитория и обязательный `Required checks`. PR CI success сейчас подтверждает проверки PR, но не успешный Scout release job. **Слияние в `main` запускает публикацию при успешных checks; для API и Frontend при `AUTO_DEPLOY=true` выпуск также может выполнить SSH deploy.** Сначала проверьте workflow, backups, SSH и готовность сервера. После release run запишите registry digests.

## Новый сервер

Потребуются Linux, Docker Engine с Compose plugin, Git, Python 3, iproute2 и iptables. Подготовьте DNS, адрес сайта, TLS на внешнем прокси при необходимости, сеть и свободный порт 80. Создайте отдельную учётную запись деплоя; Docker-доступ практически равносилен root. Настройте отдельные SSH-ключи для сервера и GitHub, проверив host key независимым способом.

После утверждения релиза клонируйте infrastructure `main` и проверьте коммит:

```bash
git clone --branch main git@github.com:hxjensu/bsut_schedule_infrastructure.git /srv/bsut_schedule_infrastructure
cd /srv/bsut_schedule_infrastructure
git rev-parse HEAD
python3 deploy/bin/init-env.py
python3 deploy/bin/check-private-config.py
```

Инициализатор создаёт приватные настройки. Отредактируйте `.env.local` локально: укажите уникальное имя Compose-проекта, адрес сайта, сеть, администратора и проверенные образы. Не публикуйте содержимое `.env.local`, `deploy/generated/compose.env` или вывод полной Compose-конфигурации. Проверьте выбранные образы без вывода секретов:

```bash
python3 deploy/bin/prepare-discovery.py
./deploy/bin/compose.sh config --quiet
./deploy/bin/compose.sh config --images
```

Настройте файловые секреты и права по [руководству миграции и секретов](../docs/NEW_GITHUB_PROJECT_AND_SECRET_MIGRATION_GUIDE.md), сверяя его с выбранной ревизией. `deploy/bin/deploy.sh` по умолчанию требует файловые секреты; не отключайте проверку на production. Укажите проверенные образы для `API_IMAGE`, `WEB_IMAGE`, `EXCEL_IMAGE`, `SCHEDULER_IMAGE`, `REDIS_IMAGE`, `POSTGRES_IMAGE`, `CLAMAV_IMAGE`, `MINIO_INIT_IMAGE`, `EDGE_IMAGE` и остальных компонентов Compose. Старые опубликованные образы `xjensu/*` автоматически не содержат новые исправления.

## Обновление существующего сервера

Создайте согласованные резервные копии PostgreSQL и MinIO за пределами томов Docker и проверьте восстановление обеих копий в отдельной среде. Зафиксируйте текущие версии, конфигурацию, пути bind mounts и порядок отката миграций. Локальная репетиция восстановления не подтверждает восстановимость другого сервера. Не удаляйте volumes и не копируйте локальные credentials на production.

Утвердите SHA и registry digest каждого образа, проверьте скачивание и совместимость миграций. Проверьте сохранение секретов, данных, сетей и локальных Compose overrides; `.excel-upload.compose.yml`, если существует, может переопределять образы. После этого в окне обслуживания запускайте утверждённый `deploy/bin/deploy.sh` по инструкции выбранной ревизии. Скрипт выполняет pull, поднимает зависимости, запускает миграции и пересоздаёт сервисы. Обратная миграция может потребовать восстановления backup.

## Проверка после ручного развёртывания

```bash
./deploy/bin/compose.sh ps
./deploy/bin/compose.sh exec -T nginx nginx -t
./deploy/bin/compose.sh exec -T api_geteway curl -fsS http://127.0.0.1:2300/readyz
./deploy/bin/compose.sh exec -T schedule_web curl -fsS http://127.0.0.1:3000/readyz
curl -fsS -o /dev/null -w 'HTTP %{http_code}\n' http://127.0.0.1/
python3 deploy/bin/compose-security-summary.py --check-runtime
```

Проверьте вход администратора, данные, загрузку Excel, фоновые задачи, MinIO и свежесть сигнатур ClamAV. Изучите логи без публикации секретов. При ошибке остановите rollout и действуйте по подготовленному плану отката. Автодеплой включайте отдельно после успешной репетиции, настройки `production` и проверки SSH.
