# Резервное копирование и восстановление PostgreSQL и MinIO

Актуально для сервера `100.113.87.60`, пользователя `bsutdeploy`, проекта `/home/bsutdeploy/bsut_schedule_infrastructure`. Команды требуют согласованного окна обслуживания: запись в приложение и MinIO нужно остановить. Пароли, backup archives и secrets никогда не выводите в чат, workflow logs или Git.

## Уже выполненная проверка — 19 декабря 2026

На сервере создан набор `/home/bsutdeploy/bsut_schedule_infrastructure/backups/automatic/server-20261219T182547Z`:

- `postgres.dump` — 7,724,244 байта; archive list содержит 627 записей.
- `postgres-globals.sql` — глобальные роли/привилегии, файл чувствительный.
- `minio-volume.tar` — 31,856,640 байт; 226 записей в tar archive.
- два MinIO root credential-файла; значения не печатались.
- `SHA256SUMS` — все 5/5 файлов проверены, повторная проверка 19.12.2026 также прошла.

PostgreSQL dump был восстановлен во временную базу на том же PostgreSQL instance: восстановлены и проверены 73 таблицы, затем временная база удалена. Активная production база не перезаписывалась. Архив MinIO и его состав проверены, но полное восстановление MinIO в отдельный работающий instance пока не репетировалось. Backup хранится на том же сервере и не является offsite-копией; перед обновлением с риском данных скопируйте его в отдельное зашифрованное хранилище и проверьте копию.

Проверка сохранённых файлов:

```bash
cd /home/bsutdeploy/bsut_schedule_infrastructure/backups/automatic/server-20261219T182547Z
sha256sum -c SHA256SUMS
```

Ожидается `OK` для каждого файла. Проверьте, что каталог имеет права `0700`, чувствительные файлы — `0600`, владелец — `bsutdeploy`. Никогда не делайте `cat` credential-файлов или `globals.sql`.

## Снять новый согласованный backup

### 1. Подготовить maintenance window

1. Запланируйте короткую недоступность и остановите приём новых запросов внешним proxy/maintenance page.
2. Войдите как `bsutdeploy` и убедитесь, что production checkout чистый и `.env.local` не будет перезаписан.
3. Проверьте место: `df -h /` и `docker system df`. Нужен запас на дамп, полный MinIO volume и временный файл. Не освобождайте место удалением volumes.
4. Получите Compose container IDs и имена volumes **до остановки сервисов**. Остановите Nginx и все процессы, которые могут писать в БД/MinIO: Rails, API, Excel processor, media sanitizer, API workers, scheduler и ops console, если включён. PostgreSQL, Redis и MinIO пока оставьте запущенными.
5. Остановите writers явной командой; если включён профиль operations — отдельно добавьте `ops_console`:

   ```bash
   ./deploy/bin/compose.sh stop nginx schedule_web api_geteway excel_processor media_sanitizer notice_export_worker schedule_generation_worker outbox_relay scheduler
   ./deploy/bin/compose.sh --profile operations stop ops_console
   ```

   Убедитесь, что перечисленные containers остановлены. PostgreSQL, Redis и MinIO должны оставаться запущенными до дампа и до шага snapshot MinIO.

Не используйте `compose down -v`, `docker volume prune`, `docker system prune --volumes` или `rm` для Docker volumes.

### 2. Подготовить закрытый каталог и снять PostgreSQL

Пример из checkout infrastructure:

```bash
cd /home/bsutdeploy/bsut_schedule_infrastructure
umask 077
backup_dir="$PWD/backups/automatic/server-$(date -u +%Y%m%dT%H%M%SZ)"
install -d -m 0700 "$backup_dir"
pg_id=$(./deploy/bin/compose.sh ps -q db)
minio_id=$(./deploy/bin/compose.sh ps -q minio)
test -n "$pg_id" && test -n "$minio_id"
pg_volume=$(docker inspect "$pg_id" --format '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Name}}{{end}}{{end}}')
minio_volume=$(docker inspect "$minio_id" --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}')
test -n "$pg_volume" && test -n "$minio_volume"
```

После остановки writer services:

```bash
docker exec "$pg_id" sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$backup_dir/postgres.dump"
docker exec "$pg_id" sh -c 'exec pg_dumpall -U "$POSTGRES_USER" --globals-only' > "$backup_dir/postgres-globals.sql"
test -s "$backup_dir/postgres.dump" && test -s "$backup_dir/postgres-globals.sql"
```

Проверьте dump командой `pg_restore --list`. PostgreSQL container работает с read-only root filesystem, поэтому не пытайтесь сохранять archive list внутрь контейнера. Используйте одноразовый client container из проверенного `POSTGRES_IMAGE`, подключив backup каталог read-only и передав путь `/backup/postgres.dump`; сохраняйте вывод `pg_restore --list` на host. Не публикуйте его, если в названиях объектов содержатся внутренние данные.

### 3. Снять MinIO и credentials

Узнайте, какие файлы подключены к MinIO как Docker secrets, не выводя их значения. На текущем сервере используются `/run/secrets/minio_root_user` и `/run/secrets/minio_root_password`; скопируйте файлы командой `docker cp` в backup каталог и немедленно установите права `0600`. Не печатайте их через `cat`.

Затем остановите только Compose service MinIO и сделайте файловый архив его фактического volume. Архивируйте read-only mount одноразовым доверенным Docker image с `tar`:

```bash
./deploy/bin/compose.sh stop minio
docker run --rm --network none \
  --mount "type=volume,src=$minio_volume,dst=/source,readonly" \
  --mount "type=bind,src=$backup_dir,dst=/backup" \
  --entrypoint tar hxjensu/bsut-schedule-api:sha-38e6a50d2f920d8bf820357c0c4ee14c67a3485f \
  -cf /backup/minio-volume.tar -C /source .
```

При необходимости исправьте владельца только созданного archive-файла, не volume. Проверьте архив (`tar -tf ...`), размер, права и что MinIO снова `healthy`. Запустите обратно все writers и Nginx; проверьте `/readyz`, Excel `/health` и HTTP root.

### 4. Контроль и копия вне сервера

```bash
cd "$backup_dir"
sha256sum postgres.dump postgres-globals.sql minio-volume.tar minio_root_user minio_root_password > SHA256SUMS
sha256sum -c SHA256SUMS
chmod 0600 postgres.dump postgres-globals.sql minio-volume.tar minio_root_user minio_root_password SHA256SUMS
chmod 0700 "$backup_dir"
```

Скопируйте всю папку в отдельное зашифрованное хранилище. После копирования повторно проверьте checksum на backup-хранилище. Держите ключ шифрования отдельно от архива. Зафиксируйте дату, SHA-256, image tags/digests и место копии без указания самих секретов. Backup на том же сервере не переживёт отказ его диска.

## Проверить восстановление PostgreSQL в отдельную временную БД

Текущая проверка была сделана во временной базе на том же серверном PostgreSQL instance. Это не заменяет отдельный staging instance, но подтверждает, что archive читается и таблицы восстанавливаются. Не указывайте имя production DB как target и не выполняйте `DROP DATABASE` для production.

Рекомендуемый drill:

1. Сверьте `sha256sum -c SHA256SUMS`.
2. Возьмите имя и owner исходной базы из защищённой конфигурации, не выводя password.
3. Создайте уникальную временную БД, например `restore_verify_YYYYMMDD_HHMMSS`, с владельцем, который может восстановить schema.
4. Через одноразовый PostgreSQL client container и существующий file secret запустите `pg_restore --exit-on-error --no-owner --dbname="$TEMP_DATABASE_URL" /backup/postgres.dump`. Если применяете `postgres-globals.sql`, сначала проверьте его содержимое локально и восстановите роли только в изолированном PostgreSQL instance: он содержит hashes ролей и не должен вслепую применяться к production.
5. Сверьте число таблиц и несколько критичных агрегатов без публикации персональных данных. Текущая проверка вернула 73 public tables.
6. Удалите только временную базу после успешной проверки и сохраните exit status/число объектов в локальном worklog без секретов.

Для наиболее надёжной репетиции используйте отдельный временный PostgreSQL instance с отдельным scratch volume и сетью, не подключая production volume. Обязательно используйте уникальное имя контейнера и volume.

## Проверить восстановление MinIO

Полный MinIO restore drill ещё не выполнен. Проведите его отдельно до того, как считать резервирование полностью проверенным:

1. Используйте временный MinIO/Silo instance и новый scratch volume.
2. Подключите archive только для чтения; распакуйте в scratch volume. Не подключайте production volume к drill.
3. Используйте временные credentials. Для зашифрованных данных подготовьте соответствующий KMS/master key отдельно; простой volume archive может быть недостаточен без ключа.
4. Запустите временный instance без публикации порта и проверьте buckets, object count/versioning и выборочные hashes из заранее сохранённого приватного inventory.
5. Удалите только временные container и volume после фиксации результатов. Production MinIO и его volume не останавливайте во время drill.

## Если восстановление нужно после инцидента

Сначала остановите rollout и writers, выясните точный момент последнего исправного backup и сохраните текущие volumes для расследования. Не восстанавливайте поверх production без подтверждённого решения владельца. Поднимите отдельную копию, восстановите данные, сверьте application/API совместимость и только после согласованного окна переключайте трафик. Если миграция необратима — планируйте восстановление backup, а не попытку запустить старую версию на изменённой schema.

После восстановления проверяйте API `/readyz`, Rails `/readyz`, Excel `/health`, Nginx configuration, MinIO объектные данные, вход в приложение и только затем включайте обычный трафик.
