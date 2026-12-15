# Итоговый отчёт безопасности и CI/CD — 2026-12-15

## Итог

В четырёх репозиториях сделаны source/config hardening изменения и добавлены CI/CD workflows. Локальные синтаксические проверки и workflow lint пройдены. Scout дал чистый High/Critical результат для PostgreSQL и Redis. MinIO initializer после перехода с Bookworm на Trixie всё ещё имеет один High CVE без исправленной версии в базе Scout. API candidate scan не завершился за 120 секунд; его статус остаётся неизвестным. GitHub Actions и SonarQube ещё не запускались для текущих изменений.

## Уязвимости и исправления

| Компонент | Сигнал/уязвимая поверхность | Изменение | Статус |
| --- | --- | --- | --- |
| Scheduler | Callback URL принимал URL конфигурации и мог передавать progress token через redirect/proxy | Проверка URL; custom no-redirect, no-proxy opener | Исходник изменён, CI scan ждёт push |
| Excel processor | Динамическая сборка SQL идентификаторов; Bandit B608 signal | Dialect-safe quoting, indexed placeholders для параметров | Защита добавлена; исходный сигнал не был доказанным exploit |
| Service discovery | ACL token использовался в HTTP service discovery запросах; redirect/proxy и скрытые сбои ухудшали защиту/доступность | Валидатор endpoint, no redirect/proxy, требование token, безопасные rate-limited ошибки | Исходник изменён, CI scan ждёт push |
| Nginx | Child location `add_header` мог отменить наследование security headers на unavailable/rate-limited страницах | Явные заголовки в error/limit locations | Конфиг изменён, нужен Actions/container config scan |
| API background/workers | Exception messages и сырые payload могли попадать в логи/сохранённые состояния | Сообщения и payload удалены в затронутых путях; логируются безопасные метаданные | Исходники изменены; нужны CI и runtime review |
| API worker containers | Избыточная привилегия и лишние raw secret variables | Non-root UID, read-only filesystem, bounded tmpfs, drop capabilities, blanked unrelated secrets | Compose изменён; необходим свежий Trivy/runtime check |
| Database migration | Миграция могла начать изменение без локальной проверенной копии БД | Private PostgreSQL dump + `pg_restore --list` preflight, backup retention 7 | В скрипте; серверный backup и restore ещё не проверены |
| Rails dependency | Предыдущий отчёт нашёл high `protocol-rack` advisory | Lockfile обновлялся до 0.23.1, Brakeman/Dependency audit включены в CI | Историческая remediation; текущий Bundler audit ждёт Actions |
| API OOXML upload | Предыдущий отчёт подтвердил UTF-16 DTD/entity обход и UTF-16 macro marker обход | Encoding-aware reject/sanitize implementation | Исходник изменён ранее; текущий regression/security CI ждёт Actions |

### Актуальные локальные результаты image/config scans

- Пересобранные PostgreSQL и Redis: **0 High/Critical findings** в Docker Scout на 15 декабря 2026 года.
- MinIO initializer на прежнем Bookworm runtime: 19 High matches. После замены runtime на закреплённый Python 3.11 slim Trixie и пересборки остался **CVE-2026-148636 (High, Debian Perl package; Scout не указывает fixed version)**. Этот остаток не скрыт и блокирует публикацию по текущему Docker Scout gate.
- API candidate `milk-local/table-api:security-20261215`: Docker Scout index не завершился за 120 секунд, SARIF отсутствует. API CVE status **unknown**; GitHub scan должен подтвердить или дать воспроизводимую ошибку.
- Trivy Dockerfile scan обнаружил семь High DS-0002 предупреждений об отсутствии явного non-root `USER`: `apps/frontend/Dockerfile`, `apps/schedule_web/Dockerfile.api-upload-runtime`, `deploy/antivirus/Dockerfile`, `deploy/api/ExcelScan.Dockerfile`, `deploy/edge/Dockerfile`, `deploy/ruby/JsonCompat.Dockerfile`, `deploy/web/ExcelUpload.Dockerfile`. Для каждого нужно проверить, используется ли Dockerfile в активном выпуске и можно ли сменить runtime UID без нарушения entrypoint/network capabilities. До разрешения этих предупреждений они остаются misconfiguration findings.

Предыдущие исследования сохранены в [аудите доступа](access-control-review-2026-12-04.md) и [source audit от 13 декабря](source-audit-2026-12-13.md). Данные предыдущих image scans не считаются текущей проверкой.

## Дополнительная проверка контейнеров (15 декабря)

Последующий Docker Scout/Trivy проход показал, что API candidate всё ещё содержит 58 уникальных High/Critical CVE (150 CVE-package записей; active image — 60 уникальных CVE). API сборка остаётся заблокированной до разбора и устранения findings. Кандидаты Excel, scheduler и ClamAV оставляют CVE-2026-148636; повторный Docker Scout скан refreshed web не завершился из-за ошибки скачивания Java DB. PostgreSQL, Redis, MinIO и edge candidate scan не сообщил High/Critical findings. Полный разбор и evidence находятся в [аудите контейнеров](CONTAINER_SECURITY_AUDIT_2026-12-15.md).

Проверка runtime дополнительно обнаружила, что уже запущенные API/Rails/Nginx контейнеры работают с UID 0 и writable root filesystem, хотя актуальный Compose уже содержит non-root/read-only ограничения для ряда этих сервисов. Изменения применятся только при управляемом пересоздании; текущие контейнеры не трогались. Portainer 2.45.4 имеет 13 уникальных CVE и Docker socket RW; candidate 2.45.5 оставляет 9 уникальных CVE. Порты Portainer опубликованы на всех интерфейсах. Эти риски требуют отдельного защищённого rollout и ограничения доступа.

Добавлен явный `user: 10001:10001` для scheduler, соответствующий UID в его image. `deploy/bin/compose.sh config --quiet` прошёл. Это не очищает текущие запущенные контейнеры и не снимает release block.

## Состав pipeline

- **Rails:** Brakeman, importmap audit, RuboCop, Rails tests, Semgrep, Gitleaks, optional SonarQube, Docker Scout.
- **API:** Ruby syntax, bundler-audit, RSpec, Semgrep, Gitleaks, optional SonarQube, Docker Scout.
- **Excel:** compileall, Bandit, pip-audit, pytest, Semgrep, Gitleaks, optional SonarQube, Docker Scout.
- **Infrastructure:** Python compile, Bandit, Semgrep, Gitleaks, Trivy config/secret misconfiguration scan, shell syntax, optional SonarQube, Docker Scout для image matrix.

Docker Scout gate останавливает публикацию и deployment при Critical/High findings. Deploy возможен только на разрешённых ветках при repository variable `AUTO_DEPLOY=true`; PR не получает production deploy secrets. GitHub deployment настроен только после добавления владельцем secrets, Environment и server account. Sonar job пропускается, если `SONAR_HOST_URL` не задан.

## Проверки и ограничения

- Пройдены локальные синтаксические/configuration checks, перечисленные в [журнале аудита](SECURITY_AUDIT_ACTIONS_2026-12-15.md); root Trivy scan вернул семь High findings.
- Commits pushed: infrastructure `0d3ac51` (`codex/react-admin-redesign`), API `2547951` (`codex/day-planner-20261103`), Excel `59d7a23` (`codex/simple-deployment-2026-10-17`), Rails `b644753` (`codex/admin-react-redesign-v2-2026-12-02`). GitHub Actions run status could not be retrieved: all four unauthenticated GitHub API repository endpoints returned HTTP 404, and `gh` CLI/authentication is unavailable in this environment. Check the Actions tabs linked from the [CI/CD handoff](CI_CD_AND_UNIVERSITY_HANDOFF_2026-12-15.md) before relying on CI results.
- Production сервер не проверялся и не изменялся; активные контейнеры не перезапускались.
- Docker socket access у deploy user эквивалентен root. Текущий план требует отдельной учётной записи, GitHub production environment и защищённой ветки; это не sandbox от злонамеренного workflow.
- Backup script охватывает PostgreSQL до API migrations, но не выполняет MinIO backup или restore rehearsal.
- Состояние ClamAV CDN/signatures остаётся отдельно от CI и не может считаться исправленным.

## Рекомендация на текущем этапе

Не включайте `AUTO_DEPLOY` и не считайте production безопасно обновлённым, пока актуальные images не прошли обязательные scan gates, Actions не завершились, а PostgreSQL и MinIO restore rehearsal не проверены. Подробный порядок создания Actions, университетских репозиториев и серверной учётной записи описан в [руководстве CI/CD handoff](CI_CD_AND_UNIVERSITY_HANDOFF_2026-12-15.md).


## Дополнение: проверка остальных микросервисов — 15 декабря 2026

Этот проход выполнен после предыдущих сканов и **заменяет их результаты для пересобранных ниже образов**. Восемь образов из текущих Dockerfile/build contexts собраны локально с `--pull --no-cache`; затем Trivy 0.69.0 проверил уязвимости с локальной базой от 14 декабря UTC (обновление базы пропущено, чтобы результаты были воспроизводимыми). Запущенные сервисы не пересоздавались. Все package/CVE записи и версии пакетов сохранены в [полном сжатом JSON evidence](evidence/2026-12-15-microservice-audit/trivy-microservice-findings.json.gz).

| Сервис / образ | Trivy: записи Critical/High | Решение и состояние |
| --- | ---: | --- |
| API, новая сборка после исправления | 150: 2 Critical, 148 High | Обновлён ClamAV CLI до 1.4.7; удалены pip и setuptools из PDF virtualenv. Trivy всё ещё показывает четыре ClamAV CVE, хотя upstream указывает 1.4.7 как исправленную версию. Не добавлял исключение; результат должен быть подтверждён Docker Scout и CI. Остались Critical CVE-2026-6653 в libxml2 и другие системные уязвимости. |
| Rails web | 50 High, 0 Critical | Свежий lockfile использует исправленный `protocol-rack 0.23.1`; Ruby/Node dependency findings в этом образе не обнаружены. Остаются Debian package findings. |
| Excel processor, scheduler, MinIO initializer | Каждый: 47 High, 0 Critical | Все записи — системные пакеты; текущая база не указала fixed version. В их сборках уже выполняется обновление доступных пакетов. |
| ClamAV signatures/updater | 56: 1 Critical, 55 High | Образ использует ClamAV 1.5.5. Остаётся Critical libxml2 CVE-2026-6653 и другие системные записи. |
| PostgreSQL/pgRouting | 274: 23 Critical, 251 High | Текущий образ основан на Debian 11. Trivy помечает эту систему как неподдерживаемую; этот образ не готов к публикации. |
| PostgreSQL Bookworm prototype | 169: 5 Critical, 164 High | Не опубликован и не подключён к базе. Сохраняет PostgreSQL 15 и позволяет создать PostGIS 3.7.0 и pgRouting 4.0.3, но меняет PostGIS/pgRouting и glibc. Полный dump/restore и проверка восстановления обязательны до его выбора. |
| Redis, MinIO/Silo, новый Nginx edge | 0 High/Critical | Локальная пересборка edge подтянула Nginx 1.28.3-r12; старый локальный edge image имел 99 записей, включая 8 Critical. Кандидат edge не применялся к запущенному контейнеру. |
| Portainer 2.45.4 / кандидат 2.45.5 | 11 / 7 High, 0 Critical | Активный контейнер не изменялся. Оба образа имеют уязвимости; активный Portainer имеет RW Docker socket и порты управления на всех интерфейсах. Ограничить доступ по VPN/firewall и отдельно спланировать обновление. |

Счётчик Trivy отражает package/CVE записи и не равен числу уникальных уязвимостей: один CVE может повторяться для нескольких пакетов. Полный список содержит идентификатор, severity, установленную и исправленную версии, если Trivy её знает. Trivy также продолжил отмечать ClamAV 1.4.7; [официальная заметка ClamAV](https://blog.clamav.net/2026/11/clamav-155-147-security-patch-release.html) указывает, что CVE-2026-76411, CVE-2026-76415, CVE-2026-76416 и CVE-2026-76516 исправлены в 1.4.7. До CI/Docker Scout подтверждения эти строки остаются видимыми в отчёте.

PostgreSQL migration **не применялась**: [официальная документация PostGIS image](https://hub.docker.com/r/postgis/postgis/) предупреждает о несовместимости collation/indexes при смене базовой ОС/glibc и рекомендует `pg_dump`/`pg_restore`. Кандидат прошёл только начальную проверку создания расширений, не проверку восстановления данных. Debian tracker помечает [CVE-2026-6653 в Trixie libxml2](https://security-tracker.debian.org/tracker/CVE-2026-6653) как не исправленный пакетом stable на момент проверки.

### Gitleaks и secrets

Gitleaks по истории Git обнаружил 12 `generic-api-key` совпадений; проверки показали ссылки на release image metadata, ревизии исходников и тестовый публичный prekey, а не credential-shaped values. Чистый checkout root repo давал шесть совпадений в строках release image metadata. Для этих конкретных строк добавлены line-specific записи в `.gitleaksignore`, а workflow теперь запускает сканирование из `/repo` с относительным путём `.`. Повторное сканирование tracked snapshot прошло без совпадений. В локальном полном worktree совпадения также касались игнорируемых env/backup/SBOM файлов; проверенные env-файлы имеют режим `0600`, backup-каталоги `0700`; секретные значения не выводились.

**Release status:** публикация и автоматический deploy не считаются разрешёнными этим локальным прогоном. Текущие Trivy результаты содержат Critical/High findings, а для PostgreSQL не пройден dump/restore rehearsal. Состояние GitHub Actions добавляется после push.

## Follow-up: Docker Scout, runtime settings and secret handling — 2026-12-15

Docker Scout CLI `v1.30.0` scanned local image references with the `critical,high` filter. The results below apply to those local image digests only; they are not scans of Docker Hub releases.

| Local image | Docker Scout High/Critical | Notes |
| --- | ---: | --- |
| Redis candidate `milk-security-audit-redis:remediated` | 0 | Scout policy fails its default non-root check; active Redis PID 1 (`redis-server`) also runs UID 0. |
| Edge candidate `milk-security-audit-edge:remediated-v6` | 0 | Scout policy fails its default non-root check; active Nginx master process runs UID 0 (workers run UID 100). |
| Silo/MinIO candidate `milk-security-audit-silo:ws-1.5.0-security-20261207` | 0 | Scout reported no High/Critical packages. |
| PostgreSQL local image `milk-security-audit-postgres:gosu-flat-dockerfile` | 0 | Digest `f7b97029cba8…`. This is not either Trivy candidate: current-source digest `75272d4abe33…` or Bookworm prototype digest `f30135628376…`. No same-digest Scout result exists for those Trivy images, so this zero cannot clear them. |
| ClamAV signatures `milk-security-audit-clamav:debian13-20261207` | 3 | `CVE-2026-84243` and `CVE-2026-136270` affect glibc; Scout lists `2.41-12+deb13u6` as fixed, while this image has `2.41-12+deb13u5`. `CVE-2026-148636` affects Perl and has no fixed version in Scout's advisory. |
| API `milk-local/table-api:no-venv-tools-audit-20261215` | no result | Digest `63dc98b363dd…`; Scout could not stage the 1.06 GB image in the available temporary filesystem. Trivy's 150-record API result is for a separate candidate (`milk-security-audit/table-api:clamav-1.4.7-setuptools-removed`, digest `8091ea582da8…`). There is no same-digest Scout cross-check. |

Scout's experimental default policy evaluation for Redis and edge failed 3 of 7 policies: default root user, copyleft license packages, and missing SPDX supply-chain attestation. The license and attestation results are compliance/supply-chain checks, not CVEs. CVE policies passed for these two images. The root-user policy agrees with runtime process inspection.

Raw Scout SARIF and policy outputs, with exact local image IDs, are stored in [the Docker Scout evidence directory](evidence/2026-12-15-docker-scout/README.md).

The local Trivy config scan found seven High `DS-0002` Dockerfile findings: `apps/frontend/Dockerfile`, `apps/schedule_web/Dockerfile.api-upload-runtime`, `deploy/antivirus/Dockerfile`, `deploy/api/ExcelScan.Dockerfile`, `deploy/edge/Dockerfile`, `deploy/ruby/JsonCompat.Dockerfile`, and `deploy/web/ExcelUpload.Dockerfile`. These need explicit per-image runtime review; do not silence the rule without proving the final image and entrypoint run as non-root. The frontend checkout has unrelated uncommitted changes and was not modified.

The new sanitized inspector, `deploy/bin/compose-security-summary.py`, reports only image/user/hardening metadata, port mappings, sensitive environment key names, and selected runtime identity fields. Its output was checked against ten high-entropy values in private environment files; none appeared in the output. It also exposed that the active stack has not been recreated from the hardened Compose configuration: API, Redis, Rails and Nginx active containers have empty/default `Config.User`, writable root filesystems, and no capability drops or `no-new-privileges` settings. The active API and Redis processes and Nginx master were confirmed running with UID 0. The Compose source contains stricter settings, but they are not in effect until a controlled recreation.

### Secret exposure and required rotation

The private configuration check passed: active environment files are ignored by Git, untracked, mode `0600`, and under non-group/world-writable directories. However, Compose currently injects several credentials as environment variables, which Docker administrators can retrieve from container metadata. During this audit, a full resolved Compose configuration was accidentally printed into the session output. No values were copied into Git or the report; treat the affected local credentials as disclosed and rotate them in a controlled maintenance window. The stack is active, so credentials were **not** changed in the file alone and no services were restarted; that would create mismatched database/storage credentials and could cause an outage.

The detailed scope, rotation sequence, current trust boundary, and file-based secret migration requirements are in [the secret storage and rotation runbook](SECRET_STORAGE_AND_ROTATION_2026-12-15.md). Active service recreation, credential rotation, image publication, and production deployment remain outstanding.

## Повторный аудит остальных микросервисов — 15 декабря 2026

Этот локальный follow-up относится к текущему checkout после предыдущих отчётов. Trivy 0.69.0 `config` просканировал репозиторий с severity HIGH/CRITICAL: остался один HIGH `DS-0002` — отсутствует явный `USER` в `apps/frontend/Dockerfile`. Он принадлежит отдельному checkout с незакоммиченными пользовательскими изменениями и не редактировался. Из предыдущих семи `DS-0002` четыре неиспользуемых Dockerfile удалены, а явный non-root user добавлен в ClamAV и edge Dockerfile. Это конфигурационный сигнал, не подтверждение уязвимости приложения.

Semgrep `p/security-audit` успешно проверил `apps/` и `deploy/`: 17 предупреждений, ноль parser errors. Все совпадения относятся к `deploy/edge/nginx.conf`: 14 header-redefinition, 2 dynamic-proxy-host и 1 missing-internal. При ручном triage заголовки повторно заданы в error locations; upstream-переменные получают фиксированные service names, не пользовательские значения. Для отмеченного `/ops/` proxy internal-only handler неприменим: это пользовательский маршрут, ограниченный LAN policy. Подтверждённых эксплуатируемых уязвимостей в этих совпадениях не найдено; предупреждения сохранены для ручного review и не подавлялись в Semgrep.

Локальный Docker Scout scan для API candidate `local://milk-security-audit-api:trixie-weasyprint-ooxml-sanitizer-20261207` не выдал SARIF/результат в заданное время. Статус CVE для этого image digest **неизвестен**; считать его чистым нельзя. Ранее измеренные CVE для других локальных image digests не переносятся на этот кандидат. Смотрите журнал проверок для результатов по остальным сервисам и ограничений сканирования.

Пройдены Compose config parse, Python AST syntax parse для мигратора/проверяющих скриптов, shell syntax, Ruby syntax API helper/ops console и `git diff --check`. Rails syntax этим проходом не проверялась: ожидаемый локальный Ruby 3.4.7 отсутствует. Tests и builds не запускались. File-secrets overlay и migration tool добавлены, но **не применены**; живые env-файлы и сервисы не менялись. Эти source changes требуют отдельной проверки совместимости и Actions CI перед production rollout.

Последующие исходники и отчёты закоммичены локально в двух репозиториях: infrastructure `codex/react-admin-redesign` и API `codex/day-planner-20261103`. Они не запушены. Infrastructure workflow на этой ветке может публиковать образы и автоматически задеплоить их при `AUTO_DEPLOY=true`; текущее значение недоступно для проверки. С учётом незавершённой PostgreSQL/MinIO restore rehearsal push и возможный production rollout отложены. GitHub Actions для этих локальных commits не запускались.

## Дополнительная проверка активного локального stack и CVE — 15 декабря 2026

Фактический Compose/runtime summary подтвердил, что API/workers, Rails, Nginx, Redis, PostgreSQL и Scheduler уже работают с непривилегированными UID и read-only rootfs. Остались два локальных отличия: Excel worker работает non-root, но его rootfs пока writable; Silo/MinIO работает как UID 0, с writable rootfs, без `cap_drop` и `no-new-privileges`. В Compose добавлены read-only rootfs, ограниченные tmpfs и drop всех capabilities для Excel и Silo. UID Silo не менял: активный образ объявляет `/data` root-owned persistent volume, и менять владельца существующих объектных данных без миграции нельзя. Живые контейнеры не пересоздавались, поэтому эти изменения ещё не действуют в runtime.

Docker Scout 1.30.0 проверил точные текущие локальные image references по High/Critical. Пересобранные Scheduler и ClamAV кандидаты уменьшили glibc findings после получения `libc6/libc-bin 2.41-12+deb13u6`, но оставили по одному High `CVE-2026-148636` в Debian Perl (`perl`/`perl-base`, `5.40.1-6+deb13u1`); fixed version не сообщается. Это пока blocker для строгого CVE gate. Старые активные Excel, Rails web, Scheduler и ClamAV images каждый показывали `CVE-2026-136270`, `CVE-2026-148636`, `CVE-2026-84243`; PostgreSQL, Redis и Silo scans дали 0 High/Critical. Активный Portainer 2.45.4 показал 14 SARIF entries / 13 уникальных High CVE; он смонтировал Docker socket RW и публикует порты 8000/9443 на всех интерфейсах. Portainer не входит в управляемый Compose stack и не менялся.

Попытка пересобрать Excel выявила ещё один supply-chain risk: apt update в Docker build получил недоступность Debian mirrors, но прежний Dockerfile продолжил сборку на старых локальных индексах. Добавил удаление старых APT lists, `APT::Update::Error-Mode=any`, retries и HTTPS для Debian mirrors во все соответствующие application/runtime Dockerfiles. Повторная локальная сборка Scheduler и Excel сейчас завершается ошибкой обновления зеркала, а не создаёт образ на stale package index; Docker builder не имеет исходящего доступа к Debian mirrors даже с `--network=host`. Это безопасный отказ, но пересборка и повторный Scout scan всех affected images ждут рабочей сети в CI или Docker builder. Excel candidate, собранный до fail-closed правки, имеет 12 High/Critical CVE; он stale и не должен публиковаться.

После атомарного staging/rename секрет-мигратор удаляет временный staging-каталог при любой ошибке. File-secret миграция всё ещё не запускалась: действующие контейнеры получают чувствительные значения из environment. Локальный Docker Scout API scan завершился timeout после 180 секунд; API CVE status остаётся unknown. Trivy config оставил один High `DS-0002` в отдельном `apps/frontend/Dockerfile`, который не менялся из-за незакоммиченных пользовательских изменений; Semgrep оставил 17 Nginx warnings после ручного triage, без подтверждённого exploit.

## Дополнительный source SAST проход по микросервисам — 15 декабря 2026

Проверены API, Rails web, Excel processor и scheduler. Brakeman 8.0.6 для Rails 8.1.4.1 выполнил проверки безопасности на 62 контроллерах и 103 шаблонах: **0 предупреждений**.

Semgrep 1.188.0 (`p/security-audit` и `p/owasp-top-ten`, 392 правила) проверил 1 767 отслеживаемых Git файлов. Первый проход дал 87 совпадений, включая 45 изменяемых ссылок `uses:` на GitHub Actions. После triage/remediation текущий проход показывает 39 совпадений. Три YAML-файла Semgrep не смог разобрать (`config/locales/ru.yml`, `config/locales/teacher.ru.yml`, `config/database.yaml`); 13 файлов исключены правилами ignore и 4 файла больше 1 MB были пропущены. Поэтому Semgrep report не считается полным для этих файлов.

### Подтверждённые меры

- Все найденные изменяемые GitHub Actions в workflow API, Excel, Rails и инфраструктуры закреплены полными SHA commit; версионные теги оставлены только как комментарии. SHA сверены с upstream Git refs. YAML-парсер Ruby принял все четыре workflow. Это предотвращает незаметное перемещение tag refs, но не гарантирует безопасность исходного action-кода.
- OOXML sanitizer API переведён на `defusedxml.ElementTree` с запретом DTD, entities и external references; `defusedxml==0.7.1` закреплён в runtime Python venv образа. Это убирает повторный разбор недоверенного XML стандартным парсером.
- Excel processor больше не собирает SQL для максимального primary key как строку с динамическими идентификаторами. Запрос переведён на SQLAlchemy Core expression по отражённой модели; имена таблицы/колонки не конкатенируются в SQL.

### Остаток Semgrep после remediation и ручного triage

39 совпадений не равны 39 уязвимостям:

- 28 `avoid-redirect`: контроллеры Rails перенаправляют на внутренние named route helpers; пользовательский URL/host для `redirect_to` не передаётся. Brakeman также не нашёл open redirect. Совпадения классифицированы как false positive.
- 8 `dependabot-missing-cooldown`: задержка автоматических обновлений — рекомендация по управлению зависимостями, не подтверждённая уязвимость.
- 1 `app-run-param-config`: Excel Flask worker слушает `0.0.0.0` внутри контейнера, чтобы его могли вызывать сервисы Compose. Внешняя публикация порта этим кодом не задаётся; ограничение доступа зависит от Docker network и host publishing.
- 1 `missing-user`: API runtime Dockerfile завершается директивой `USER 65532:65532`; это false positive Semgrep.
- 1 `tainted-sql-string`: API использует `Sequel.lit` с константным SQL-шаблоном и bind placeholder `?::jsonb`; значение сериализованного ID передаётся отдельным параметром. Конкатенации пользовательского SQL нет; ручной разбор не подтвердил injection.

Trivy и Docker Scout image/runtime выводы остаются независимыми и перечислены выше: source SAST не устраняет CVE системных пакетов, не применяет Compose-hardening к работающим контейнерам и не заменяет backup/restore rehearsal. Контейнеры не пересоздавались. API image с новой Python-зависимостью не собирался, поэтому включение `defusedxml` в final image требует подтверждения следующей CI-сборкой; запуск GitHub Actions здесь проверить не удалось.

## 2026-12-15 — текущий Docker Scout и runtime follow-up

Новый Docker Scout `quickview` проверил активный локальный Portainer и локальный 2.45.5 candidate. Для активного `portainer/portainer-ce:2.45.4` (image ID `18616fff2998…`) Scout сообщает 0 Critical и 14 High записей / 13 уникальных CVE; 10 High package findings помечены исправляемыми. Для 2.45.5 candidate (`5511b5ce4f5d…`) результат — 0 Critical, 10 High записей / 9 уникальных CVE, 6 помечены исправляемыми. Candidate убирает четыре unique High CVE, но остаётся уязвимым, запускается root и не проходит default outdated-base policy. Он не развернут. SARIF находится в [Docker Scout evidence](evidence/2026-12-15-docker-scout/README.md).

Фильтрованный runtime inspection подтвердил, что активный Portainer монтирует Docker socket read-write и публикует 8000/9443 на всех интерфейсах. Это повышает риск до root-level компрометации хоста при компрометации панели. Точный runtime snapshot и неполученный API Scout result записаны в [container audit](CONTAINER_SECURITY_AUDIT_2026-12-15.md).

`deploy/bin/check-private-config.py` повторно прошёл без раскрытия значений. В Compose по-прежнему нет file-mounted secrets; Compose передаёт ключи БД, Redis, JWT, MinIO и Rails как environment variables, доступные администраторам Docker через inspect. Работающие контейнеры отстают от hardening-настроек исходного Compose: у основной части сервисов фактически `ReadonlyRootfs=false`, отсутствуют `cap_drop` и `no-new-privileges`, хотя исходная конфигурация задаёт эти меры для многих сервисов. Контейнеры не перезапускались.

Trivy 0.69.0 свежим config scan снова выдал 7 High `DS-0002` для Dockerfiles без доказанного non-root runtime. API Scout quickview не завершился: индексирование превысило пять минут при заполнении `/tmp` на 95%; этот образ остаётся с неизвестным Scout результатом. GitHub Actions для последних commits по-прежнему нельзя прочитать через доступный connector (HTTP 404); локальные YAML и SAST проверки не заменяют CI build/scan.

### File-secret compatibility follow-up

Добавлен source-only слой чтения `*_FILE` для API, Rails web, Excel processor и MinIO initializer. На семи изменённых файлах Semgrep `p/security-audit` проверил 95 Ruby/Python правил и дал 0 findings; Ruby и Python syntax checks прошли. Слой ещё не подключён к Compose, `.env.local` не изменялся, Docker secrets не созданы, контейнеры не перезапускались. Поэтому раскрытие значений через `docker inspect` остаётся активным до следующей фазы миграции.

## 2026-12-15 — API image CVE scan follow-up

Trivy 0.69.0 сканировал локальный API image `milk-security-audit/table-api:security-audit-20261215`, digest `sha256:603727f144e5561a3d0bc72e350a972efcb6666551f029a4e15f7c30d15b1362` (сборка создана 2026-12-15). В Debian пакетах найдено 143 HIGH/CRITICAL записей: 1 Critical и 142 High, 56 уникальных CVE. Critical: `CVE-2026-6653` в `libxml2 2.12.7+dfsg+really2.9.14-2.1+deb13u3`; у Trivy нет исправленной версии. Ни у одной из 143 записей в сохранённом JSON нет `FixedVersion`. Это вывод сканера по пакетам/версиям образа, а не доказательство эксплуатации конкретного пути в приложении.

Этот результат уточняет предыдущие пометки «API Scout timeout/unknown»: Scout и Trivy — разные инструменты, а отсутствие Scout-результата не означает чистый образ. Ранее просканированные API образы имеют другие digests, и их результаты не переносятся на этот digest. JSON доказательство: `/var/tmp/trivy-milk-security-audit_table-api_security-audit-20261215.json`.

Обновить пакеты и подтвердить результат локально не удалось: Docker BuildKit не достигает Debian HTTPS mirrors, а прежний build мог завершить `apt-get update` со старыми индексами. Поэтому все Debian-based Dockerfiles теперь очищают прежние индексы и используют `APT::Update::Error-Mode=any` с HTTPS и retries — сборка останавливается вместо выпуска образа на устаревших пакетах. Пересборка API image из изменённого Dockerfile, повторный Trivy/Scout scan и подтверждение исправлений должны пройти на GitHub Actions runner или другом Docker builder с доступом к Debian mirrors. До этого API remediation не считается завершённой и image нельзя публиковать как исправленный.

Минимизация API runtime image остаётся отдельной задачей: в runtime установлены ClamAV, Python/WeasyPrint, Perl/ExifTool и графические библиотеки. Их нельзя удалять без проверки соответствующих функций. Не удалял зависимости наугад. Пакеты с доступными исправлениями нужно обновить в свежей сборке; записи без версии исправления следует перепроверить по Debian Security Tracker и новой базе Trivy после обновления индексов.

## Fresh scanner/runtime follow-up — 2026-12-15

Trivy 0.77.0 rescanned the active API image `milk-security-audit-api:trixie-weasyprint-ooxml-sanitizer-20261207`, digest `sha256:a5ea80685978d6b69bee237d91ac3bcf4bcebe9080827ac2de10962629311c9c`, against the refreshed vulnerability database. It returned 153 Debian package records: 1 Critical, 152 High, 60 unique CVEs. Four package records across three CVEs have known fixed versions: libc-bin and libc6 `2.41-12+deb13u5` → `2.41-12+deb13u6` (`CVE-2026-136270`); libdbus-1-3 `1.16.2-2` → `1.16.6-0+deb13u1` (`CVE-2026-143951`); setuptools `70.3.0` → `78.1.1` (`CVE-2025-47273`). The earlier 0.69 report had an older database and missed those fixed-version fields. Critical `CVE-2026-6653` remains in libxml2; Debian currently lists Trixie as no-DSA/postponed minor and has the fix only in unstable ([Debian Security Tracker](https://security-tracker.debian.org/tracker/CVE-2026-6653)). The active image is still the older digest; a rebuild from the hardened APT source has not completed because the local Docker builder cannot reach Debian mirrors.

Trivy 0.77.0 config scan returned the same single High `DS-0002` in the separate `apps/frontend/Dockerfile`. Docker Scout v1.30.0 rescanned active local images: scheduler 3 packages/3 CVEs, Rails web 3/3, Excel 2/3, and ClamAV signatures 2/3. Each shares `CVE-2026-136270`, `CVE-2026-148636` and `CVE-2026-84243`; only the glibc issue has a known package fix in the scan, while the Perl issue has no fixed version. Active Portainer 2.45.4 has 10 vulnerable packages and 13 unique High CVEs. These are local images, not Docker Hub releases.

A direct read-only `docker inspect` of 15 running containers found that only the ops console currently has `ReadonlyRootfs=true`, `CapDrop=ALL`, and `no-new-privileges:true`. The other 14 still run with writable root filesystems, no capability drop, and no no-new-privileges option, despite stricter Compose source settings. No container was recreated. Portainer still has the Docker socket mounted read-write and its management ports exposed on host interfaces.

The secret migration was hardened further: reject control characters/oversized values; require a host-only empty `milk-secrets` group (also enforced by the deploy-time checker); preserve original environment-file ownership on atomic rewrites and rollback; remove newly created `compose.env` on rollback; validate root-only rollback backups; and restrict the secret directory from `0751` to `0711`, allowing path traversal while preventing directory listing and secret reads. Bandit initially flagged the literal directory mode; the mode now uses permission constants and the High/Medium Bandit scan reports zero findings. Semgrep `p/security-audit` on the migration/checker scripts reported zero findings and zero scan errors. The migration itself remains unexecuted; environment credentials and active containers were not modified.

## CI/CD and candidate image follow-up — 2026-12-15

The four repositories already contain GitHub Actions workflows that run Brakeman (Rails), Bundler Audit (Ruby API), Bandit and `pip-audit` (Python), Semgrep, Gitleaks, Trivy configuration checks, Docker Scout image scans, and optional SonarQube Quality Gates. Publishing/deployment is conditional on passing checks and `AUTO_DEPLOY=true`; pull requests do not deploy. The new step-by-step setup and university handoff instructions are in [GITHUB_ACTIONS_CI_CD_SERVER_SETUP_2026-12-15.md](GITHUB_ACTIONS_CI_CD_SERVER_SETUP_2026-12-15.md).

An API candidate image was successfully built locally after passing host proxy configuration to BuildKit. Candidate digest: `sha256:89b12b23b0476f9ad08c0a54f4a66c58456a40c4d6ec4adea01cf96a2d512c43`. Trivy 0.77.0 reported 56 unique HIGH/CRITICAL CVEs (1 Critical, 55 High) and no fixed versions in its result. Critical `CVE-2026-6653` maps to `libxml2-16 2.15.4+dfsg-1+b1`. This result is specific to the local candidate and does not establish runtime exploitability. The candidate was not published or run. Docker Scout could not complete: the first attempt exhausted the `/tmp` tmpfs, and a retry with `TMPDIR=/var/tmp` timed out after 180 seconds. Scout remains unknown, not clean.

Infrastructure commits were pushed to review branch `codex/security-cicd-20261215` through `b8ef2cc0d77e14f0cea5f525ef64bb0f45255fc9`. This branch is outside the production-deploy ref allowlist. The available GitHub Actions API returns HTTP 404 for the private repository, so the remote run status is unknown; it is not reported as passing. `gh` is unavailable, and repository secrets/`AUTO_DEPLOY` cannot be inspected here. Existing active services and their data were not restarted or modified.

## Fresh runtime/SAST/secret-storage follow-up — 2026-12-15

Semgrep 1.188.0 scanned 1,814 tracked microservice/deployment source files and returned 18 `p/security-audit` findings. Manual review found no confirmed source exploit: the Flask bind is internal to Docker without a published host port; edge proxy variables resolve only to fixed internal service names behind LAN checks; the `internal` signal is on the intended LAN-only ops route; and source error locations repeat their security headers. SARIF evidence is `/var/tmp/semgrep-microservices-security-20261215.sarif`.

Trivy 0.77.0 found one High `DS-0002` in an ignored nested Vite `apps/frontend/Dockerfile`; the path is excluded from the tracked infrastructure repo. A tracked-infrastructure scoped scan returned no High/Critical configuration findings. No changes were made to that separate checkout.

Direct inspection of 15 live containers contradicted the hardened Compose declarations: 14 have writable root filesystems, no dropped capabilities, and no `no-new-privileges`; only `ops_console` has all three protections. The live Nginx configuration is also stale: its `/_limited` handler emits only `Retry-After`, and `/_unavailable` omits Referrer-Policy and Permissions-Policy. The tracked source defines the intended headers, but the active edge container runs an older image digest. Portainer remains exposed on 8000/9443 across all interfaces with a read-write Docker socket mount. These runtime risks are documented; no container was restarted.

Secret files on disk remain mode `0600` in a mode `0700` generated directory, but active container `Config.Env` still contains secrets. The file-secret overlay is inactive; host group `milk-secrets` is absent. Migration could not proceed because this session has no non-interactive sudo authentication. No environment values or files were changed. A runtime/source comparison found that unrelated active Postgres, Redis, and MinIO containers contain sensitive keys absent from their current Compose service definitions, consistent with containers created from an older configuration. Docker Scout's Debian-only API candidate scan failed during image staging because the `/tmp` tmpfs was nearly full; the candidate Scout result is unknown.

The `compose-security-summary.py` report now identifies unexpected sensitive environment key names per running service while suppressing values. Python validation and execution succeeded; targeted Semgrep found zero findings. This code change does not alter the deployed containers; verified remediation requires a reviewed stack recreation and read-only recheck of runtime key names. Preserve current local data and complete a recovery rehearsal before that recreation.

Infrastructure and app-image deployment now include a post-rollout runtime gate. It checks the `operations` profile, configured user, read-only roots, capabilities, `no-new-privileges`, unexpected sensitive environment keys, and expected running services. It updates an already-running ops console but does not start an inactive one. Against today's containers the gate correctly fails with stale configuration; it has not been run through a deployment. Python/shell syntax, Compose config parsing, and targeted Semgrep passed. Both full and Debian-only Docker Scout API candidate scans failed downloading the Java advisory database from GHCR (`PROTOCOL_ERROR`); neither generated a report.

Docker Scout completed on the rebuilt scheduler candidate (132 packages, 30 findings: 1 High, 1 Medium, 28 Low). The High `CVE-2026-148636` is in Debian Perl, but the image lacks the vulnerable `CPAN::Meta::YAML` module; the Python scheduler request parser uses JSON. Added a runtime-checked, image-tag/package-version-scoped OpenVEX assessment to the Docker Scout CI gate. Scout loaded that VEX and the resulting SARIF retained 29 findings (1 Medium, 28 Low), with the High finding suppressed. This does not clear other images or the remaining findings. The API Scout result remains unknown because GHCR's Java advisory database download failed. See [container audit](CONTAINER_SECURITY_AUDIT_2026-12-15.md) for evidence and limits.

The extended local audit found additional release blockers: Portainer 2.45.4 has 14 High records/13 unique CVEs, a failed Scout policy (runs as root, 10 fixable Highs, stale base), and a read/write Docker socket with management ports exposed on all host interfaces. The Compose-selected MinIO initializer has 19 High findings; the new local Trixie candidate reduces this to one Perl High that is not applicable because the vulnerable module is absent, but its Scout policy still flags Debian copyleft licenses and missing SPDX SBOM attestation. A new Scheduler candidate updates fixed glibc packages and passes its Critical/High gate with scoped VEX; full scans still report lower-severity CVEs. API Scout could not download its Java DB from GHCR, so an independent Trivy scan is running. The live stack remains stale and environment secrets remain visible to Docker administrators; the file-secret migration is not activated because the host group and privileged access are unavailable. Detailed per-image evidence and limits are in [container audit](CONTAINER_SECURITY_AUDIT_2026-12-15.md).


## Latest local follow-up

The active local API image was scanned with Trivy 0.77.0 after refreshing its vulnerability and Java databases: **153 package/CVE records, 60 unique CVEs (1 Critical, 152 High)**. Critical `CVE-2026-6653` affects `libxml2` and has no fixed version in Trivy's result. The image remains blocked from release pending package remediation and a fresh candidate scan. Docker Scout could not complete its API scan because the Java advisory database download failed, so Scout status is unknown.

The local source follow-up hardened the private-config check for writable parent directories, hardened the secret directory parent and rollback names, and changed PDF XML parsing to `defusedxml` with DTD/entity rejection. Seven focused tests and a targeted Semgrep scan of four changed/new Python files passed. GitHub Actions was not connected to or queried, following the user's instruction; no remote workflow result is claimed. No active service was restarted, no production host was changed, and the secret-file migration remains unapplied because the required host group and privileged access are unavailable.

The latest local runtime/security pass confirms that 13 of 14 running Compose services still drift from the hardened Compose configuration: writable root filesystems, missing capability drops, missing `no-new-privileges`, and/or unexpected secret environment keys. The ops console is the only one with the runtime filesystem/capability controls applied. The Portainer 2.45.4 management container is not Compose-managed, has Docker socket RW access, and binds ports 8000/9443 to all host interfaces. Scout found 13 unique High CVEs (10 fixable); 2.45.5 reduces this to 9 unique High CVEs, so neither is cleared. Keep Portainer management access on a trusted host network/VPN and plan a tested upgrade.

Current Semgrep results: 18 findings across 202 tracked files, zero scanner errors—17 reviewed Nginx configuration signals and one false positive because `docs/presentations/build_schedule_presentation.py` writes XML but does not parse it. Current Trivy config scan found one High `DS-0002` in an untracked frontend Dockerfile outside this repository. Compressed scanner reports are stored in `evidence/2026-12-15-followup/`.

The current API candidate scan reduced the active image from 60 to 56 unique High/Critical CVEs, but still reports one Critical (`CVE-2026-6653`) and 55 other unique High/Critical IDs; it is not release-cleared. Nested Semgrep scans were clean for API, Rails and frontend; Excel's single bind warning is mitigated by the absence of host port publication and the internal-only Compose network. Local checkout permissions were hardened after discovering world/group-writable source trees and three permissive credential files. The file-secret migration is still disabled, so container-inspect secret exposure persists.


### Nested repository secret scan and final local permissions

Gitleaks 8.30.1 history scans found no secrets in the API (149 commits), Rails web (699 commits), or frontend (65 commits). Excel produced one `generic-api-key` false positive in `LIVE_UPLOAD_VERIFICATION_2026-10-28.md:13`; triage identified only public Docker image/tag metadata. The root infrastructure repository had historical and current generic-key matches; manual review found no confirmed live credential. The API repository tracks `.env.test`; the scan found no credential there, but replace it with a sample file before transferring the repository unless its test-only contents are intentionally required.

Local filesystem permissions are now tightened: zero of 29,813 regular files and zero of 3,004 directories under `apps/` are group/other-writable. The five local `.git` directories are `0700`, with index files `0600`. API `.env.local`, `.env.test`, Rails `config/master.key`, and local environment files are `0600`; no file contents were changed. These host-side permissions do not remove secrets already stored in running container environments. The dedicated secret-file migration remains inactive because the required host group and privileged access were unavailable.


### Latest secret-migration and scanner follow-up

The secret migration now fails closed unless the resolved Compose model has exactly the intended secret mounts and file mappings for all secret-consuming services. The real 15-service/13-secret overlay passed, and no nonempty credential values remain in service environments under that overlay. Eight focused tests, Python compilation, the private-config checker, and targeted Semgrep (79 rules, zero findings/errors) passed. This is not yet active on the host: the marker and secret files are absent, the required host group is absent, and running containers still expose environment values through Docker metadata.

A fresh Docker Scout run found 14 High records / 13 unique CVEs in Portainer 2.45.4. Portainer still runs with a writable root filesystem, a read/write Docker socket, and 8000/9443 exposed on all interfaces. The API candidate Scout scan failed downloading its Java advisory database from GHCR; independent Trivy evidence reports 56 unique High/Critical CVEs, including one Critical. The live runtime checker still reports 58 drift findings across 14 running Compose services. No services were restarted, no GitHub Actions were queried, and nothing was pushed.


### External runtime coverage update

The runtime security gate now includes unmanaged containers on the local Docker engine and catches read-write Docker socket mounts in all containers plus public bindings of common database/control-plane ports. Its current 65 findings comprise 58 Compose/runtime drift findings and 7 Portainer findings. Portainer has a read-write Docker socket, root execution, writable root filesystem, missing capability drops and `no-new-privileges`, and public bindings on 8000/9443. Scout supplied no tag recommendations for its current 2.45.4 image.

The expanded gate and secret-overlay checks pass 12 focused tests and targeted Semgrep (79 rules, zero findings/errors). This is detection and source hardening only; the running stack remains unchanged and the file-secret migration is not active.


### Portainer image candidate assessment

The official Portainer CE 2.45.5 LTS candidate scans better than 2.45.4 but remains uncleared: Docker Scout returned 10 High records / 9 unique CVEs, down from 13 unique in 2.45.4. Scout returned no base-image tag suggestions, and the queried 3.1.0 image tag was unavailable. I did not update the Docker Desktop extension: Portainer recommends a configuration backup before upgrade, and this candidate still fails the High-CVE gate.


### Final local follow-up — 2026-12-15

Fixed the Excel processor's production startup: it now launches pinned Gunicorn with one bounded threaded worker and starts one Redis consumer after worker initialization. Local candidate image `milk-security-audit-excel:gunicorn-fix-20261215` (`sha256:c5301daf8a76f38d7aaa94d969763c98b80fed4d58ce74c1447b8bfb7cb7c900`) built successfully and passed an isolated startup/health smoke check. The smoke returned 503 as expected because database and Redis were intentionally absent. Updated Excel Semgrep scan: 81 tracked files, zero findings. Docker Scout reports one High `CVE-2026-148636` in Perl with no fixed version, so this candidate remains uncleared and was not deployed.

Latest other checks: infrastructure Semgrep found 18 results with no scan errors (17 reviewed Nginx signals, one XML-writing false positive); Brakeman found zero Rails warnings; Trivy config found one High `DS-0002` in the separate ignored Vite Dockerfile; the API candidate Trivy scan still has 56 unique High/Critical CVEs, including one Critical. API Docker Scout is unknown because its GHCR Java DB download failed with `PROTOCOL_ERROR`. Full details and compressed scanner outputs are in [the final follow-up evidence](evidence/2026-12-15-final-followup/README.md).

No GitHub Actions account was accessed, no images were pushed, and no running container was recreated. The 65 runtime hardening findings, Portainer's exposed Docker socket and management ports, and environment-based secrets in active containers remain unresolved. This review does not clear the release for deployment.


Final verification details: the Excel processor's full unittest suite passed **139 tests** inside the candidate image in a network-disabled container with source mounted read-only. Deployment security helper suites passed **11 tests**; Compose parsing, the private-config checker, changed-helper Python compilation, and `git diff --check` passed. A read-only idle sample of the existing Rails `schedule_web` container at three 15-second intervals showed 22 aggregate descriptors each time and 6 in the Ruby server process. This short 30-second sample does not rule out a long-duration descriptor leak.


### Docker Scout VEX validation and Excel CI security coverage — 2026-12-15

A CI-style Docker Scout run revealed a tag-based VEX mismatch on an image with attested SBOM metadata: Scout loaded the statement but continued to report the Perl High CVE. Per Docker's current VEX guidance, changed the shared and Excel-local helpers to identify the exact image digest and use that digest in the product PURL. Docker Scout then reported zero High/Critical packages for both the Excel candidate and Scheduler candidate after independently confirming the vulnerable Perl module was absent. The package was not patched; the finding is only assessed as not affected for those exact digests.

The Excel Actions workflow now generates digest-scoped VEX, passes it to the Docker Scout gate, runs Trivy Dockerfile config analysis, and uploads scanner SARIF. `actionlint`, targeted Semgrep (79 rules), Bandit High checks, and Excel Trivy config scan passed locally. Hosted Actions were not accessed. The helper and workflow changes are local commits not pushed to the blocked account.


### Refreshed Rails and ClamAV candidates — 2026-12-15

Built local Rails web and ClamAV signatures candidates from the checked-in Dockerfiles using current Debian Trixie package indexes. Both received glibc `2.41-12+deb13u6`. Trivy found 13 unique High CVEs in Rails (no Critical) and 20 unique High/Critical CVEs in ClamAV (1 Critical, 19 High). The Rails Docker Scout scan is incomplete because GHCR's Java DB download failed with `PROTOCOL_ERROR`; ClamAV has no completed Scout result. Neither image is cleared, published, or deployed. Full evidence: [container report](CONTAINER_SECURITY_AUDIT_2026-12-15.md) and [scan bundle](evidence/2026-12-15-final-followup/README.md).

The secret-file migration remains source-only. `sudo -n id` requires interactive authentication; the checked local `.env` files remain mode `0600`, and the private-config checker passes. Running containers retain environment-based secrets.


## Trivy refresh and fail-closed image publication gates — 2026-12-15

Refreshed the Trivy 0.77.0 vulnerability database and scanned local image candidates. The new results still block release: API 150 records / 56 unique CVEs (one unique Critical `CVE-2026-6653`); Rails 50 / 13; Excel 47 / 11; Scheduler 47 / 11; ClamAV 56 / 20 (one Critical `CVE-2026-6653`); MinIO initializer 47 / 11. Redis and edge candidates returned zero High/Critical results in this scan. The PostgreSQL candidate returned 274 records / 139 unique CVEs, including 13 Critical CVEs, but that local image was not rebuilt in this follow-up and must be rescanned from the current Dockerfile build before release decisions.

Confirmed locally that Trivy 0.77.0 consumes the digest-scoped OpenVEX document and removes only Perl `CVE-2026-148636` from the Excel result. It still reports 47 High records across 11 other CVEs. The same scoped exception is configured for Scheduler. This is a not-affected assessment for one image digest, not a package fix or an image-level pass.

Added a Trivy 0.77.0 High/Critical image gate ahead of Docker Scout and `docker push` in all four publishing workflows: infrastructure, API, Rails, and Excel. Trivy VEX is wired into infrastructure and Excel; report SARIF and artifacts are retained. Unresolved findings intentionally cause the gate to fail, preventing publication and deployment. No hosted Actions were invoked because the user’s existing GitHub account cannot run them. No account was accessed, nothing was pushed, and no service was deployed.

Workflow verification limitation: `actionlint` is not installed in this continuation environment, so its earlier pass does not cover these edits. Final workflow YAML and diff checks must be run locally before commit. Exact candidate scan outputs and the release matrix are in [the final follow-up evidence](evidence/2026-12-15-final-followup/README.md).

## Final control update — 2026-12-15

This section supersedes earlier image counts and strict “fail on any known CVE” wording above for the specific images and workflow revision below. It does not supersede source findings or operational blockers that remain explicitly listed.

### Reproducible image scan scope and results

Trivy 0.77.0 with the local vulnerability DB refreshed on 2026-12-15 scanned all 11 active local service images. The saved reports are in [the final evidence directory](evidence/2026-12-15-final-followup/README.md). Findings include API 60 unique High/Critical CVEs (one Critical), Rails 15, Excel and Scheduler 12 each, ClamAV 21 (one Critical), MinIO initializer 27 (two Critical), and PostgreSQL 139 (13 Critical IDs). Active Edge, Redis, and MinIO had no High/Critical findings. Portainer 2.45.4 had 10 unique High CVEs. These counts are scanner results on local image digests; they do not attest to Docker Hub or production artifacts.

PostgreSQL was rebuilt from pinned Debian 13 PostGIS base `sha256:91098df530c92202d69193ded45dd47e6d0b6a3117a6398b0abe2be365f23550`, retaining PG 15 and upgrading PostGIS/pgRouting to 3.7.0/4.0.3. A temporary isolated database successfully created and queried both extensions. No persistent volume was mounted or changed. The new image digest is `sha256:8e3ab658d3f840596ae383595cf6e1528fe1baa9ef0beb6a1a3ae3cb2066caab`; the control scan has 95 package/CVE records, 35 unique IDs, one Critical (`CVE-2026-6653` in libxml2), and no Trivy fixed version. Docker Scout reported 12 different High/Critical IDs; the mismatch is preserved, not resolved. This change requires backup, restore, and application-migration rehearsal on a disposable copy before a persistent rollout.

### CI policy and verification

The four image pipelines now produce a Trivy JSON inventory and compare it with package-specific, expiring baselines. Each existing Critical/High tuple has a rationale, risk statement, remediation plan, scanned digest, source commit, and expiry of 2027-01-15. CI fails for a new CVE/package/ecosystem tuple, a severity increase, an expired/incomplete baseline, or a malformed scan report. The baselines do not claim findings are false positives. Docker Scout remains visible in reports/SARIF but does not independently block because advisory downloads failed for some local candidates. Trivy is the deterministic image gate for new findings. Focused comparator tests passed 7/7; replay of all nine candidate inventories against their baselines passed.

The current workflow files passed `actionlint` v1.7.12, Ruby YAML parsing, and `git diff --check` locally. This is a syntax/config validation only: GitHub Actions has not run because the current personal account is unavailable and a replacement/university account has not been configured. No Docker Hub push or production rollout was performed.

### Remaining blockers and limits

The security completion criterion is **not fully satisfied** yet. The baseline mechanism and local control scan are in place, but full current-commit application build/test/lint results have not all been demonstrated; the API suite previously had 81 failures in 368 examples and must be rerun/fixed in the new repo. Semgrep found 18 infrastructure signals (17 reviewed Nginx signals and one XML-writing false positive); Rails Brakeman returned zero warnings; Excel Semgrep returned zero findings. A Trivy config scan still has one High finding in the separate, unused Vite Dockerfile. Docker Scout could not finish API/local image scans when its Java advisory DB download failed, so those are unknown rather than clean.

Secret migration is still blocked because noninteractive sudo is unavailable. The current running containers have secret-bearing environment variables and Compose hardening drift. Portainer still has a writable Docker socket and publicly published management ports. PostgreSQL/pgRouting change needs backup/restore rehearsal. Do not interpret the local static checks as a deployment approval.

To finish the stated criterion, restore access to the new Actions account, run the configured checks on the exact commits, resolve any new failing findings and app test failures, and complete the documented secret/runtime and backup prerequisites before deployment. Stop after that full check, remediation, and one control scan; no further classes of scan were added in this pass.

### Final validation status

The image baseline gate was moved into an independent `image_vulnerability_gate` job in all four workflows. It runs for pull requests and pushes whether or not `AUTO_DEPLOY` is enabled; image publication/deployment still requires the existing release conditions and a successful gate. Local `actionlint` v1.7.12, Ruby YAML parsing, comparator unit tests (7/7), baseline replay (9/9 saved candidate reports), `git diff --check`, the private-config checker, and `deploy/bin/compose.sh config --quiet` passed.

The application checks are not all green in this workspace: API RSpec stopped before examples because PostgreSQL at `127.0.0.1:5434` refused the connection; a previous full API run reported 81 failures among 368 examples. Rails tests/lint could not start because the pinned Ruby `3.4.7` is not installed locally. Host Python has no `pytest`, so the Excel test command could not run here; the earlier isolated candidate-image run recorded 139 Excel tests passing. Semgrep and Bandit executables are not installed in this continuation environment, so the new baseline comparator was not included in a fresh SAST run; prior Semgrep results for the other reviewed paths remain documented. Hosted Actions were not accessed. These gaps mean the full completion criterion is **not met**.

Runtime drift check still fails: the current containers are missing some Compose read-only, capability-drop, `no-new-privileges`, user, and environment-key restrictions. Portainer has a writable Docker socket and publishes management ports on all interfaces. The local noninteractive user lacks sudo permission for the secret-file migration; active containers still expose secret-bearing environment variable names. No restart, migration, publish, push, or production deploy was performed.

### Local repository revisions

The reviewed work was committed locally, without pushing: infrastructure/documentation `5984b9e`, API `de85b2d`, Rails web `bb3fb88`, and Excel processor `f838055`. No GitHub Actions account or remote was accessed. The scan artifacts retain image digests and the source HEADs captured during their builds; because the commits were made after the scans, those artifacts are evidence for the recorded local candidate images, not a post-commit CI attestation. Run the new workflows on the replacement university account against these commits after the application test and operational blockers are addressed.

## Additional targeted Docker Scout check — 2026-12-16

Docker Scout 1.30.0 completed on cached Portainer images: active 2.45.4 has 14 High records across 13 CVE IDs; the local 2.45.5 candidate has 10 High records across 9 IDs, with no Criticals reported. Four IDs no longer appear in the candidate, but nine High IDs remain. The candidate was not deployed, and updating it would not fix the active RW Docker socket or public management-port exposure. SARIF reports are in the final evidence directory.

The secret-file permission checker and all 11 deployment security tests pass. `.env`, `.env.local`, and generated Compose env are ignored by Git and mode `0600`; the generated directory is `0700`. The file-secret mode is still inactive: `milk-secrets` and root-owned secret files are absent, the running containers still have secret-bearing environment variables, and noninteractive sudo is unavailable. The migration was not run. See the [secret-storage runbook](SECRET_STORAGE_AND_ROTATION_2026-12-15.md) and [deployment migration instructions](../../deploy/DEPLOYMENT_GUIDE.md#file-backed-compose-secrets).

## Security continuation — config SAST and secret controls, 2026-12-16

Trivy 0.77.0 configuration scanning detected 13 config targets and one High DS-0002 in the ignored legacy Vite checkout `apps/frontend/Dockerfile`; that path is not the active Rails service (`apps/schedule_web`). The scan used embedded Trivy checks after the local policy cache was absent and check updates were skipped. A sanitized result is stored in `evidence/2026-12-15-final-followup/static-config-control-20261216.json`.

Semgrep 1.188.0 ran 79 `p/security-audit` rules over the five secret, runtime-check, VEX, and baseline-comparator helpers; 100% of lines parsed and there were zero findings. The deployment secret/runtime unit tests pass 11/11. `.env`, `.env.local`, and `deploy/generated/compose.env` are ignored by Git and mode `0600`; the generated parent directory is `0700`. These protections reduce exposure to other unprivileged local users but do not stop Docker administrators from reading current container environment values. File-secret mode is still inactive because GID 60000/group creation and root ownership require host sudo, which this session lacks. The prior diagnostic exposure also means coordinated credential rotation is outstanding. No secrets were printed or changed in this continuation.

A stale root Git `origin` pointed at the unrelated `milk_proto` repository. The local remote and branch upstream have now been corrected to `milk_schedule_infrastructure`; the branch is 12 commits ahead of its correct tracking ref. No push occurred. The full Scout batch stalled on API/Rails indexing, but targeted cached Portainer scans completed and are recorded above.

## Docker Scout cross-check — ClamAV and MinIO initializer, 2026-12-16

Docker Scout 1.30.0 found three High package/CVE results on the active ClamAV image: CVE-2026-84243, CVE-2026-148636, and CVE-2026-136270. The digest-scoped not-affected VEX removed only CVE-2026-148636 after the helper confirmed `CPAN::Meta::YAML` is absent; the two glibc findings remain and both report fixed version `2.41-12+deb13u6`. The refreshed ClamAV candidate reported only CVE-2026-148636 without VEX, and zero results with VEX bound to its canonical `xjensu/table-clamav-signatures` image digest.

The MinIO initializer candidate similarly changed from one High CVE-2026-148636 to zero Docker Scout results when the VEX used the canonical image identity. These are narrow applicability statements; they do not patch Perl or suppress other CVEs. Trivy still reports additional High/Critical results for both candidates, so neither is cleared for release. Docker Scout requires the VEX product and affected package to match the analyzed artifact for a `not_affected` exception to filter a finding; the archived local scans verified that behavior for these candidate digests ([Docker Scout VEX documentation](https://docs.docker.com/scout/how-tos/create-exceptions-vex/)).

### Baseline identity hardening — 2026-12-16

The comparator now requires the workflow to pass an expected repository identity, rejects a baseline for a different service, and validates the top-level baseline expiry even when that baseline has no entries. Added regression tests for image mismatch and expired empty baselines. The refreshed test suite passes 7/7; all nine saved Trivy reports still match their service baselines; actionlint and Semgrep remain green on the modified workflows/helper.
