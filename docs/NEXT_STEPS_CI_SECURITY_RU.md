# Что делать дальше: GitHub, проверка образов и первый выпуск

Инструкция обновлена 18 декабря 2026 года. Она описывает переход от открытых CI PR к публикации Docker images и, отдельно, к развёртыванию на сервере. Сначала проверьте текущее состояние PR и Actions: ссылки, SHA и статусы ниже относятся к последней проверке и могут измениться.

## Текущее состояние

- В четырёх репозиториях открыты PR с CI/security изменениями: [Infrastructure #11](https://github.com/hxjensu/bsut_schedule_infrastructure/pull/11), [API #12](https://github.com/hxjensu/bsut_schedule_api/pull/12), [Frontend #19](https://github.com/hxjensu/bsut_schedule_frontend/pull/19) и [Excel processor #9](https://github.com/hxjensu/bsut_schedule_excel_processor/pull/9).
- Последние проверенные PR SHA: Infrastructure `3ec75014605cdaee1a25486bb61d2a025aa3dc3b`, API `ee7094da7d69a0a8c5db6169d81735582bee760e`, Frontend `7ab721bc562a3f8254696e9d10b6fee12aa6ff48`, Excel `bb7504b11bdb52f7421f87d631fde496eb626e2f`. Сверьте их с актуальными `head` PR перед любым решением.
- Все четыре последних `Required checks` были зелёными, но это не означало, что все сканеры успешно завершились: Docker Scout сообщил об ошибке авторизации, а его шаг был настроен так, что ошибка не проваливала job. Образы из этих PR не были опубликованы.
- Владелец сообщил, что старый раскрытый Docker Hub PAT отозван и заменён. В GitHub production Environments API и Frontend выставлен `AUTO_DEPLOY=true`. Значения username/token здесь не записываются; сам факт наличия secrets не подтверждает, что они действуют.
- Шесть недостающих инфраструктурных Docker Hub repositories созданы. Наличие repositories не означает, что в них уже загружены нужные release images. Подробности сканирования и найденных рисков приведены в [отчёте безопасности](security/CI_CD_SECURITY_REPORT_2026-12-17_RU.md).

18 декабря в существующие PR отправлено уточнение Docker Scout workflow и документация. Текущие heads: Infrastructure `a220fd1bd1cf94ff67ac722703fa63932c9c0d1b`, API `d3ebdec10a72fb2404b7a4a0cc69eb4123af67c9`, Frontend `71aae27aa17f3a5462608ebf9d07570e1427d27f`, Excel `cdacafdae2e81beca31144fc19fb9e855e53e165`. Actions runs Infrastructure `50182641658`, API `50181295476`, Frontend `50181295963`, Excel `50181299940` для этих heads завершились успешно. В PR jobs прошли Trivy gates и defer-шаг, поясняющий, что Scout выполняется в защищённом release job. Сам release job в PR запуске пропущен: новых образов и проверки Scout с production credentials пока нет.

## 1. До слияния PR решите, должен ли сейчас запускаться production deploy

`AUTO_DEPLOY=true` в production Environment API и Frontend означает, что соответствующий workflow может выполнить серверный deploy после события, которое удовлетворяет его условиям (обычно успешный выпуск из `main`). Простое изменение переменной само по себе workflow не запускает, но слияние PR в `main` может запустить pipeline. Публикация образов и SSH deploy — разные этапы: при отключённом автодеплое образы всё ещё могут быть собраны и опубликованы.

Если вы пока только проверяете CI и не готовы менять production:

1. В API и Frontend откройте **Settings → Environments → production → Environment variables**.
2. Временно задайте `AUTO_DEPLOY=false` в обоих репозиториях. Это изменение настройки окружения, не кода; запишите прежнее значение, чтобы включить обратно после ручной репетиции.
3. Проверьте, что инфраструктурный workflow и deploy credentials настроены ожидаемым образом. Не считайте `AUTO_DEPLOY` единственной защитой: важны условия job, ветка, environment protection и доступность SSH secrets.
4. Не сливайте PR, пока не прочитали фактические workflow в PR diff и не поняли, какие jobs срабатывают на `push` в `main`.

Если вы готовы к production rollout, оставляйте `true` только после резервного копирования PostgreSQL и MinIO, успешной проверки восстановления в отдельной среде, проверки совместимости миграций, SSH-доступа и плана отката. Для этих условий в истории пока нет подтверждения. Если бэкапов ещё нет, не сливайте PR, полагаясь на локальные данные как на production backup.

## 2. Проверьте GitHub Environments и Docker Hub secrets

В каждом из четырёх репозиториев откройте **Settings → Environments → production** и убедитесь, что Environment называется именно `production`. В **Environment secrets** должны быть:

- `DOCKERHUB_USERNAME` — Docker Hub ID пользователя `hxjensu`;
- `DOCKERHUB_TOKEN` — новый действующий Docker Hub access token с правом публикации нужных repositories.

Не вставляйте token в файл, issue, PR, чат, командную строку или вывод Actions. Не публикуйте скриншот страницы secrets. Для проверки не нужно раскрывать значение: достаточно подтвердить имя secret, его наличие и дату последней замены. Старый токен должен оставаться отозванным.

Доступность secret зависит от того, запускается ли job с `environment: production` и имеет ли право попасть в это Environment. PR workflow обычно не получает production secrets автоматически. Это намеренная граница безопасности: не открывайте write-token для произвольного кода из PR, поскольку изменённый workflow или Dockerfile может попытаться его украсть.

## 3. Проверьте Docker Scout authentication

Docker Scout должен аутентифицироваться именно как Docker Hub account, для которого доступна функция Scout. Согласно [инструкции Scout Action](https://github.com/docker/scout-action#authentication), поддерживается вход через `docker/login-action` или входные параметры `dockerhub-user` и `dockerhub-password`; password может быть PAT. Обычная возможность `docker push` не доказывает автоматически, что Scout entitlement доступен этому аккаунту.

В ранее проверенных PR run Scout действительно завершался ошибкой `user githubactions not entitled to use Docker Scout` (в MinIO initializer — HTTP 403), потому что PR job запускался без Docker Hub secrets. 18 декабря PR-проверки изменены: Scout в image validation job теперь явно откладывается до защищённого release job; Trivy и остальные PR проверки продолжают выполняться. Новые Actions runs прошли, а defer-шаг успешен. Это убирает ошибочный Scout запуск без credentials, но Scout в PR не сканирует образ.

В release jobs для `main` Docker Hub login выполняется через `docker/login-action`. Дополнительно Scout теперь получает `dockerhub-user` и `dockerhub-password` из тех же production secrets. Это ограничивает секреты доверенным выпускным job, а не PR коду. Фактический запуск release job с новыми credentials пока не выполнен: release jobs были пропущены на PR событии. Не сливайте PR только ради теста credentials: при `AUTO_DEPLOY=true` на API и Frontend тот же успешный выпуск может дойти до SSH deploy.

После безопасной подготовки production и слияния нужного PR проверьте один доверенный release run по шагам:

1. Убедитесь, что release job имеет `environment: production`, а `DOCKERHUB_USERNAME` и новый `DOCKERHUB_TOKEN` заданы именно в этом Environment.
2. Убедитесь, что `docker/login-action` и Scout выполняются в том же job/runner. Workflow передаёт Scout credentials явно через `dockerhub-user` и `dockerhub-password`; секреты не выводятся в лог.
3. Убедитесь, что Scout завершил inventory по конкретному локальному образу с текущим SHA, создал отчёт и не завершился ошибкой авторизации. Успех PR run, где Scout пропущен, этот пункт не закрывает.
4. Если при успешном registry login Scout по-прежнему сообщает, что пользователь `hxjensu` не имеет entitlement, проверьте доступность Docker Scout для аккаунта/организации и разрешения PAT; при необходимости обратитесь в Docker support. Не возвращайте `continue-on-error: true` для ошибки Scout.

Для CI рекомендуются PAT только с необходимыми правами и отдельный токен автоматизации. Docker описывает PAT в [документации access tokens](https://docs.docker.com/security/access-tokens/). Никогда не используйте токен, отправленный ранее в переписке.

Пока обновлённые PR checks не завершились, не считайте их результат известным. При успешном PR Required checks они подтверждают Trivy и остальные проверки, но не Scout. Scout подтверждается только доверенным release запуском после production login. В release job ошибка Scout не должна игнорироваться.

## 4. Проверьте остальные CI результаты и правила ветки

Для каждого PR откройте вкладки **Files changed** и **Checks**. Убедитесь, что PR содержит ожидаемый workflow, последний commit проверен, а не только более старый SHA. Проверьте результаты сборки, тестов, линтеров, Brakeman/API security checks, dependency audit, Semgrep и Trivy. Docker Scout в PR теперь обозначен как отложенный до release job, а не как выполненный PR scan. Sonar может быть пропущен, если SonarQube не настроен; это должно быть явно показано, а не выдано за успешный скан.

Trivy baseline сравнивает находки с принятым security baseline, поэтому зелёный gate говорит об отсутствии новых блокирующих находок по его правилам, но не о нулевых CVE. Известные High/Critical и принятые исключения остаются перечисленными в отчёте. Проверьте владельца исключения, риск, доказательство применимости, срок пересмотра и отсутствие широких подавлений.

В каждом репозитории откройте **Settings → Rules → Rulesets → правило для `main`**. Добавьте точное имя обязательной проверки `Required checks`, если она уже запускалась для этой ветки. Также проверьте запрет прямой записи, требования к PR и правила для Environment. Не сливайте PR только на основании зелёного общего индикатора, пока известные ошибки сканеров объясняются `continue-on-error`.

## 5. После безопасного слияния подтвердите публикацию образов

Репозитории Docker Hub:

| Компонент | Docker Hub image |
| --- | --- |
| Frontend | `hxjensu/bsut-schedule-frontend` |
| API и API workers | `hxjensu/bsut-schedule-api` |
| Excel processor | `hxjensu/bsut-schedule-excel-processor` |
| Infrastructure | `hxjensu/table-scheduler`, `hxjensu/table-redis`, `hxjensu/table-postgres`, `hxjensu/table-clamav-signatures`, `hxjensu/table-minio-init`, `hxjensu/table-edge` |

Для каждого успешного run проверьте: SHA исходника; названия image и tag; прохождение scan gates; завершение push без пропуска; опубликованный digest; соответствие Docker Hub. Workflow обычно маркирует образы тегом `sha-<полный SHA коммита соответствующего репозитория>`. У четырёх репозиториев разные SHA. Не копируйте один тег на все компоненты и не считайте созданный пустой Docker Hub repository опубликованным образом.

Запишите таблицу выпуска: компонент, исходный SHA, image tag, digest, дата и ссылка на Actions run. На сервере используйте проверенные tags/digests из этой таблицы, а не плавающий `latest` и не старые исторические `xjensu/*` images. В Compose конфигурации проверьте, что все сервисы ссылаются на актуальные `hxjensu/*` repositories.

## 6. Подготовьте сервер до включения автодеплоя

Для существующего сервера до обновления нужны копии PostgreSQL и MinIO, хранящиеся вне Docker volumes, и успешная проба восстановления обеих копий в отдельном окружении. Подготовьте проверяемые процедуры backup/restore, место хранения, retention, права доступа и журнал последней успешной проверки. Локальная копия или сам факт выполнения backup-команды не доказывают возможность восстановления production.

Дополнительно проверьте:

1. инфраструктурный commit и Compose-файлы, совпадение имен image и их digest;
2. `.env.local`, `deploy/generated/compose.env` и файловые secrets существуют на сервере, имеют нужные права и не находятся в Git;
3. SSH credentials в production Environment относятся к нужному серверу, ключ host key проверен независимым способом, deploy account имеет минимальные права;
4. сервер доступен, свободного места достаточно, volumes сохранены, порт и DNS указывают на нужную машину;
5. порядок миграций совместим с текущей версией приложения, а план отката учитывает, что часть миграций необратима без восстановления backup.

Имена и точные команды сверяйте с [русским руководством развёртывания](../deploy/DEPLOYMENT_RU.md) и [руководством переноса GitHub/secrets](NEW_GITHUB_PROJECT_AND_SECRET_MIGRATION_GUIDE.md). Не копируйте значения secrets в отчёт и не добавляйте production configuration в репозиторий.

## 7. Сначала ручной rollout, затем автоматический

Безопасная последовательность для первого выпуска:

1. Оставьте `AUTO_DEPLOY=false` в API и Frontend до окончания ручной проверки сервера.
2. После успешных CI и публикации соберите таблицу image tags/digests и сохраните ссылки на run.
3. Сделайте backup PostgreSQL и MinIO и подтвердите восстановление в отдельном окружении.
4. На сервере зафиксируйте текущие image tags, Compose revision, конфигурацию и время начала обслуживания.
5. Выполните контролируемый deploy по `deploy/DEPLOYMENT_RU.md`; не удаляйте volumes.
6. Проверьте `compose ps`, readiness API и Rails, nginx config, главную страницу, авторизацию, администратора, загрузку Excel, worker, Redis, PostgreSQL и MinIO. Изучите логи на ошибки и убедитесь, что health checks стабильны после перезапуска.
7. Если обнаружена ошибка, остановите rollout и действуйте по плану отката. Восстановление backup может понадобиться, если миграция изменила схему или данные.
8. Только после успешной ручной репетиции включите `AUTO_DEPLOY=true` в тех двух production Environments, где автоматический rollout действительно нужен. Затем выполните контролируемое изменение на `main` и проследите за deploy job до post-deploy health checks.

Если `AUTO_DEPLOY=true` уже включён, первым делом проверьте workflow triggers и запланированные слияния. Не запускайте вручную публикацию/деплой, пока не ясно, какой commit и какие образы будут применены. Не удаляйте Docker volumes и не используйте `docker compose down -v` при обновлении.

## 8. Что считать завершением

Выпуск можно считать подтверждённым, когда для каждого приложения и инфраструктурного image есть успешная сборка и security scan, опубликованный digest и совпадающий образ в Docker Hub; CI не скрывает ошибки сканеров; сервер развёрнут на согласованных digest; API и frontend готовы; вход, Excel pipeline, фоновые сервисы и хранилище проверены; а журналы и Actions run не содержат ошибок. Сохраните commit SHA, digests, ссылки на CI/deploy run и результаты smoke checks в отчёте.

Нулевая выдача сканера не доказывает отсутствие уязвимостей. Подробный перечень предыдущих результатов, исправлений и оставшихся CVE: [отчёт безопасности](security/CI_CD_SECURITY_REPORT_2026-12-17_RU.md) и [контрольное сканирование](security/CI_SECURITY_CONTROL_SCAN_2026-12-16.md).
