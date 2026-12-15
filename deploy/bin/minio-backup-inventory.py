#!/usr/bin/env python3
"""Record readable S3 object versions for an offline backup/restore comparison.

Run with the MinIO SDK installed, MINIO_ROOT_USER and MINIO_ROOT_PASSWORD set,
and MINIO_INVENTORY_ENDPOINT pointing to an isolated or local MinIO server.
The JSON output contains object names and must be protected like the backup.
"""
import hashlib
import json
import os
import sys

from minio import Minio


def main():
    client = Minio(
        os.environ.get("MINIO_INVENTORY_ENDPOINT", "127.0.0.1:9000"),
        access_key=os.environ["MINIO_ROOT_USER"],
        secret_key=os.environ["MINIO_ROOT_PASSWORD"],
        secure=os.environ.get("MINIO_INVENTORY_TLS", "false").lower() == "true",
    )
    inventory = []
    for bucket in sorted(client.list_buckets(), key=lambda item: item.name):
        versions = client.get_bucket_versioning(bucket.name)
        records = []
        for item in client.list_objects(bucket.name, recursive=True, include_version=True):
            record = {
                "key": item.object_name,
                "version_id": item.version_id,
                "delete_marker": bool(item.is_delete_marker),
                "is_latest": str(item.is_latest).lower() == "true",
            }
            if not item.is_delete_marker:
                response = client.get_object(bucket.name, item.object_name, version_id=item.version_id)
                digest, size = hashlib.sha256(), 0
                try:
                    for chunk in response.stream(1024 * 1024):
                        digest.update(chunk)
                        size += len(chunk)
                finally:
                    response.close()
                    response.release_conn()
                record.update(size=size, sha256=digest.hexdigest())
            records.append(record)
        records.sort(key=lambda item: (item["key"], item["version_id"] or "", item["delete_marker"]))
        inventory.append({"bucket": bucket.name, "versioning": versions.status, "objects": records})
    json.dump(inventory, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
