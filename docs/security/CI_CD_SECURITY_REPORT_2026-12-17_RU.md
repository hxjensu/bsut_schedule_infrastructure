# Отчёт о CI/CD и безопасности — 17 декабря 2026

Документ фиксирует просмотренные результаты PR и действия по исправлению. Он дополняет [предыдущий отчёт](CI_SECURITY_CONTROL_SCAN_2026-12-16.md). Проверка проведена по указанным SHA и журналам GitHub Actions; актуальное состояние PR следует перепроверять перед слиянием.

## Проверенные запуски

| Компонент | Проверенный SHA | GitHub Actions | Результат Required checks |
| --- | --- | --- | --- |
| Infrastructure | `3ec75014605cdaee1a25486bb61d2a025aa3dc3b` | [запуск](https://github.com/hxjensu/bsut_schedule_infrastructure/actions/runs/49927327749) | success |
| API | `ee7094da7d69a0a8c5db6169d81735582bee760e` | [запуск](https://github.com/hxjensu/bsut_schedule_api/actions/runs/49927337725) | success |
| Rails frontend | `7ab721bc562a3f8254696e9d10b6fee12aa6ff48` | [запуск](https://github.com/hxjensu/bsut_schedule_frontend/actions/runs/49927344802) | success |
| Excel processor | `bb7504b11bdb52f7421f87d631fde496eb626e2f` | [запуск](https://github.com/hxjensu/bsut_schedule_excel_processor/actions/runs/49927352864) | success |

В просмотренных jobs прошли Trivy image gates, инфраструктурные SAST и проверка конфигураций; тесты и статические проверки приложений также завершились успешно. API job `API specs` прошёл; переданный разработчиком локальный результат — 375 примеров, 0 ошибок и 1 pending. Отдельно сообщалось, что локальные actionlint и Gitleaks прошли; их журналы для этих итоговых SHA в этом просмотре повторно не проверены. Sonar job пропущен.

### Важное уточнение по Docker Scout

Зелёный статус job не означает успешное сканирование Docker Scout. В логах API, frontend, Excel и пяти из шести инфраструктурных image jobs Scout сообщает `could not authenticate: user githubactions not entitled to use Docker Scout`. Для MinIO initializer Scout вернул HTTP 403. Шаги помечены `continue-on-error`, поэтому GitHub показывает success у итогового job. Scout-результат для этих PR не подтверждён; наличие корректных Scout SARIF-отчётов не подтверждено. Trivy gate работает независимо и не обнаружил новых или повышенных относительно baseline находок.

## Исправления и оставшиеся риски

| Находка / проблема | Изменение | Состояние и ограничения |
| --- | --- | --- |
| `CVE-2026-150246` в `login.defs` и `passwd` | В образы scheduler и PostgreSQL добавлено обновление пакетов Debian. | Локальный контроль предыдущего агента сообщает, что Trivy больше не находил эту CVE в проверенных образах. Повторный GitHub gate прошёл относительно baseline. |
| Go CVE `CVE-2026-97044`, `97047`, `97048`, `97049`, `97053` | Go binary для edge, PostgreSQL/gosu и MinIO client пересобираются с Go 1.27.5; `golang.org/x/net` обновлён. | Предыдущий локальный контроль сообщает об отсутствии этих CVE в соответствующих образах после пересборки. |
| `CVE-2026-119586`, `libsqlite3-0` | Для отдельных образов добавлены записи в baseline с ограниченным сроком и оценкой пути эксплуатации. | Пакет остаётся в образах; исключение не является исправлением. Перепроверить Debian advisory и задокументированные предположения; при доступном исправлении пересобрать и удалить запись. |
| `CVE-2026-151153`, `CVE-2026-151767`, ImageMagick API | В `policy.xml` добавлен запрет модулей FITS и MVG и проверка правила при сборке; находки отражены в baseline. | Это ограничение поверхности атаки, а не обновление уязвимого пакета. Проверить фактическое исполнение policy и поддерживаемые форматы загрузок; следить за исправлением Debian. |
| `CVE-2026-137717`, Kerberos | Добавлены отдельные записи для затронутых пакетов с риском и сроком пересмотра. | Передано, что `krb5kdc` отсутствует в локальных образах, а сценарий относится к KDC. Уязвимые пакеты остаются; проверить предположение для каждого итогового образа и сверить с [Debian Security Tracker](https://security-tracker.debian.org/tracker/CVE-2026-137717). |

На GitHub Trivy сообщил следующие количества **известных High/Critical package findings**, разрешённых baseline: API 160, frontend 56, Excel 49, scheduler 49, PostgreSQL 101, ClamAV 63, MinIO initializer 49; Redis и edge — по 0. Это число записей сканера, не обязательно число уникальных CVE. Успешный gate означает отсутствие новых или повышенных находок относительно заданной baseline, а не отсутствие уязвимостей. Даты пересмотра и истечения проверять в самих файлах каждой baseline; при изменении доступности KDC, SQLite CLI или используемых форматов загрузки оценку пересмотреть сразу.

## CI, конфигурация и защита секретов

- Для API CI подготовлены изолированные тестовые настройки и закреплённый digest образа pgRouting/PostGIS. Сообщалось, что это устранило несовместимость библиотек PostgreSQL после установки pgRouting; job подготовки тестовой БД и API specs в итоговом GitHub запуске прошли.
- Исправлена проверка `AUTO_DEPLOY`: в infrastructure условие перенесено на шаг внутри job с `environment: production`, где доступна переменная окружения GitHub. Значение по умолчанию для контролируемого выпуска — `false`.
- Для Trivy JSON после сравнения с baseline и перед загрузкой удаляется `Metadata.ImageConfig`, содержащий историю и переменные образа. Локальная проверка 11 копий отчётов Gitleaks 8.30.1 после удаления ImageConfig не нашла совпадений; это не доказывает отсутствие секретов в других полях и артефактах, в частности Scout SARIF или build records.
- `CODE_SCANNING_ENABLED` для API и frontend ранее был проверен как repository variable; Sonar не настроен и пропускается. Доступность SARIF в GitHub Code Scanning следует подтвердить отдельно.
- Docker Hub PAT, ранее отправленный в переписку, должен быть отозван, а GitHub Environment secrets заменены. Отзыв и корректность значений secrets не подтверждены этим просмотром. Старые локальные тестовые credentials присутствовали в опубликованной Git-истории; если они использовались где-либо ещё, владельцу нужно их заменить.
- Сообщение о push через SSH указывает на исправление выбора GitHub identity; это не Git merge conflict. Конфликт слияния кода в просмотренных материалах не подтверждён.

## Как устроены выпуск и деплой

1. PR запускает тесты, SAST, конфигурационные проверки и сборку/Trivy gate. Агрегатор `Required checks` объединяет обязательные результаты. Scout в текущих PR jobs носит необязательный характер из-за `continue-on-error`.
2. После слияния в `main` workflow может собрать и опубликовать образы с тегом `sha-<SHA коммита>` в Docker Hub после успешных проверок. SHA инфраструктуры, API, frontend и Excel различаются. **Слияние может запустить публикацию даже при `AUTO_DEPLOY=false`**; заранее проверьте права и имена Docker Hub репозиториев. По текущим PR запускам publication jobs были skipped, поэтому факт публикации не доказан.
3. Server deploy дополнительно управляется `AUTO_DEPLOY`. Оставьте `false`, пока сервер, secrets, SSH host key, план отката, PostgreSQL и MinIO backup/restore не проверены. Для включённого деплоя workflow использует environment `production` и SSH; проверяйте настройки непосредственно перед включением.
4. Для production сначала сделайте PostgreSQL и MinIO backup и восстановите их в отдельной среде. Проверьте совместимость миграций, выбранные image digests и порядок обновления, затем выполните контролируемый ручной rollout по действующему руководству. После smoke checks и проверки отката можно отдельно настраивать автоматическое развёртывание.

## Дальнейшие действия

1. Устранить причину авторизации Docker Scout и обеспечить наблюдаемую проверку результата. Не передавать production secrets в PR из недоверенного кода. Зафиксировать успешные результаты Scout по итоговому SHA и digest каждого образа.
2. Убедиться, что раскрытый Docker Hub token отозван; заменить токен в GitHub secrets и безопасном локальном credential store. Проверить наличие необходимых `hxjensu` image repositories и права публикации.
3. В каждом ruleset для `main` добавить `Required checks`, проверить источник и статус последнего PR-коммита. Обратить внимание, что текущий success не включает успешный Scout; исправить это перед тем, как считать Scout обязательной проверкой.
4. Перепроверить актуальные head SHA и оставшиеся baseline с владельцами и датами пересмотра. После устранения перечисленных блокеров и ревью пользователь может слить PR; следить за запуском публикации на `main`.
5. Проверить наличие образов в Docker Hub и записать registry digests. Не использовать локальные digests как подтверждение публикации. Проверить восстановление production backups, настроить сервер и выполнить ручной запуск, затем отдельно решать вопрос `AUTO_DEPLOY=true`.

Эта проверка не сливала PR, не публиковала образы, не изменяла сервер и не включала автодеплой. Нулевая выдача сканера не доказывает отсутствие уязвимостей.

## Docker Hub и локальный Scout — дополнительная проверка

17 декабря через Docker Hub созданы публичные репозитории `hxjensu/table-scheduler`, `hxjensu/table-redis`, `hxjensu/table-postgres`, `hxjensu/table-clamav-signatures`, `hxjensu/table-minio-init`, `hxjensu/table-edge`. Вместе с ранее существовавшими тремя репозиториями приложений это покрывает девять имён в [руководстве развёртывания](../../deploy/DEPLOYMENT_RU.md). Наличие репозитория не подтверждает публикацию образа.

Локальный `docker scout cves local://bsut-ci-review-redis:fix --only-severity critical,high --exit-code` завершился с кодом 0: 0 Critical/High для локального образа с digest, начинающимся на `1c12123c676d`. Это проверка одного ранее собранного локального образа, не подтверждение итогового SHA GitHub или образа в registry. CI использовал другой runner без Docker Hub login. [Документация Scout Action](https://github.com/docker/scout-action#authentication) требует авторизации Docker Hub. Для безопасного исправления нужно проверить отзыв раскрытого токена, настроить доверенный job и проверить его фактический запуск; предоставление токена непроверенному PR-коду недопустимо. Результат Scout в GitHub остаётся неподтверждённым.

Повторная проверка рабочего файла `docs/NEW_GITHUB_PROJECT_AND_SECRET_MIGRATION_GUIDE.md` не обнаружила строку, соответствующую шаблону Docker PAT. Это не доказывает отзыв токена, отсутствие других секретов или очистку Git-истории. Публикация релиза и изменения production в рамках этого этапа не выполнялись.

Владелец сообщил, что раскрывшийся токен отозван и `DOCKERHUB_TOKEN` заменён в четырёх `production` Environment. Значение и работоспособность заменённых secrets независимо не проверялись. До получения успешного доверенного CI запуска Scout ошибка авторизации остаётся открытой.

### Изменение AUTO_DEPLOY владельцем

Владелец сообщил, что включил `AUTO_DEPLOY=true` в API и frontend. Это значение подтверждено в GitHub `production` Environment обоих репозиториев. В просмотренных таблицах Environment secrets присутствовали только `DOCKERHUB_USERNAME` и `DOCKERHUB_TOKEN`; наличие SSH secrets на других уровнях и доступность сервера не проверены. Изменение переменной само по себе не запускает workflow. После будущего push/merge в `main` успешный выпускной job может попытаться выполнить deploy; отсутствие или неверность SSH secrets вызовет ошибку, а корректные credentials могут привести к изменению сервера. Проверить backup/restore, migration и совместимость версий до такого события.

В PR job Scout нет Environment `production`, поэтому созданные там secrets этому job не доступны. В job публикации на `main` `docker/login-action` уже использует `DOCKERHUB_USERNAME` и `DOCKERHUB_TOKEN` до Scout. Реальный выпускной запуск с новыми credentials ещё не проверен; использовать production secrets для выполнения непроверенного PR-кода нельзя.

## Дополнение от 18 декабря 2026 года: уточнение Scout workflow

### Причина ошибки в PR

Повторно проверены PR Actions run `49927327749` (Infrastructure), `49927337725` (API), `49927344802` (Frontend) и `49927352864` (Excel). В логах image validation jobs ошибка Scout `could not authenticate: user githubactions not entitled to use Docker Scout` воспроизводилась, потому что PR job анализировал локальный image без Docker Hub login. Это ожидаемое ограничение доверия: production credentials не предоставляются PR-коду. Для MinIO initializer в предыдущем run также наблюдался ответ 403. Общий `Required checks` оставался зелёным из-за `continue-on-error`; это не являлось подтверждением результата Scout.

### Изменения, отправленные в PR

В четыре существующие PR-ветки отправлены изменения без force push:

| Репозиторий | Новый PR head | Commit |
| --- | --- | --- |
| [Infrastructure #11](https://github.com/hxjensu/bsut_schedule_infrastructure/pull/11) | `841fd596a73bcb785356125548b21e8edf8629b9` | `841fd596a73bcb785356125548b21e8edf8629b9` |
| [API #12](https://github.com/hxjensu/bsut_schedule_api/pull/12) | `d3ebdec10a72fb2404b7a4a0cc69eb4123af67c9` | `d3ebdec10a72fb2404b7a4a0cc69eb4123af67c9` |
| [Frontend #19](https://github.com/hxjensu/bsut_schedule_frontend/pull/19) | `71aae27aa17f3a5462608ebf9d07570e1427d27f` | `71aae27aa17f3a5462608ebf9d07570e1427d27f` |
| [Excel #9](https://github.com/hxjensu/bsut_schedule_excel_processor/pull/9) | `cdacafdae2e81beca31144fc19fb9e855e53e165` | `cdacafdae2e81beca31144fc19fb9e855e53e165` |

Из PR image validation jobs убран вызов Docker Scout, которому не выдаются registry credentials. Добавлено явное сообщение: PR image gate выполняет Trivy, а Scout запускается в protected release job. В release job для `main` Scout получает `dockerhub-user` и `dockerhub-password` из secrets `DOCKERHUB_USERNAME` и `DOCKERHUB_TOKEN`; предварительный `docker/login-action` сохранён. Ошибка Scout в release job не помечена `continue-on-error` и должна прервать публикацию до `docker push`.

YAML для всех четырёх workflow разобран PyYAML, `git diff --check` прошёл в каждой рабочей копии. Локальный `actionlint` не установлен, поэтому эту локальную проверку не заявляем. После push запущены новые PR workflow: Infrastructure run `50181297938`, API `50181295476`, Frontend `50181295963`, Excel `50181299940`. Все четыре завершились с `success`. В каждой PR image job шаг defer завершился успешно; release/publish/deploy jobs пропущены в соответствии с PR event. Это подтверждает pipeline на PR heads, но не Scout authentication на release job.

Эти PR изменения не публикуют images и не выполняют production deploy. PR остаются открытыми. Проверка доверенного release job с новыми credentials ещё не произведена. Если Scout и Docker Hub credentials отработают на `main`, release может перейти к публикации, а при `AUTO_DEPLOY=true` — к SSH deploy; владелец сообщил, что эта переменная включена для API и Frontend. Перед слиянием проверьте backup/restore PostgreSQL и MinIO, deploy SSH settings и актуальные workflow. Отзыв старого PAT и замену нового владелец подтвердил; значение и работоспособность секрета здесь не раскрывались и самостоятельно не проверялись.

### Итог обновления PR и документации

Все четыре PR остались открыты. Актуальные головы и последние проверенные Required checks:

| Репозиторий / PR | Текущий head SHA | Actions run | Required checks |
| --- | --- | --- | --- |
| Infrastructure #11 | `a220fd1bd1cf94ff67ac722703fa63932c9c0d1b` | [50182641658](https://github.com/hxjensu/bsut_schedule_infrastructure/actions/runs/50182641658) | success |
| API #12 | `d3ebdec10a72fb2404b7a4a0cc69eb4123af67c9` | [50181295476](https://github.com/hxjensu/bsut_schedule_api/actions/runs/50181295476) | success |
| Frontend #19 | `71aae27aa17f3a5462608ebf9d07570e1427d27f` | [50181295963](https://github.com/hxjensu/bsut_schedule_frontend/actions/runs/50181295963) | success |
| Excel #9 | `cdacafdae2e81beca31144fc19fb9e855e53e165` | [50181299940](https://github.com/hxjensu/bsut_schedule_excel_processor/actions/runs/50181299940) | success |

В Infrastructure `Required checks` также прошли все шесть image jobs, container configuration и Python static analysis; Sonar был skipped. Во всех PR Scout defer step прошёл, а publish/deploy jobs были skipped по типу события `pull_request`. Поэтому GitHub подтвердил PR CI и Trivy gates, но не Scout scan release image, Docker Hub push, новую авторизацию PAT или работу SSH deploy.

Отдельный Infrastructure commit `a220fd1bd1cf94ff67ac722703fa63932c9c0d1b` добавил русский deployment guide, пошаговый гайд дальнейших действий, этот отчёт, контрольный отчёт и руководство переноса secrets в PR #11. Локально YAML проверен PyYAML, изменённые workflows прошли `git diff --check`, Markdown-ссылки в перенесённых документах проверены. `actionlint` локально отсутствует; его успешный запуск для текущих SHA не заявляется. В GitHub Actions проверка Gitleaks по добавленным документам прошла как часть Infrastructure run.

Слияние не выполнялось; Docker Hub images не опубликованы; production не развёрнут. Поскольку владелец сообщил `AUTO_DEPLOY=true` для API и Frontend, слияние соответствующих PR после успешных release checks может привести к деплою. До такого слияния остаются обязательными безопасная проверка backups и их восстановления, SSH deploy settings, compatibility миграций и плана отката.
