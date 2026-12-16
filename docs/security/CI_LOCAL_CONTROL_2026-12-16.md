# Локальный контроль исправлений CI — 16 декабря 2026

Этот документ фиксирует один цикл проверки после исправления блокеров PR. Все digest ниже принадлежат **только локально собранным образам** `bsut-ci-review-*`; публикация в Docker Hub, запуск GitHub Actions на новых коммитах и production deploy ими не подтверждаются. Отчёты JSON/SARIF сохранены локально в `/tmp/bsut-ci-evidence` и `/tmp/bsut-ci-review-*-scout.sarif`; перед публикацией артефактов нужно проверить их содержимое.

Версии: Docker Engine 29.10.2, Trivy 0.77.0 (`aquasec/trivy:0.77.0`, digest `sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36`), Docker Scout 1.30.0, actionlint 1.7.12. Все проверки выполнены 2026-12-16 UTC.

| Образ | Локальный digest | Trivy Critical/High, всего | Gate новых находок |
| --- | --- | ---: | --- |
| scheduler | `sha256:ceb117fed75668bd952c496f16aa488cb48a5c04b5a38c80e1d0d880aa6de8ab` | 49 | пройден |
| redis | `sha256:1c12123c676d6a5744c20ce4f46f7da23ab07a348049158cdad6894a14f959a5` | 0 | пройден |
| postgres | `sha256:2b1b9cf885efc708bf09ab1cd40c85bf8180498362fa9b78d8620cec3dd52b0b` | 97 | пройден |
| clamav-signatures | `sha256:58c43a63f14446b53bc62d784ce06e41b3a1db7ff3114210f12189b1156d0ecd` | 58 | пройден |
| minio-init | `sha256:7d4e7345821a93520e20220b993817e5f7993234d591818169324adb79cb0a93` | 49 | пройден |
| edge | `sha256:60a507810f4ee6c766499188ee586e658511ecb8dbaa2efa337e860ea7215155` | 0 | пройден |
| API | `sha256:7e9192738d832995c21e95854edaef6d6d802f9a98c01fac2d672a8926f9915b` | 156 | пройден |
| Rails frontend | `sha256:ebd60985a17d43614e110b00ca709f423e6cf33d138022f9abfd3347019e561a` | 52 | пройден |
| Excel processor | `sha256:283e6b300c315ec23397e74d506ac3864aca3724860c6ece0fe1f3875eebfd98` | 49 | пройден |

Число находок включает ранее принятые в baselines риски. Нулевая выдача не доказывает отсутствие уязвимостей. Все новые записи ограничены точной парой CVE/пакет, имеют владельца и дату пересмотра 2026-12-23, истекают 2027-01-15. Переоценка нужна немедленно, если появляется путь эксплуатации.

Исправлено: `CVE-2026-150246` в `login.defs` и `passwd` обновлением Debian; Go standard library CVE `97044`, `97047`, `97048`, `97049`, `97053` пересборкой edge, PostgreSQL/gosu и MinIO client на Go 1.27.5; `golang.org/x/net` обновлён до 0.64.0. Повторный Trivy не находит эти CVE в соответствующих образах. [Debian shadow](https://security-tracker.debian.org/tracker/CVE-2026-150246), [история релизов Go](https://go.dev/doc/devel/release).

Остаётся `CVE-2026-119586` в `libsqlite3-0 3.46.1-7+deb13u2`: Debian 13 ещё не содержит исправления. Уязвимая операция — `.recover` CLI с последующей передачей вывода в `sqlite3`; в проверенных runtime-образах команда `sqlite3` отсутствует. Риск, владелец и срок пересмотра записаны отдельно для каждого образа. [Debian SQLite](https://security-tracker.debian.org/tracker/CVE-2026-119586).

В API остаются `CVE-2026-151153` и `CVE-2026-151767` в `imagemagick-7-common` и `libmagickcore-7.q16-10` версии `8:7.1.1.43+dfsg1-1+deb13u15`. Upstream исправил FITS и MVG в 7.1.2-38, но Debian 13 пока не выпустил пакет. В runtime добавлен завершающий запрет модулей `{FITS,MVG}` в `policy.xml`; сборка проверяет XML и точное последнее правило. Остаточный риск и дата пересмотра отражены в API baseline. [FITS](https://security-tracker.debian.org/tracker/CVE-2026-151153), [MVG](https://security-tracker.debian.org/tracker/CVE-2026-151767), [политика ImageMagick](https://imagemagick.org/security-policy/).

Проверки: API `hanami db prepare` мигрировал временную PostgreSQL с pgRouting и выполнил seed; RSpec — 375 примеров, 0 ошибок, 1 pending. Scheduler — 11 тестов, 0 ошибок. Infrastructure — 12 unit tests, Python compileall и Trivy configuration baseline прошли. actionlint проверил все изменённые workflow; API gitleaks `--redact` не обнаружил утечек в текущем дереве. Предыдущие GitHub запуски подтверждали успешные тесты/lint/SAST frontend, Excel security и infrastructure Python SAST до этих коммитов; их результат для новых SHA остаётся непроверенным.

Docker Scout в PR запускается после Trivy gate даже при его отказе и пытается сохранить SARIF. PR runner не получает `production` secrets; проверка Scout пока необязательная, поскольку без Docker Hub входа Scout локально завершился ошибкой авторизации. Локальные результаты с авторизованным клиентом не подтверждают доступ GitHub Actions к secrets. При дальнейшей настройке Actions можно сделать Scout обязательным только после доказанного запуска и доступного отчёта.

`Required checks` по-прежнему требует успешных обязательных security/image jobs и учитывает их ошибку, отмену или пропуск. `AUTO_DEPLOY=false` остаётся условием на уровне шагов infrastructure deploy после загрузки environment variables. Публикация образов и deploy разделены; false не гарантирует отключения публикации после успешного `main`.

## Docker Scout: фактический локальный результат

Docker Scout 1.30.0 запускался отдельно. Для edge и Redis SARIF пуст; scheduler — 1 High, ClamAV — 4, MinIO initializer — 1, PostgreSQL — 15, Excel — 1. Для API и Rails frontend прямое сканирование образа не завершилось: загрузка Java DB с `ghcr.io/aquasecurity/trivy-java-db:1` оборвалась с `PROTOCOL_ERROR`. Повторное сканирование через SPDX SBOM, созданный Trivy из этих точных локальных образов, завершилось: API — 15 уникальных CVE (30 результатов), Rails frontend — 4 уникальные CVE (13 результатов). Сканирование SBOM не заменяет успешное прямое сканирование образа; это отдельное доказательство о найденных пакетах. Для PostgreSQL/ClamAV/MinIO/Excel Scout остаются High находки, включая `CVE-2026-148636` в Perl. Они не скрыты исключениями Scout и требуют отдельного решения перед выпуском. [Debian Perl](https://security-tracker.debian.org/tracker/CVE-2026-148636).

Часть находок Scout в PostgreSQL, ClamAV, Rails frontend и API относится к `krb5 1.21.3-5+deb13u2`: `CVE-2026-144713`, `CVE-2026-137717`, `CVE-2026-144714`. Debian 13 пока не имеет полного исправления. Описанные сценарии затрагивают KDC и Kerberos realm; нужно проверить реальные зависимости и отсутствие KDC/realm в каждом runtime, затем принять ограниченное решение или удалить пакет при сохранении совместимости. Ответственный: владельцы образов и security reviewer; пересмотр 2026-12-23. [Debian krb5](https://security-tracker.debian.org/tracker/CVE-2026-144713).

Пакеты `postgis`, `mariadb`, `expat`, `poppler` и другие в Scout SARIF имеют дополнительные High CVE, которых нет в блокирующем сравнении Trivy для новых находок. Их применимость и исправления в этом цикле не доказаны; они не объявлены ложными и не включены в новые исключения. Перед публикацией образов владелец должен сверить каждый результат с advisory поставщика и выполнить отдельный разбор. Ответственный: владельцы инфраструктурных образов и security reviewer; дата пересмотра 2026-12-23.

Новые коммиты находятся в локальных ветках. Доступная SSH-учётная запись получила отказ записи в `hxjensu/bsut_schedule_*`, а GitHub connector ранее вернул 403. Новые SHA ещё не отправлены, поэтому ожидание GitHub Actions, проверка registry digest и утверждение об опубликованных образах невозможны до появления доступа на запись. Не следует сливать PR только на основании локального результата.
