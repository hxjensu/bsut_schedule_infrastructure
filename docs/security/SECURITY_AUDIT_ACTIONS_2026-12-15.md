# Журнал аудита безопасности и CI/CD — 2026-12-15

## Область проверки

Проверены локальные исходники и deployment workflow четырёх компонентов: инфраструктура/scheduler, Hanami API, Excel processor и Rails frontend. Production сервер не сканировался и не изменялся. Docker containers не перезапускались. Секреты, локальные базы и резервные копии не удалялись.

## Исправления этого прохода

1. **Scheduler callback credential forwarding:** callback URL теперь ограничен HTTP(S), не допускает userinfo/query/fragment, не использует настроенные proxy и не следует redirect. Это закрывает путь случайной передачи progress token заголовка новому redirect destination.
2. **Excel SQL identifier construction:** идентификаторы таблиц/колонок цитируются через dialect preparer, значения передаются отдельными параметрами с внутренними индексированными именами. Ранее Bandit B608 был сигналом на динамическую SQL форму; проверенные call sites опирались на метаданные схемы. Исправление — defense-in-depth, не утверждение об exploitability исходной реализации.
3. **Service discovery:** запросы валидируют схему/hostname и отклоняют credentials/query/fragment, ACL token не отправляется через redirect/proxy, пустой токен не допускается. Ошибки регистрации/health теперь видимы, ограничены по частоте и не включают содержимое исключения/секрета.
4. **Nginx fallback/rate-limit headers:** нужные защитные заголовки добавлены непосредственно в дочерние error/limit locations, где `add_header` наследование Nginx могло не сработать. Fallback теперь возвращает согласованный набор заголовков.
5. **API worker logs/errors:** удалён вывод exception message и сырого payload из затронутых relay, worker, media, report и admin paths; наружу остаются класс ошибки/безопасная причина. Это уменьшает вероятность записи URL, данных и содержимого документа в логи.
6. **API worker container permissions:** для нескольких API-backed workers добавлены UID/GID 65532, read-only root filesystem, ограниченные tmpfs, удаление capabilities и `no-new-privileges`. Неиспользуемые прямые raw secrets удалены из environment worker-ов; compound DB/Redis/object-storage URLs пока остаются необходимыми.
7. **Release safety:** API image deploy теперь делает закрытый PostgreSQL custom-format backup до миграций, проверяет его `pg_restore --list`, только после этого мигрирует БД; оставляет последние семь локальных архивов. Это не заменяет MinIO backup/restore rehearsal.
8. **CI/CD:** добавлены workflow checks для Brakeman, Ruby/Python dependency audit, Semgrep, Gitleaks, Trivy config scan, Docker Scout CVE gate, проверки синтаксиса и проектных тестов; SonarQube подключается после настройки его host/token. Deployment job требует успешных проверок, целевую ветку и `AUTO_DEPLOY=true`.
9. **Root execution boundary:** основной автоматический deploy не должен устанавливать host firewall/systemd services. Эти установочные шаги запускаются один раз вручную с root во время bootstrap; GitHub deploy выполняется от отдельного Linux deploy account. Docker socket access всё равно root-equivalent и требует защиты.

## Выполненные локальные проверки

- YAML parsing прошёл для всех четырёх workflow файлов.
- `sh -n` прошёл для `deploy/bin/deploy.sh` и `deploy/bin/deploy-image.sh`.
- Python `compileall`/`py_compile` прошёл для scheduler, discovery, deploy helpers и Excel SQL module.
- Ruby VM скомпилировал 1,079 `.rb` файлов API без синтаксических ошибок.
- `git diff --check` прошёл в корневом, API, Excel и Rails репозиториях после устранения CRLF trailing whitespace.
- Никакие app test suites в этой локальной среде в рамках этих пунктов не запускались; CI workflow запускает предусмотренные тесты после push.

## Ранее найденные/остающиеся риски

- Источники и образы, собранные до свежих правок, не содержат текущих исправлений. Их надо заново собрать и проверить в Actions.
- Docker Scout на 15 декабря: PostgreSQL и Redis кандидаты имеют 0 High/Critical findings; MinIO initializer после перехода на Trixie оставляет CVE-2026-148636 (High, fixed version не указан); API image scan упёрся в 120-секундный timeout при indexing и остаётся неподтверждённым. Детали включены в итоговый security report и SARIF оставшихся сканов находится в `docs/security/evidence/2026-12-15-container-audit/`.
- Trivy Dockerfile scan обнаружил семь High DS-0002 alerts (runtime images без явного non-root `USER`); перечислены в итоговом отчёте. Не все указанные Dockerfiles относятся к активному production compose, требуется проверить релевантность и runtime requirements.
- Trivy audit от 13 декабря также оставил root-default Dockerfile signals у API, ClamAV updater, MinIO initializer, edge, PostgreSQL и Redis. Позднейший scan обязателен; ошибка не равна подтверждённому runtime exploit.
- ClamAV signatures previously stale/blocked by CDN. Кодовый CI не чинит CDN и не делает старые подписи свежими; required malware scanning должен оставаться fail-closed.
- API worker-ам всё ещё требуются составные `DATABASE_URL`, `REDIS_URL` и storage credentials; доступ к контейнерному environment возможен для Docker administrators.
- Полный безопасный deploy требует проверенных PostgreSQL и MinIO backups и успешного restore rehearsal на изолированной среде. Workflows не проверяют удалённые backup snapshots.
- Текущие remotes и ветки личных репозиториев отличаются от будущих university repos. Для переноса обновить branches, image namespace, Sonar keys, secrets и серверный remote согласно отдельному гайду.
- GitHub Actions не завершены пока нет commit/push; status workflows будет добавлен в финальное сообщение после ожидания доступных Actions.

## Что не выполнялось

Не проводились активные проверки production/публичных адресов, восстановление/удаление данных, смена токенов, production migrations, образная публикация или выкладка на сервер. Local working copies содержали не относящиеся к текущей работе изменения; staged/commit selection должен ограничиваться текущим security/CI scope.


## Дополнительный container/runtime pass

- Docker Scout scans of local active and refreshed images: PostgreSQL, Redis, MinIO and edge had no High/Critical findings in captured scans. API refreshed candidate had 58 unique CVEs (150 package records) using Trivy; active API had 60 unique CVEs (153 records). Refreshed Excel/scheduler/ClamAV candidates each retain CVE-2026-148636. Refreshed web scan failed at Docker Scout Java DB download (`PROTOCOL_ERROR`); the follow-up Trivy executable was unavailable.
- Portainer 2.45.4 scan: 13 unique CVEs, management ports bound to all host interfaces and Docker socket mounted read/write. Pulled/scanned 2.45.5 candidate still retained 9 unique CVEs; no active Portainer change was made.
- Runtime inspect showed existing API/Rails/Nginx processes run as root with writable roots, while committed Compose contains hardening for API workers and Rails. A future controlled container recreate is needed to apply it. No containers were restarted.
- Added explicit scheduler Compose UID 10001 to match the image. `./deploy/bin/compose.sh config --quiet` succeeded.
- Container image findings and limitations are documented in `CONTAINER_SECURITY_AUDIT_2026-12-15.md`; SARIF evidence is stored beside it.


## CI deployment credential files

All four deployment workflows now create an unpredictable private temporary directory under `RUNNER_TEMP`, remove it on normal shell exit, and unset the SSH key and host-key environment variables after writing the files. This reduces credential lifetime on the runner. Cleanup is best effort: abrupt runner termination can bypass shell traps, and runner administrators can access job secrets. YAML parsing and `bash -n` passed for all four changed deployment steps; the remote Actions runs have not been verified.


## Storage initializer endpoint validation

The MinIO initializer now rejects endpoint URLs with embedded credentials, non-root paths, query strings, fragments, invalid ports or malformed hosts before passing storage credentials to `mc`. This is configuration hardening; no exploit was demonstrated. The existing initializer suite, extended with invalid endpoint cases, passed all nine tests. The current deployment mounts this script into the initializer container; a running process is not modified, but future initializer runs use the checked-out file.


## Checkout credential persistence

All 16 `actions/checkout` steps across infrastructure, API, Excel and Rails workflows now set `persist-credentials: false`. This avoids leaving the checkout token in Git configuration for later build, analysis and third-party action steps. The workflows were inspected for subsequent local Git operations requiring that token; the infrastructure server-side Git fetch uses the server's own credentials over SSH. YAML parsing confirmed the setting on every checkout step. Full GitHub Actions execution remains unverified. API worker credentials remain shared because the workers boot Hanami settings and providers; removal requires a separately verified application initialization change.


## SSH deployment path validation

The deployment workflows interpolate `DEPLOY_PATH` into an SSH remote shell command. Their former shell `case` only rejected invalid characters when the string already began with `/`; a relative value containing shell metacharacters passed the check. The value is a privileged deployment secret controlled by the repository/environment administrator, so exploitation requires control over that configuration; no exploitation was observed. All four workflows now require an absolute path and separately reject characters outside the explicit allowlist. YAML parsing and six positive/negative shell validation cases per workflow passed. Remote Actions execution remains unverified.


## Docker build context secrets

API, Rails, discovery and the legacy frontend `.dockerignore` files now exclude nested `.env` files, private-key extensions and default SSH private-key names. Synthetic Docker builds verified that dummy root/nested environment files and keys were absent from the copied context. PostgreSQL, Redis and antivirus Dockerfile-only contexts now use explicit allowlists. Existing `.dockerignore` rules do not prevent every possible custom-named secret; keep credentials outside build contexts and review image contents. The legacy frontend checkout has unrelated local changes; its `.dockerignore` change was left uncommitted for review, and the checkout's main branch was not pushed.


## 2026-12-15 — поиск уязвимостей в остальных сервисах и remediation

1. Пересобрал из текущих source/build contexts API, Rails web, Excel processor, scheduler, PostgreSQL, Redis, ClamAV signatures и MinIO initializer с `docker compose -f compose.build.yml build --pull --no-cache`; edge пересобран отдельно из `deploy/edge`. Теги имеют префикс `security-audit-20261215`; работающие сервисы не менялись.
2. Trivy 0.69.0, база локального кэша от 2026-12-14 UTC, просканировал эти кандидаты и локальные Portainer images. Повторный скан API после правки Dockerfile также завершён. `--skip-db-update` использовался для повторяемости; результаты с сохранёнными версиями пакетов находятся в `evidence/2026-12-15-microservice-audit/trivy-microservice-findings.json.gz`.
3. Исправил API image: Dockerfile ставит ClamAV `1.4.7+dfsg-3` и нужный PCRE2 из точечно закреплённого Debian Sid источника, удаляет этот источник перед общим `apt upgrade`, и удаляет `pip` вместе с `setuptools` из runtime venv. Проверил, что контейнер сообщает ClamAV 1.4.7 и что Python импортирует WeasyPrint и Pillow. Официальная заметка ClamAV подтверждает исправление четырёх перечисленных CVE в 1.4.7; Trivy пока продолжает отмечать их без fixed version. Не скрывал эти сигналы.
4. Исправил root Gitleaks CI: сканирование запускается с рабочей директорией `/repo` и target `.`. Добавлены только точечные line fingerprints для шести release image metadata false positives. Тестовый tracked snapshot с текущим `.gitleaksignore` вернул exit 0 / no leaks.
5. Перепроверил PostgreSQL upgrade path только как disposable prototype: PostgreSQL 15.20 Bookworm, PostGIS 3.7.0, pgRouting 4.0.3. `CREATE EXTENSION postgis`, `CREATE EXTENSION pgrouting`, получение версий прошли. Trivy снизил результат с 274 package/CVE записей / 23 Critical до 169 / 5 Critical. Prototype не подменял активный образ и не использовал существующий volume; full dump/restore и collation/index validation не проводились.
6. Nginx edge кандидату удалось подтянуть Alpine packages до Nginx 1.28.3-r12. Trivy: 0 High/Critical против 99 записей, включая 8 Critical, на старом локальном edge image. Активный контейнер не заменялся.
7. Обновил отчёт: текущий PostgreSQL образ на Debian 11 не проходит release gate; Portainer 2.45.4/2.45.5 также имеет High CVE, активный management plane не менялся. Исправленные и неразрешённые находки перечислены в полном отчёте; все package/CVE строки сохранены в compressed JSON evidence.

### Проверки

- Docker build API с точечно закреплённым ClamAV 1.4.7 — прошёл.
- API runtime smoke: `clamscan --version` показал 1.4.7; WeasyPrint/Pillow импортируются.
- PostgreSQL prototype: обе расширения созданы; `PostGIS_Full_Version()`/`pgr_version()` отдали версии. Это smoke check, не restore test.
- Edge Docker build, включая `go test ./...`, прошёл.
- Gitleaks clean tracked snapshot — exit 0, `no leaks found`.
- Полные GitHub Actions/SonarQube результаты ожидаются после push; автоматическая публикация образов и production deploy локально не выполнялись.

### Остаточные блокеры

- API/ClamAV/прикладные Debian Trixie образы остаются с системными Critical/High результатами, включая CVE-2026-6653; текущая Debian tracker страница не показывает stable fix.
- PostgreSQL на Debian 11 имеет 23 Critical package/CVE records и 251 High; переход требует проверенного dump/restore.
- Portainer требует отдельного ограничения сетевого доступа и обновления после анализа его оставшихся уязвимостей.
- До чистого image gate и PostgreSQL restore rehearsal не запускать production rollout.


## 2026-12-15 follow-up — Docker Scout, runtime configuration, secret handling

1. Ran Docker Scout CLI `v1.30.0` on local Redis, edge, Silo/MinIO, PostgreSQL, and ClamAV image candidates. High/Critical results: Redis 0, edge 0, Silo 0, PostgreSQL 0, ClamAV 3. PostgreSQL Scout scanned digest `f7b97029cba8…`; the Trivy current-source and Bookworm images are different digests (`75272d4abe33…` and `f30135628376…`), so they have no comparable same-digest Scout result. The API scan did not complete because Scout could not stage its 1.06 GB local image in the available temporary filesystem; the incomplete scan is not recorded as clean.
2. Evaluated Scout's experimental default policies for Redis and edge. Both failed the root-user, copyleft-license, and missing SPDX-attestation policies. The CVE policy passed for those images. License and attestation warnings are not CVEs.
3. ClamAV Scout identified `CVE-2026-84243` and `CVE-2026-136270` in glibc, with `2.41-12+deb13u6` listed as fixed versus `2.41-12+deb13u5` in the image, plus Perl `CVE-2026-148636` with no fixed version listed.
4. Re-ran Trivy configuration analysis. Seven High `DS-0002` findings remain in the Dockerfiles listed in the final report. They were not suppressed; runtime identity and entrypoint requirements need per-image remediation.
5. Added `deploy/bin/compose-security-summary.py` to report resolved Compose and selected runtime metadata without printing environment values. Python syntax validation passed. A value-suppression check verified that ten high-entropy values from local private environment files were absent from its output.
6. Compared effective Compose settings with active containers using sanitized fields. The active API, Redis, Rails, and Nginx containers still have default/root runtime user, writable root filesystem, and no `cap_drop`/`no-new-privileges` settings despite stricter settings in the current Compose source. API Ruby PID 1 and Redis PID 1 run as UID 0; Nginx master is UID 0 and workers UID 100. No active container was recreated.
7. The private-file permission check passed; `.env.local` is ignored and untracked. Compose environment injection remains visible to Docker administrators. A full Compose render was accidentally emitted in session output during inspection. No values were written to repository files. The affected local credentials must be rotated; rotation and service restarts were deferred because the data stack is active and changing the environment file alone would break access. See [the secret storage/rotation runbook](SECRET_STORAGE_AND_ROTATION_2026-12-15.md).

### Remaining gates

- Reconcile Scout/Trivy results for the exact PostgreSQL image digest.
- Build/runtime-check rootless edge and Redis images, then plan a coordinated recreation so declared hardening is actually applied.
- Rotate affected local credentials during a maintenance window; migrate consumers to mounted secret files or a managed secret store before claiming runtime secrets are hidden from Docker inspection.
- Resolve the seven Trivy `DS-0002` findings or document evidence-based, scoped exceptions.
- Do not deploy production until the existing PostgreSQL/MinIO restore and release gates pass.


## 2026-12-15 — source SAST follow-up по API, Rails, Excel и scheduler

1. Запустил Brakeman 8.0.6 на Rails 8.1.4.1: 62 контроллера, 103 шаблона, 0 предупреждений. Первый запуск через rbenv shim не стартовал, потому что checkout требует Ruby 3.4.7, которого нет; повторил установленным Ruby 3.4.2. Скан завершился успешно.
2. Semgrep 1.188.0 (`p/security-audit`, `p/owasp-top-ten`, 392 правила) просмотрел 1 767 tracked files. Исходные 87 совпадений включали 45 изменяемых GitHub Action refs, 2 сигнала стандартного XML парсера, 1 динамический SQL сигнал и policy/taint сигналы. После исправлений повторный scan: 39 совпадений; три YAML parse errors, 13 игнорируемых и 4 крупных файла остаются ограничениями.
3. Закрепил найденные action refs в infrastructure, API, Excel и Rails workflows на проверенных upstream commit SHA; версии оставлены как YAML комментарии. Все четыре изменённых workflow успешно разобраны Ruby YAML parser. Пиннинг уменьшает риск подмены action при передвижении tag refs, но не заменяет ревью самого action.
4. Заменил стандартный `xml.etree.ElementTree` в API sanitizer на `defusedxml.ElementTree` с `forbid_dtd`, `forbid_entities`, `forbid_external`; добавил закреплённый `defusedxml==0.7.1` в runtime Python venv Dockerfile. Python compile прошёл. API Docker image не собирался, включение пакета в образ CI пока не подтвердила.
5. Переписал динамический MAX(primary key) запрос Excel processor на SQLAlchemy Core `select(func.max(table.c[pk_column]))`; идентификаторы берутся из SQLAlchemy table metadata и не конкатенируются с SQL текстом.
6. Вручную классифицировал остаток: внутренние Rails named route redirects (28), Dependabot cooldown policy suggestions (8), внутренний Flask bind `0.0.0.0`, API Dockerfile с финальным `USER 65532:65532`, и API `Sequel.lit` с bind placeholder. Подтверждённого exploit не установлено; детали в FINAL_SECURITY_REPORT. Исходные Semgrep JSON содержат source snippets и лежат только в `/tmp`, в Git не добавлялись.
7. Изменения закоммичены и отправлены в четыре соответствующие ветки: infrastructure `0c1e7e2`, API `3edf332`, Excel `3eb10d9`, Rails `14480ef`. Получить Actions runs через доступный GitHub API connector не удалось: для каждого приватного репозитория вернулся HTTP 404. Локальные YAML/compile checks прошли, но GitHub CI статус остаётся неизвестен. Активные сервисы/контейнеры не менялись и не перезапускались.


## 2026-12-15 — ещё один Docker Scout и live runtime pass

1. Запустил `deploy/bin/compose-security-summary.py`; он вывел только имена чувствительных environment keys, не их значения. Повторный `deploy/bin/check-private-config.py` завершился `Private configuration permissions verified; values not printed.` Проверил Compose YAML: file-backed `secrets:` и `*_FILE` для действующего stack не настроены; credentials остаются environment variables.
2. Снял только безопасные поля `docker inspect` для активных контейнеров: user, read-only rootfs, capability drops, security options, published ports и Portainer mount destinations. API, API workers, Postgres, Redis, Excel, Rails, Nginx, ClamAV, MinIO и Scheduler сейчас имеют writable rootfs; у большинства отсутствует `cap_drop`/`no-new-privileges`. Ops console уже работает non-root/read-only. Эти container settings отличаются от текущего Compose source; контейнеры не трогал.
3. Trivy 0.69.0 `config` на текущем checkout повторно обнаружил семь High `DS-0002` (отсутствует explicit `USER`). Без проверки parent-image user, entrypoint и capabilities не стал автоматически добавлять `USER`: `deploy/edge` нужен root/capability для firewall/port 80, ClamAV выполняет привилегированную инициализацию, а остальные Dockerfiles являются alternate/legacy build paths. Frontend Dockerfile не изменял из-за пользовательских изменений checkout.
4. Docker Scout `v1.30.0` quickview и SARIF для Portainer 2.45.4 (active, image ID `18616fff…`): 0 Critical, 14 High, 13 unique CVE, 10 fixable package findings. Для локального 2.45.5 candidate (`5511b5ce…`): 0 Critical, 10 High, 9 unique CVE, 6 fixable package findings. Candidate убирает четыре уникальных High CVE, но default policies still fail на root-user и outdated-base. Оба SARIF добавлены в Scout evidence; active Portainer не менялся.
5. Подтвердил `portainer` RW Docker socket и host bindings `0.0.0.0:8000`, `0.0.0.0:9443`, `[::]:8000`, `[::]:9443`. Рекомендация: VPN/host firewall или bind на localhost с SSH tunnel; текущий host port mapping не менялся.
6. Повторный `docker scout quickview` для 1.06 GB API image индексировался больше пяти минут и заполнил `/tmp` до 95%; остановлен до исчерпания tmpfs, результата CVE нет. Скан не считается clean. Не повторять, пока не выделено достаточно временного пространства.
7. Ни секреты не ротировал, ни сервисы не перезапускал. Эти действия требуют coordinated maintenance/backup choice. Обновлены `FINAL_SECURITY_REPORT`, `CONTAINER_SECURITY_AUDIT`, `SECRET_STORAGE_AND_ROTATION` и evidence README; commits/push для этого follow-up ещё не выполнены.


## 2026-12-15 — file-secret reader compatibility

1. Добавил Ruby reader в API и Rails bootstrap до чтения Hanami/Rails settings; Python reader добавлен в Excel settings и MinIO initializer. Поддерживаемые `*_FILE` значения override legacy env keys, пути проверяются как absolute, non-symlink regular files; проверяются mode write bits, размер, пустое содержимое, UTF-8 и NUL.
2. Ruby `-c` прошёл для четырёх изменённых Ruby files; Python AST syntax parse прошёл для трёх Python files; `git diff --check` прошёл во всех четырёх репозиториях. Semgrep 1.188.0 `p/security-audit` на семи изменённых файлах (95 rules) нашёл 0 findings.
3. Не запускал application tests/builds в этом проходе. Compose file-secrets overlay, проверка private-config и provisioning/migration script добавлены позднее, но миграция **не запускалась**. `.env.local`, активные environment variables и контейнеры не изменялись; raw environment secrets по-прежнему используются активным stack.
4. Source и отчёты закоммичены и запушены: API `665adde`, Rails `64183c3`, Excel processor `8e1b2fa`, infrastructure `39739f4`. Чтение Actions runs для четырёх новых commits вернуло HTTP 404; GitHub CI результат неизвестен, это не подтверждение прохождения сборок.

## 2026-12-15 — повторный аудит инфраструктурных микросервисов

1. Повторно запущен Trivy 0.69.0 config scan по текущему checkout. После удаления четырёх неиспользуемых Dockerfile и добавления непривилегированных пользователей в ClamAV/edge остался один High `DS-0002`: `apps/frontend/Dockerfile`. Этот файл находится в отдельном checkout с пользовательскими незакоммиченными изменениями, поэтому не менялся.
2. Semgrep `p/security-audit` завершился с кодом 0 и без parse errors для `apps/` и `deploy/`. Найдено 17 warning-срабатываний, все в `deploy/edge/nginx.conf`: header redefinition (14), dynamic proxy host (2), missing internal (1). Ручной просмотр: защитные заголовки повторно заданы в error locations, а переменные upstream предварительно получают фиксированные service names (`ops_console:8090`; health probe также имеет фиксированный service). Не выявлено данных пользователя в upstream host или подтверждённого exploit; сигналы зафиксированы как false positive / policy review, а не как устранённые CVE.
3. Docker Scout CVE scan запущен для локального API candidate `local://milk-security-audit-api:trixie-weasyprint-ooxml-sanitizer-20261207` с фильтром High/Critical и ограничением 180 секунд. CLI не выдал отчёт; статус остаётся **unknown**, а не clean. Предыдущий API Scout scan уже упирался в ограничение временного хранилища. Все image CVE conclusions по API должны опираться на Trivy JSON для точного image digest либо на успешный CI scan.
4. `compose.sh config --quiet`, `check-private-config.py`, Python AST syntax, `sh -n`, `ruby -c` для API reader/ops console и `git diff --check` прошли. Во время первой проверки обнаружен бесконечный цикл в новом permission checker (родительский каталог не продвигался); цикл исправлен, зависший только read-only процесс остановлен, после исправления checker завершился с кодом 0. Rails Ruby 3.4.7 отсутствует в локальном rbenv; Rails syntax/runtime не подтверждались этим проходом. Unit/integration tests и image builds не запускались.
5. Усилен Compose runtime: edge слушает 8080 внутри контейнера при сохранении host port 80, firewall helper использует internal 8080; edge и ClamAV работают с ограниченными privileges/read-only FS. В Dockerfile для edge добавлен UID 100:101, ClamAV — `clamav:clamav`; helper firewall запускается root только как одноразовый NET_ADMIN installer. Изменения в живой stack не применялись.
6. Добавлены opt-in Compose file-secrets overlay и `migrate-env-secrets.py`; API/Rails/Excel/MinIO readers и checker уже есть в соответствующих исходниках. Миграция секретов не запускалась: проверено только разрешение Compose config, которое даёт пустые raw secret env значения для overlay. До отдельного rollout активные сервисы всё ещё получают секреты через environment и доступны Docker administrators.
7. После проверок изменения закоммичены локально отдельными commits в infrastructure и API. Push отложен: push в `codex/react-admin-redesign` при `AUTO_DEPLOY=true` запускает image publish и deploy job; состояние этой переменной неизвестно, а проверенная процедура PostgreSQL/MinIO restore не выполнена. Не запускал текущий production workflow без явного решения оператора о backup/deploy gate.

## 2026-12-15 — runtime, Docker Scout and fail-closed package refresh

1. Перепроверил активные локальные контейнеры через `compose-security-summary.py`; он не печатает environment values. Excel работает non-root UID 1000, но rootfs был writable; Silo/MinIO работал с UID 0, writable rootfs и без capability/security-option restrictions. Обновил Compose source: Excel получил read-only rootfs и отдельный 512 MB `/tmp` tmpfs под UID/GID 1000, Silo — read-only rootfs, 128 MB `/tmp`, `cap_drop: ALL` и `no-new-privileges`. Silo UID не менял из-за root-owned существующего object-data volume. Живые контейнеры не пересоздавались.
2. Docker Scout текущих local image digests: active ClamAV — 3 entries / 3 unique High (`CVE-2026-136270`, `CVE-2026-148636`, `CVE-2026-84243`); scheduler — 5/3; Rails — 5/3; Excel — 3/3. Redis, PostgreSQL, Silo и активный edge — 0 High/Critical. Portainer 2.45.4 — 14 entries / 13 unique High; его Docker socket mount RW и ports 8000/9443 привязаны к all host interfaces. Scout API scan завершился timeout на 180 сек; статус unknown.
3. Пересобранные local Scheduler и ClamAV кандидаты получили glibc `2.41-12+deb13u6`; повторный Scout scan оставил только High `CVE-2026-148636` в Debian Perl `5.40.1-6+deb13u1`, без fixed version. На Excel candidate до этой правки Scout показал 12 unique High/Critical: сборка продолжила работу со старым APT index после недоступности HTTP mirror. Изменил Debian-based Dockerfiles: очистка старых lists, `APT::Update::Error-Mode=any`, retries и HTTPS mirrors.
4. Проверил fail-closed поведение: повторная Scheduler сборка остановилась на недоступном mirror, не собрав image на stale package index. Docker BuildKit не имеет исходящего доступа к Debian mirror (включая HTTPS и `--network=host`), поэтому актуальные Excel/Rails/API/ClamAV/MinioInit images из этой версии source пересобрать локально нельзя; CI runner должен выполнить эту работу, затем снова нужен Scout. Excel image от pre-fix build не является release candidate.
5. Усилил `migrate-env-secrets.py`: staging directory остаётся root-only до записи полного manifest, затем публикуется атомарным rename; при ошибке staging очищается. Migration не запускалась, локальные env-файлы и running services не менялись.
6. Повторил Trivy 0.69.0 config: одна High `DS-0002` в `apps/frontend/Dockerfile`, чужую незакоммиченную frontend checkout не трогал. Semgrep `p/security-audit` на `/apps` и `/deploy`: 17 Nginx warning findings, zero parse errors; ручной triage не установил подтверждённого exploit. `docker compose config --quiet`, Python AST, shell/Ruby syntax и `git diff --check` прошли. Tests не запускались.
# CI/CD and university handoff update

- Added `docs/UNIVERSITY_GITHUB_ACTIONS_DEPLOYMENT_GUIDE.md` with the four repositories/workflows, GitHub Actions variables and secrets, Docker Hub/SonarQube setup, SSH trust directions, server preparation, safe clean-repository import, and automatic deploy enablement procedure.
- Confirmed existing workflows include Brakeman, Importmap audit, RuboCop, app checks, Semgrep, Bandit, Bundler Audit, `pip-audit`, Gitleaks, Trivy configuration, Docker Scout, and optional SonarQube Quality Gate. Image push/deploy jobs are gated by `AUTO_DEPLOY` and successful checks.
- Static analysis is configured in the repositories; no new scanner workflow was needed in this documentation change. GitHub-hosted workflow status could not be confirmed through `gh` because the CLI is not installed in this environment. Querying private repository Actions via the connected GitHub API returned HTTP 404 in the prior audit turn; current post-push runs must be checked in each repository's Actions page or retried with authorized API access.
- Workspace cleanup removed only regenerated, ignored chart and security-report build directories (`.chart-data-*`, `.security_report_build`). Kept local environment files, backups, Docker release archives, ignored service state, research material, and the untracked `docs/НИР/` directory intact.
- No application tests, service restarts, server deploys, credential rotations, or private GitHub settings changes were performed by this doc-only update.

## 2026-12-15 — Trivy result for API microservice image

- Trivy 0.69.0 completed a scan of local `milk-security-audit/table-api:security-audit-20261215`, digest `sha256:603727f144e5561a3d0bc72e350a972efcb6666551f029a4e15f7c30d15b1362`.
- Saved JSON reports 143 Debian-package HIGH/CRITICAL records: 1 Critical, 142 High, 56 unique CVEs. Critical is `CVE-2026-6653` in `libxml2 2.12.7+dfsg+really2.9.14-2.1+deb13u3`. Trivy provided no fixed version; Debian lists Trixie as `no-dsa` / postponed (minor issue), with the fixed version only in unstable ([tracker](https://security-tracker.debian.org/tracker/CVE-2026-6653)). Trivy provided no fixed version for any of these records. This does not by itself establish that every vulnerable path is reachable.
- Dockerfile package refresh now fails closed when fresh Debian indexes are unavailable. The local Docker builder cannot reach Debian mirrors, so the updated API image was not rebuilt; source remediation is not confirmed and this image must not be presented as fixed.
- Docker Scout remains incomplete for API. Trivy's successful package scan is separate evidence and supersedes the earlier broad “API status unknown” note for this exact digest only. Other API digests remain distinct.
- Evidence JSON: `/var/tmp/trivy-milk-security-audit_table-api_security-audit-20261215.json`.

## Fresh Docker CVE and secret-migration audit — 2026-12-15

1. Updated the local Trivy scanner from 0.69.0 to 0.77.0 after its own version notice showed the older policy engine skipped modules requiring 0.72.0+. The refreshed config scan still reports one High `DS-0002` in the separate frontend checkout. Fresh API scan of the active image digest returned 153 Debian package records / 60 unique CVEs: 1 Critical, 152 High; four package entries have known fixes across three CVEs (glibc u6, libdbus `1.16.6-0+deb13u1`, setuptools `78.1.1`). `CVE-2026-6653` remains in Trixie libxml2 and Debian records it as postponed/no-DSA minor.
2. Docker Scout v1.30.0 fresh scans of active Scheduler, Rails, Excel, ClamAV and Portainer images confirm the current local findings. The first four share CVEs `CVE-2026-136270`, `CVE-2026-148636`, `CVE-2026-84243`; Portainer has 13 unique High CVEs. No active image was replaced.
3. Direct runtime metadata inspection of all 15 running containers found 14 without read-only rootfs, capability drop, or no-new-privileges; only ops console has these protections. Compose configuration already requests stricter settings, so the discrepancy is due to containers created before those changes. No service was restarted.
4. Bandit B103 identified that `0751` allowed other host users to traverse the secret directory. Tightened it to `0711` (path traversal without directory listing) and updated the permission checker and deployment guide. Migration code now requires a dedicated empty host group, rejects control characters and oversize secret values, preserves file owner on replacement/rollback, verifies root-only rollback files, and removes generated compose.env if a failed migration created it. Targeted Bandit High/Medium and Semgrep scans report zero findings; Semgrep had zero scan errors.
5. Secret migration and rotation were not run. The active Compose environment remains environment-variable based and can still be inspected by Docker administrators. No application tests ran; config parsing, Python AST, and diff whitespace checks passed.

## GitHub Actions / new-owner handoff — 2026-12-15

- Added `docs/security/GITHUB_ACTIONS_CI_CD_SERVER_SETUP_2026-12-15.md`, a step-by-step guide for the four repositories, security tools, SonarQube, Docker Hub, clean university-owned repository imports, Actions secrets/variables, two-way SSH trust, server setup, backup gates, branch protection, and push-to-deploy.
- Verified the existing repository workflows already wire Brakeman (Rails), Bundler Audit (API), Bandit and pip-audit (Python), Semgrep, Gitleaks, Trivy configuration analysis, Docker Scout image gates, and optional SonarQube Quality Gates. Deployment remains gated by successful checks and `AUTO_DEPLOY=true`; pull requests do not deploy.
- The API Dockerfile built locally after proxy forwarding, producing candidate digest `sha256:89b12b23b0476f9ad08c0a54f4a66c58456a40c4d6ec4adea01cf96a2d512c43`. Trivy 0.77.0 reported 56 unique HIGH/CRITICAL CVEs: 1 Critical and 55 High, with no fixed versions reported in that JSON. Critical is `CVE-2026-6653` in `libxml2-16 2.15.4+dfsg-1+b1`. Docker Scout's first candidate scan failed while staging the 1.07 GB image because `/tmp` ran out of space; a retry using `/var/tmp` timed out after 180 seconds. This local image was not pushed or run.
- Pushed infrastructure commits through `b8ef2cc0d77e14f0cea5f525ef64bb0f45255fc9` to `codex/security-cicd-20261215`. This branch is outside the production-deploy ref allowlist. GitHub's authenticated Actions endpoint returns HTTP 404 for this private repository from the available connector, so workflow status is unknown and is not reported as passing. `gh` is not installed. Push/deploy credentials and the GitHub `AUTO_DEPLOY` variable are not inspectable from this workspace.
- Local workspace cleanup is limited to generated, ignored scan scratch artifacts. User-owned research files, backups, environment files, Docker state, databases, and untracked `docs/НИР/` are retained.

## Secret exposure and Docker Scout follow-up — 2026-12-15

- A no-values `docker inspect` compared runtime environment key names with the current Compose config. Multiple unrelated running services, including Postgres, Redis, and MinIO, contain sensitive environment keys that current Compose does not assign to those services. Container labels show the same workspace config paths, so the live containers retain configuration from an older revision. This is a confirmed secret-exposure finding; no credentials were printed, rotated, or changed.
- Updated `deploy/bin/compose-security-summary.py` to report unexpected sensitive runtime environment key names against the Compose service definition, with values suppressed. Python syntax validation, execution against the live stack, and Semgrep `p/security-audit` (79 rules) completed successfully; the helper scan returned zero findings. It identified unexpected sensitive keys in active services without printing values. Container recreation is intentionally deferred; host group setup and an approved maintenance window remain outstanding.
- Docker Scout's Debian-only API candidate scan first failed while staging the local 1.07 GB image because the `/tmp` tmpfs had 632 MiB free. A retry using `TMPDIR=/var/tmp` remained in indexing for over three minutes without producing SARIF; it was stopped. Scout status remains unknown. Trivy is the completed candidate package scan; do not mark the Scout gate passed. Retry on a CI runner with adequate temporary storage and registry advisory access.

## Runtime security deployment gate — 2026-12-15

- Expanded `compose-security-summary.py` to load the `operations` profile, check runtime hardening and user identity against Compose, detect added capabilities and unexpected sensitive environment keys, and fail via `--check-runtime`. Values remain suppressed.
- Updated `deploy/bin/deploy.sh` to refresh `ops_console` only when it was already active and to run the strict check after service rollout and health checks. This avoids starting an optional console while ensuring an active one is not left on stale configuration.
- Python syntax, shell syntax, Compose config parsing, and Semgrep `p/security-audit` (79 applicable rules across the helper and deployment shell script) passed. The live stack's strict check returned nonzero as expected and enumerated stale runtime hardening/environment drift; no service was changed.
- Docker Scout's full and Debian-only API candidate scans both failed while downloading the Java advisory database from GHCR with `PROTOCOL_ERROR`; neither produced SARIF. GitHub Actions status remains inaccessible from the connected repository API (404), so local/remote workflow completion is unverified.
- The only temporary files removed were four abandoned `/tmp/stereoscope-*` directories left by completed Docker Scout attempts (about 2.8 GiB); no application, database, backup, environment, or container data was removed. `/tmp` returned to 55% use before the retry.

## Full microservice SAST and runtime recheck — 2026-12-15

- Semgrep 1.188.0 `p/security-audit` scanned 1,814 tracked source files across API, Rails, Excel, scheduler, discovery, edge, and deployment scripts (161 rules; all parsed lines): 18 results. Triage: 14 Nginx header-inheritance warnings occur in the two internal error locations that explicitly set security headers; two dynamic proxy host signals use fixed `ops_console:8090` destinations with LAN checks; the missing-`internal` signal applies to the intentionally routable LAN-only `/ops/` path; the Flask `0.0.0.0` bind is container-internal with no host port. No attacker-controlled upstream or code exploit was confirmed. SARIF: `/var/tmp/semgrep-microservices-security-20261215.sarif`.
- Trivy 0.77.0 full workspace config scan found one High `DS-0002` in ignored `apps/frontend/Dockerfile`. The path is excluded by the root `.gitignore` (`apps/*`) and belongs to a nested Vite checkout, not the tracked infrastructure repo. A scoped tracked-infrastructure config scan returned zero High/Critical results. The nested checkout was not modified.
- Runtime `nginx -T` shows the live edge config is stale: `/_unavailable` lacks `Referrer-Policy` and `Permissions-Policy`; `/_limited` has only `Retry-After`, so it does not inherit the server security headers. The tracked source repeats headers in both error locations, but the active edge image is `sha256:0b4e37ffb8c4aa6073a22f6aa42485567ffffc02914b0fc83f995f0a45f10e6f`, not current Compose's `remediated-v6`. No service was restarted.
- Sensitive environment values were compared against command arguments in API, Redis, Rails, edge, and ops containers without printing them; none appeared in those arguments. They remain in Docker `Config.Env`, visible to Docker administrators.
- `sudo -n groupadd --system --gid 60000 milk-secrets` failed because interactive sudo authentication is required. No group, secret file, rollback copy, or env file was changed. API Docker Scout has not yet produced a completed result: the full scan failed downloading Java DB from GHCR; a Debian-only retry is in progress.

## Scheduler Scout VEX follow-up — 2026-12-15

- Docker Scout v1.30.0 completed for the scheduler candidate: 132 packages, 30 vulnerability entries (1 High, 1 Medium, 28 Low). The High item is `CVE-2026-148636` in Debian `perl-base`; Debian Trixie has no fixed package version recorded and marks it a minor/no-DSA issue. The vulnerable `CPAN::Meta::YAML` module is absent from the image, and this scheduler's request parser uses Python JSON.
- Added `deploy/bin/create-perl-vex.py` to check the actual image's Perl `@INC` module paths and generate OpenVEX only when the vulnerable module is absent. The statement is scoped to the exact image digest and inspected Debian Perl package version. Docker Scout loaded it; resulting SARIF retained 29 findings (1 Medium, 28 Low), suppressing the single High source-package finding. This is not a claim that the package was patched or that another image is unaffected.
- The CI workflow runs this check after building each scanned image and passes the VEX location and author to the pinned Docker Scout action. The VEX file is included in the uploaded scan artifact. API candidate Scout remains unknown after both full and Debian-only scans failed fetching GHCR's Java advisory database.
- Python byte-compilation, shell syntax, Compose configuration parsing, YAML parsing, `git diff --check`, and targeted Semgrep passed. `actionlint` is not installed. GitHub Actions status remains unknown: the connected GitHub integration returns HTTP 404 for this private repository workflow-runs request, so local checks do not establish a remote workflow pass.

## Extended CVE, configuration, and secret-storage review — 2026-12-15

- Docker Scout scanned the Compose-resolved scheduler, Rails web, Excel, ClamAV, MinIO initializer, PostgreSQL, Redis, edge, Silo, and the separate active Portainer image. The configured Debian Trixie scheduler/web/Excel/ClamAV images still contain glibc `CVE-2026-136270` and `CVE-2026-84243` (fixed version `2.41-12+deb13u6`) and Perl `CVE-2026-148636` (no fixed version). PostgreSQL, Redis, edge, and Silo scans reported zero Critical/High packages. The Compose-selected Debian Bookworm MinIO initializer reported 19 High findings in seven packages.
- Rebuilt a Scheduler candidate from the checked-in Dockerfile; APT retrieved current Trixie indexes and installed glibc `2.41-12+deb13u6`. Rebuilt the MinIO initializer from its checked-in Trixie Dockerfile; module verification and build succeeded. Raw Scout found only the Perl High advisory on the initializer candidate. The per-image module check confirmed the affected `CPAN::Meta::YAML` module is absent, and Scout loaded the author-matched, scoped VEX. Both candidates passed the Critical/High gate. Full SARIF retains 29 scheduler findings (1 Medium, 28 Low) and 35 MinIO initializer findings (1 Medium, 27 Low, 7 unspecified). Basic scheduler imports and initializer binary/syntax checks passed in read-only, network-isolated containers. Candidates remain local and were not deployed.
- Portainer 2.45.4 scan reported 14 High records / 13 unique CVEs. Live inspection confirmed read/write Docker socket access and host ports 8000/9443 bound on every interface. Do not expose this management plane publicly.
- Trivy 0.77.0 configuration scan found one High `DS-0002` in ignored/untracked `apps/frontend/Dockerfile`; it was left unchanged because it belongs to a separate local frontend checkout. Semgrep 1.188.0 scanned 129 tracked files/161 security rules: 17 Nginx findings remain, all previously triaged header-inheritance or fixed internal upstream/routable-management-location patterns. The earlier standard-library XML parsing warning in the local timetable PDF utility was fixed with `defusedxml==0.7.1` (hash-pinned in `tools/requirements.txt`) and DTD rejection; valid XML and DTD rejection tests pass.
- Runtime security check still fails: among 14 running Compose services it reported 58 runtime drift items; 13 containers lack read-only roots, dropped capabilities, and `no-new-privileges`; 8 runtime user settings differ; 11 contain extra sensitive environment key names. Values were suppressed and no containers were restarted.
- Gitleaks 8.30.1 scanned 1,297 commits (4 historical matches) and the tracked HEAD tree (6 matches). All were `generic-api-key` rule hits in release metadata/design/test-vector contexts; manual triage found no confirmed live credential. Env files are mode `0600` and generated directory mode `0700`, but the host secret group is absent and sudo is unavailable, so the file-secret migration remains inactive and Docker-inspect exposure remains unresolved. The checker now rejects group/other-writable `deploy/generated`; its three focused tests pass.
- Docker Scout API scan failed to initialize its Java DB because GHCR returned `PROTOCOL_ERROR`; it produced no result. Trivy 0.77 is now independently scanning the same local API image. GitHub Actions were not queried, in accordance with the user's instruction. No service deployment or restart was performed.

- Docker Scout policy on active Portainer 2.45.4 failed 3 of 7 checks (health score C/61%): root default user, 10 fixable High package vulnerabilities, and stale `portainer/base:latest` digest. Its live container also mounts `/var/run/docker.sock` read/write and binds 8000/9443 to all interfaces.
- Docker Scout policy on the local MinIO initializer candidate passed 5 of 7 checks (B/78%) but flags copyleft packages in its Debian layer and a missing SPDX SBOM attestation. This is separate from the CVE gate: Scout reports no Critical/High after the scoped VEX, and the full SARIF still has 35 lower/unspecified findings.


## Latest follow-up

Trivy 0.77.0 completed a refreshed scan of the active local API image: 153 package/CVE records, 60 unique CVEs, including 1 Critical (`CVE-2026-6653` in `libxml2`) and 152 High. Docker Scout could not complete the API scan because downloading its Java database failed. The API image is not release-cleared. No GitHub Actions connection, query, dispatch or workflow status check was attempted, per the user's instruction. No containers were restarted and no production system was modified.

The local source changes in this follow-up are: reject a group/other-writable `deploy/generated` parent in the private configuration checker; parse `pdftotext` XML with `defusedxml` and reject DTD/entity declarations; add focused regression tests. Secret migration remains unapplied because the dedicated host group is absent and the session has no non-interactive sudo. See the container and secret-storage reports for evidence and constraints.

### Fresh local scanner results and runtime check

- Semgrep 1.188.0: 202 tracked files, 161 security rules, 18 findings, no scanner errors. Seventeen findings are in Nginx error/fallback or fixed-upstream locations; one XML-parser finding is a false positive against a script that only emits XML. Evidence: `evidence/2026-12-15-followup/semgrep-security-audit.json.gz`.
- Trivy 0.77.0 config: 13 targets, one High `DS-0002` in the untracked `apps/frontend/Dockerfile`; no current tracked deployment config finding at High/Critical. Evidence: `evidence/2026-12-15-followup/trivy-config.json.gz`.
- Docker Scout 1.30.0 Portainer CE 2.45.4: 14 SARIF records / 13 unique High CVEs; 10 vulnerable packages, all 10 High findings fixable in the policy report. Unique IDs: `CVE-2024-33662`, `CVE-2025-15558`, `CVE-2026-116591`, `CVE-2026-17106`, `CVE-2026-33747`, `CVE-2026-33748`, `CVE-2026-34040`, `CVE-2026-41567`, `CVE-2026-42306`, `CVE-2026-78661`, `CVE-2026-85280`, `CVE-2026-95837`, `CVE-2026-95839`. Portainer 2.45.5 has nine unique High CVEs and its policy fails at 4/7 (root, 6 fixable Highs, stale base); no image was deployed.
- Docker Scout API scan failed during image indexing while downloading its Java database (`GHCR PROTOCOL_ERROR`). Independent Trivy scan of the active local API image completed with 153 package/CVE records, 60 unique CVEs (1 Critical, 152 High). Evidence: `evidence/2026-12-15-followup/trivy-active-api.json.gz`.
- The runtime security gate still fails: 13 of 14 Compose services have stale runtime hardening and 11 retain unexpected sensitive environment key names; values remain suppressed. Only `ops_console` currently has the expected read-only root, dropped caps and `no-new-privileges` settings.
- Secret migration source now prevents checkout-user replacement of `deploy/generated/secrets`: root-owned parent `0755`; secret child root:`milk-secrets` `0711`; secret files `0440`. Seven focused unit tests pass. The running environment is unchanged and still uses secret environment variables.


### Nested repository secret scans and permission verification

- Gitleaks history scans: API (149 commits), Rails web (699), and frontend (65) were clean. Excel's single generic-key match was a false positive on public image/tag metadata. The API tracks `.env.test`; no secret was detected, but replace it with a sample file before repository transfer unless required for tests. Root repository history/tree generic-key matches were triaged as public revision/image metadata and a crypto test vector; no confirmed live credential was found.
- Permission verification after hardening: 29,813 regular files and 3,004 directories under `apps/` have zero group/other-writable entries. Five local `.git` directories are `0700`, indexes `0600`. A later Git operation under the permissive shell umask may broaden index mode; reapply the local restriction if needed.
- The only `0777` paths from an earlier filesystem enumeration were symlinks, whose mode bits do not provide access control on Linux. No file contents or running services were changed by permission hardening.


### Secret-overlay enforcement and fresh scanner recheck — 2026-12-15

- Strengthened `deploy/bin/migrate-env-secrets.py`: before accepting a migration, it now validates the fully resolved Compose model against the exact secret manifest and per-service allowlist. It rejects missing/excess mounts, wrong source paths, missing or extra `*_FILE` mappings, secret mounts on unrelated services, and unmounted secret file references in commands/healthchecks. This prevents a migration from removing credentials from env files while leaving a service unable to read its secret or granting workloads excess secret access.
- The real `--profile operations` Compose model passed that validator: 15 services and 13 file-secret definitions. The check found no nonempty raw credential values in the resolved service environments. This is a non-mutating source/overlay check; the host migration marker is still absent, the secret directory is not present, and the dedicated host group is absent. Runtime containers were not changed.
- Regression tests cover complete least-privilege mounts, a missing mount, a bad file mapping, unexpected service mounts, and a missing Redis secret-file consumer. Eight focused tests pass; Python compilation and the private-config permission checker pass. Semgrep 1.188.0 scanned the three deployment security helpers with 79 rules, zero findings, and zero scan errors. Evidence: `evidence/2026-12-15-followup/semgrep-secret-overlay.json.gz` and `current-security-followup.json`.
- Fresh Docker Scout on Portainer CE 2.45.4 reports 14 High vulnerability records across 10 packages, representing 13 unique CVEs. This confirms the existing Portainer image remains uncleared. The active API-candidate Scout scan again failed while fetching `trivy-java-db` from GHCR (`PROTOCOL_ERROR`); its status is unknown. The independent Trivy candidate evidence still reports 56 unique High/Critical CVEs, including one Critical.
- A current runtime comparison still fails with 58 hardening/environment drift findings across 14 running Compose services. Portainer remains root-run, has a writable root filesystem and Docker socket, and publishes 8000/9443 on all host interfaces. No GitHub Actions request was made, and no container was restarted.


### External-container security coverage — 2026-12-15

The strict runtime summary now inspects running containers outside the target Compose project without retrieving environment values. It flags read-write Docker socket mounts in both Compose-managed and unmanaged containers, Portainer root/writable-root/capability/no-new-privileges settings, public Portainer management ports, and public exposure of common database/control-plane ports in unmanaged containers. Unit tests cover Portainer, project exclusions, loopback binding, and a public Redis port.

The live strict check now reports 65 findings: 58 existing Compose/runtime drift findings plus 7 Portainer findings. Portainer has a read-write Docker socket, runs as root with writable rootfs, does not drop capabilities or enable no-new-privileges, and exposes ports 8000 and 9443 on all interfaces. Docker Scout recommendations returned no tag recommendations for 2.45.4. No containers were changed.

Semgrep 1.188.0 scanned the updated security helpers with 79 rules: zero findings and zero scan errors; 12 focused tests pass. Docker Scout's API candidate scan remains incomplete due GHCR Java DB `PROTOCOL_ERROR`. Evidence is in `evidence/2026-12-15-followup/semgrep-deploy-security.json.gz` and `current-security-followup.json`.

## Semgrep baseline-gate control — 2026-12-16

- Latest full cross-service Semgrep 1.188.0 `p/security-audit` scan: 17 findings, zero scan errors; all are in `deploy/edge/nginx.conf` (14 error-location header-inheritance signals, two fixed `ops_console:8090` proxy-host signals, and one `/ops/` internal-location signal). No broad ignore or rule suppression was added. Compressed SARIF and per-checkout source revisions are recorded in `evidence/2026-12-15-final-followup/README.md` and `semgrep-control-20261216.sarif.json.gz`.
- Updated each repository's Semgrep CI invocation to compare against the pull request base or prior push commit, with a default-branch merge-base fallback and full checkout history. This keeps existing reviewed findings visible in full-scan evidence while failing on newly introduced findings.
- Local validation: actionlint 1.7.12 and PyYAML parsed all four workflows. A disposable Git clone tested Semgrep 1.188.0 baseline behavior: existing baseline findings were not reported as new; a committed temporary `eval()` probe produced one blocking finding and exit code 1. GitHub-hosted Actions were not run because the account is unavailable.
- This is the single control scan after the full static scan. Do not treat it as app build/test completion or release clearance. The unresolved high/critical image CVEs, local runtime drift and secret-storage migration, and unavailable hosted CI remain release blockers.

## Local runtime re-hardening and Docker Scout follow-up — 2026-12-15

- Recreated the local Compose services from the checked-in configuration. The first attempt identified and fixed four stale/incorrect settings: PostgreSQL now runs as the existing volume owner `999:999` with all capabilities dropped; API workers receive bounded writable `/app/tmp`; the local Excel selector uses the built Gunicorn candidate; and the edge selector uses a fresh image built from the current edge Dockerfile/config. Nginx temp/log and PID paths now match the selected image/config. No data volumes were removed. The full local stack is healthy; `127.0.0.1/readyz` returned HTTP 200 `ready`, Redis and API true.
- The runtime strict check now flags only the separate Portainer container; it retains RW Docker socket, root user, writable root filesystem, no capability drop/no-new-privileges, and public 8000/9443 bindings. Portainer was not modified. MinIO remains UID 0 against a root-owned volume, but runs with a read-only root filesystem, all capabilities dropped, and `no-new-privileges`.
- Docker Scout 1.30.0: fresh edge candidate and active Silo image returned zero High/Critical; active Portainer 2.45.4 returned 14 High records/13 unique CVEs; Excel Gunicorn candidate returned one High Perl advisory. The exact-digest VEX review for the absent `CPAN::Meta::YAML` module remains scoped to that finding; the package is not patched. Trivy 0.77.0 config scanned 13 targets and found one High `DS-0002` in the ignored legacy Vite `apps/frontend/Dockerfile`. SARIF/JSON evidence is in `evidence/2026-12-15-final-followup/`.
- Compose parsing, private-config permissions, and all 11 deployment security tests passed; the edge Docker build's Go tests passed. The runtime service images all report healthy. Docker Scout/Trivy did not clear Portainer or the remaining image debt.
- A second diagnostic accidentally rendered resolved Compose environment values in tool output. No values were committed or added to reports. Treat the affected local credentials as disclosed. `SECRET_STORAGE_AND_ROTATION_2026-12-15.md` records the required coordinated rotation. File-backed Compose secrets remain disabled because the host secret group and privileged setup are still unavailable. Hosted GitHub Actions were not run.


### Portainer candidate and release check — 2026-12-15

Docker Scout rescanned the local Portainer CE 2.45.5 candidate: 10 High vulnerability records across 7 packages, representing 9 unique CVEs. Compared with 2.45.4's 13 unique CVEs, this candidate removes four unique findings, but it still has High findings and does not pass the security gate. The registry returned `MANIFEST_UNKNOWN` for `portainer/portainer-ce:3.1.0`; no result is available for that tag. Scout's recommendation output had no base-image tag suggestions. The official Portainer release page lists 2.45.5 LTS, but the candidate was not deployed. Portainer's upgrade documentation recommends backing up its configuration before an update, so no in-place extension update was attempted. See [the official 2.45.5 LTS release](https://github.com/portainer/portainer/releases/tag/2.45.5) and [Portainer's Docker upgrade instructions](https://docs.portainer.io/start/upgrade/docker).


## Final local follow-up — 2026-12-15

- Replaced Excel's production Flask development-server command with pinned Gunicorn: one `gthread` worker, four threads, bounded timeouts, and one Redis consumer started after worker init. Candidate `milk-security-audit-excel:gunicorn-fix-20261215` built locally; isolated health smoke behaved as expected (503 without DB/Redis); Semgrep scan of 81 tracked Excel files returned zero findings. Docker Scout still reports one High Perl CVE with no fixed version. Candidate was not pushed or deployed.
- Latest infrastructure Semgrep: 18 findings, zero scanner errors (17 reviewed Nginx signals; one false positive in XML-writing code). Rails Brakeman: zero warnings. Trivy config: one High in the separate ignored Vite Dockerfile. API candidate Trivy: 56 unique High/Critical CVEs including one Critical; API Scout incomplete due GHCR Java DB `PROTOCOL_ERROR`.
- Strengthened private-config checks to recursively validate backup paths and reject symlinks or accessible backup contents. Five private-config tests, four runtime-summary tests, and two secret-migration tests pass. The live runtime state is unchanged.
- GitHub Actions and the user's current account were not accessed. No push, image publication, or container recreation occurred. Scanner evidence: `evidence/2026-12-15-final-followup/`.


## Latest candidate and CI audit — 2026-12-15

- Fixed Docker Scout VEX matching by switching tag-based product PURLs to the exact image digest after confirming Scout 1.30.0 ignored tag-scoped VEX for attested images. The new digest-scoped VEX passed its High/Critical gate for CI-style Excel and Scheduler candidate tags.
- Excel workflow now runs Trivy config, uploads Semgrep/Trivy/Scout SARIF, generates a digest-scoped VEX, and archives the VEX with Scout results. `actionlint` passed both Excel and infrastructure workflow files. The new Excel Dockerfile config scan had zero High/Critical findings.
- Rebuilt Rails and ClamAV candidates with glibc `2.41-12+deb13u6`. Trivy reports Rails 13 High and ClamAV 1 Critical + 19 High. Scout remains incomplete for Rails due GHCR Java DB `PROTOCOL_ERROR`; ClamAV has no completed Scout result. Neither candidate was pushed or deployed.
- Semgrep 1.188.0 on the five Python security helpers: 79 rules, zero findings/errors. Bandit High on the VEX helpers: zero findings. Eleven deployment security tests pass.
- Root-owned secret migration remains blocked by local privilege setup: `sudo -n id` requires interactive authentication. No secret files or active containers were changed. Evidence: `evidence/2026-12-15-final-followup/`.


## Latest Trivy cross-scanner follow-up — 2026-12-15

Trivy 0.77.0 with a refreshed DB reports High/Critical findings in API (56 unique CVEs, including Critical `CVE-2026-6653`), Rails (13), Excel (11), Scheduler (11), ClamAV (20, including Critical `CVE-2026-6653`), and the MinIO initializer (11). The local Redis and edge candidates had no High/Critical results. A PostgreSQL image candidate showed 139 unique CVEs, including 13 Critical, but was not rebuilt during this follow-up and is not the CI-built image. Complete per-image JSON is compressed under `evidence/2026-12-15-final-followup/trivy-latest-*.json.gz`.

Added a pinned Trivy 0.77.0 image gate before Docker Scout/publish across the four build pipelines. It fails on any High/Critical finding, uses the exact-image Perl VEX in the two applicable pipelines, uploads SARIF when enabled, and archives output. The current local images are therefore release blockers, even though the Perl exception correctly filters the one verified not-affected package/advisory pair.

The user clarified that the current personal GitHub account is banned from Actions. I did not access that account, run workflows, or push changes; setup is documented for a new university account. `actionlint` was unavailable in this continuation environment; validation of updated YAML remains pending. Local source/scan work continues independently of hosted-account setup.

## Final bounded validation — 2026-12-15

Added `image_vulnerability_gate` as a separate job in all four repositories so PRs and ordinary pushes compare newly built service images against the scoped Trivy package/CVE baselines even when `AUTO_DEPLOY` is false. Publication remains downstream of successful gates. Baselines are exact CVE/package/ecosystem entries with source/digest references, rationale, risk, remediation plan, and 2027-01-15 expiry. The comparator rejects new tuples, severity increases, malformed/expired exception policy, and malformed reports. Unit tests: 7 passed; replayed the nine captured candidate scans: all passed with no new/escalated tuples.

`actionlint` v1.7.12 passed all four final workflow files, and Ruby YAML parsing, diff checks, private-config validation, and Compose config validation passed. The PostgreSQL control image scan reduced findings from the prior Bullseye candidate's 139 unique IDs/13 unique Criticals to 35 unique IDs/one Critical (CVE-2026-6653; no fixed version in Trivy's database). A temporary isolated PostGIS/pgRouting extension smoke test passed. No running database volume was touched.

Current workspace validation limits: API RSpec could not connect to `127.0.0.1:5434`; earlier full API results included 81 failures of 368. Rails' pinned Ruby 3.4.7 is unavailable locally. Host Python does not have pytest; the previous isolated Excel candidate run recorded 139 passes. Semgrep/Bandit are unavailable in this continuation environment, so the new comparator received unit tests and manual review, but no fresh SAST run. Trivy image scans were completed and saved; hosted Actions were not run. Therefore the user's full completion criterion remains open.

The runtime checker remains failing due live container/Compose drift and Portainer's RW Docker socket/public management ports. Secret migration remains blocked by lack of noninteractive sudo. These are operational rollout blockers; no container restart, image publication, push, or deployment was performed.

## Final acceptance follow-up — 2026-12-16

This section records the final local state and supersedes earlier statements that Portainer was still running with public bindings. Production was not accessed.

The code/configuration and control-scan evidence in this section were reviewed from infrastructure commit `c0e3242` (full parent scan revision `f8e96f1d7ba04911360c855695638551c534caea`). A later documentation-only commit may update this report; it does not change scanned code.

- **Portainer:** Docker Scout CLI 1.30.0 scanned the pinned image `portainer/portainer-ce@sha256:18616fff2998f8ca0e8ebe7f028658ae1682859cf43f212f81a849c1093ad639`: 14 High records across 13 unique CVEs; 0 Critical. The service is stopped by default. `deploy/portainer-security.compose.yml` is an opt-in operations definition with read-only rootfs, dropped capabilities, `no-new-privileges:true`, bounded `/tmp`, and only `127.0.0.1:9443`; it retains the existing `portainer_data` volume and necessarily retains the RW Docker socket and root runtime. Old containers remain stopped for rollback. Portainer is not part of the application stack and should remain stopped until its image findings are resolved. It is not claimed as patched or clean. Raw final SARIF: `evidence/2026-12-16-final-control/scout-portainer-2454-control.sarif`.
- **Runtime:** application containers are healthy; `http://127.0.0.1/readyz` returned HTTP 200 with `ready`, Redis and API true. The project runtime security checker passes after Portainer was stopped. Compose parsing and private-config permission checks pass. No volumes were removed.
- **Configuration CI gate:** the full Trivy 0.77.0 config scan found one High `DS-0002` in the exact legacy path `apps/frontend/Dockerfile`. The active web app is Rails at `apps/schedule_web`. The root workflow now uploads unfiltered Trivy SARIF and runs `compare-trivy-config-baseline.py`; the baseline records the exact rule/path/severity/count, rationale, risk, owner, remediation, source commit and expiry. New findings, duplicates, severity escalation, malformed policy, or expired policy fail. This is a narrow explicit baseline, not a broad scanner exclusion. Six comparator tests and seven image-baseline tests pass, including replay of the saved full-scan SARIF. Trivy could not be rerun in this continuation because its executable is absent.
- **Local CI/config validation:** the changed workflow parses with Ruby Psych; both Portainer and app Compose configs parse; baseline replay passes; 13 deployment baseline tests, Python compilation and `git diff --check` pass. `actionlint` and Trivy executables are unavailable in this continuation. Prior 2026-12-16 evidence records actionlint 1.7.12 passing before this final root-workflow edit. GitHub-hosted Actions were not accessed because the current account is unavailable; the university account is not configured, so no hosted run is claimed.
- **SAST and image findings:** full scan evidence records tool versions and checked source revisions. Existing High/Critical debt remains in API, Rails, Excel, Scheduler, ClamAV, MinIO initializer, PostgreSQL and the stopped optional Portainer image. Per-image counts, CVE IDs where available, image references, scanner disagreements/timeouts and baseline expiry are recorded in `evidence/2026-12-15-final-followup/README.md`, per-image Trivy/SARIF artifacts and `CONTAINER_SECURITY_AUDIT_2026-12-15.md`. Excel's Perl advisory has a digest-specific VEX rationale because the vulnerable module is absent; the package itself is not fixed. API/registry scan failures are unknown results, not passes. No broad ignore rules were added.
- **Secrets:** file-backed secret mode remains inactive because host-root setup is unavailable; running Docker metadata can still contain credentials. The earlier accidental local diagnostic exposure remains an incident for those local credentials. Coordinated rotation and root-owned secret migration steps are in `SECRET_STORAGE_AND_ROTATION_2026-12-15.md`. Do not promote this local environment to shared/production use before rotation and secret migration.
- **Completion status:** the full scan and one control-scan loop are recorded, but the broader acceptance criteria remain open: all application build/test/lint suites have not passed (the earlier API report recorded 81 failures among 368 examples), Trivy and actionlint could not be rerun after the last workflow edit in this environment, hosted CI cannot run on the banned account, residual image findings remain, and secrets have not been rotated/migrated. No release clearance is claimed.

## Production secret-mode deployment guard — 2026-12-16

Since the previous audit pass, all four deployment workflows were changed to set `MILK_REQUIRE_FILE_SECRETS=1` remotely. `deploy.sh` and `deploy-image.sh` now invoke the private-config checker in strict mode before any image pulls or service changes. The checker fails unless the marker and complete root-owned secret tree are present. This prevents automated production rollout while the current host remains in legacy environment mode; it is not a substitute for the one-time root-owned migration or credential rotation. The updated Ruby YAML parser checks and 19 focused deployment/security tests passed. No deployment was triggered. `deploy-image.sh` was also marked executable (0755), matching its direct invocation from the workflows; this fixes a rollout failure that would otherwise occur after the preflight.

Local commits for this follow-up: infrastructure `895ade0` (secret gate and executable mode), API `ecb4a40`, Rails web `570d567`, and Excel processor `b9cbe84`. The earlier Portainer/config-baseline commits are infrastructure `c0e3242` and report-only `d9a51fa`. These commits have not been pushed; the existing Actions account is unavailable and the university remotes/account are not configured. Ruby Psych parsed all four deployment workflow files after the change; actionlint is not installed in this continuation environment.
