#!/usr/bin/env python3
# migrate_storage_to_r2.py — copy all objects from Supabase instagram-media → R2
# Usage: python migrate_storage_to_r2.py [--dry-run] [--workers N]
#
# Env vars required:
#   SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY  (source)
#   R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET_NAME
#
# Reads DATABASE_URL to list storage_path values from instagram_media table.
# Falls back to Supabase Storage list API if database is unreachable.

import argparse
import asyncio
import logging
import os
import sys
from urllib.parse import quote

import boto3
import httpx

try:
    import asyncpg
    HAS_ASYNCPG = True
except ImportError:
    HAS_ASYNCPG = False

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("migrate")

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
R2_ACCOUNT_ID = os.environ["R2_ACCOUNT_ID"]
R2_ACCESS_KEY = os.environ["R2_ACCESS_KEY_ID"]
R2_SECRET = os.environ["R2_SECRET_ACCESS_KEY"]
R2_BUCKET = os.environ.get("R2_BUCKET_NAME", "flashpost-media")
SB_BUCKET = "instagram-media"

SB_HEADERS = {"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}"}


def _quoted_path(path: str) -> str:
    return "/".join(quote(p, safe="") for p in path.split("/"))


async def list_supabase_objects(client: httpx.AsyncClient) -> list[str]:
    """Return all object paths in the Supabase bucket via the Storage list API."""
    paths: list[str] = []
    limit = 1000
    offset = 0
    while True:
        resp = await client.post(
            f"{SUPABASE_URL}/storage/v1/object/list/{SB_BUCKET}",
            headers={**SB_HEADERS, "Content-Type": "application/json"},
            json={"limit": limit, "offset": offset, "prefix": "", "sortBy": {"column": "name", "order": "asc"}},
        )
        resp.raise_for_status()
        items = resp.json()
        if not items:
            break
        for item in items:
            if item.get("id"):  # real object, not a folder placeholder
                paths.append(item["name"])
        if len(items) < limit:
            break
        offset += limit
    return paths


async def list_supabase_objects_parallel(client: httpx.AsyncClient) -> list[str]:
    """List all objects: parallelize at each directory level for speed."""
    sem = asyncio.Semaphore(20)

    async def list_prefix(prefix: str) -> list[str]:
        paths: list[str] = []
        dirs: list[str] = []
        offset = 0
        while True:
            async with sem:
                resp = await client.post(
                    f"{SUPABASE_URL}/storage/v1/object/list/{SB_BUCKET}",
                    headers={**SB_HEADERS, "Content-Type": "application/json"},
                    json={"limit": 1000, "offset": offset, "prefix": prefix, "sortBy": {"column": "name", "order": "asc"}},
                )
                resp.raise_for_status()
            items = resp.json()
            if not items:
                break
            for item in items:
                name: str = item["name"]
                full = f"{prefix}{name}" if prefix else name
                if item.get("id"):
                    paths.append(full)
                else:
                    dirs.append(f"{full}/")
            if len(items) < 1000:
                break
            offset += 1000
        # recurse into subdirs in parallel
        if dirs:
            sub_results = await asyncio.gather(*[list_prefix(d) for d in dirs])
            for sub in sub_results:
                paths.extend(sub)
        return paths

    return await list_prefix("")


async def list_supabase_objects_recursive(client: httpx.AsyncClient, prefix: str = "") -> list[str]:
    """Recursively list all objects under a prefix (handles virtual directories)."""
    paths: list[str] = []
    limit = 1000
    offset = 0
    while True:
        resp = await client.post(
            f"{SUPABASE_URL}/storage/v1/object/list/{SB_BUCKET}",
            headers={**SB_HEADERS, "Content-Type": "application/json"},
            json={"limit": limit, "offset": offset, "prefix": prefix, "sortBy": {"column": "name", "order": "asc"}},
        )
        resp.raise_for_status()
        items = resp.json()
        if not items:
            break
        for item in items:
            name: str = item["name"]
            full_path = f"{prefix}{name}" if prefix else name
            if item.get("id"):
                paths.append(full_path)
            else:
                # Virtual directory — recurse
                sub = await list_supabase_objects_recursive(client, f"{full_path}/")
                paths.extend(sub)
        if len(items) < limit:
            break
        offset += limit
    return paths


async def list_paths_from_db(client: httpx.AsyncClient) -> list[str] | None:
    """Fast path: query instagram_media via PostgREST (HTTPS, no TCP port needed)."""
    try:
        paths: list[str] = []
        limit = 1000
        offset = 0
        while True:
            resp = await client.get(
                f"{SUPABASE_URL}/rest/v1/instagram_media",
                headers={**SB_HEADERS, "Accept": "application/json"},
                params={"select": "storage_path", "storage_path": "not.is.null", "limit": limit, "offset": offset},
            )
            resp.raise_for_status()
            rows = resp.json()
            if not rows:
                break
            paths.extend(r["storage_path"] for r in rows if r.get("storage_path"))
            if len(rows) < limit:
                break
            offset += limit
        log.info("Listed %d paths from PostgREST.", len(paths))
        return paths
    except Exception as exc:
        log.warning("PostgREST listing failed (%s), falling back to Storage API.", exc)
        return None


async def migrate(dry_run: bool, workers: int) -> None:
    r2 = boto3.client(
        "s3",
        endpoint_url=f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
        aws_access_key_id=R2_ACCESS_KEY,
        aws_secret_access_key=R2_SECRET,
        region_name="auto",
    )

    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
        log.info("Listing objects...")
        paths = await list_paths_from_db(client)
        if paths is None:
            log.info("Listing via parallel Storage API for bucket '%s'...", SB_BUCKET)
            paths = await list_supabase_objects_parallel(client)
        log.info("Found %d objects to migrate.", len(paths))

        if dry_run:
            for p in paths[:20]:
                log.info("  [dry-run] %s", p)
            if len(paths) > 20:
                log.info("  ... and %d more", len(paths) - 20)
            return

        sem = asyncio.Semaphore(workers)
        ok = failed = skipped = 0

        async def copy_one(path: str) -> None:
            nonlocal ok, failed, skipped
            async with sem:
                # Check if already in R2
                loop = asyncio.get_event_loop()
                try:
                    await loop.run_in_executor(None, lambda: r2.head_object(Bucket=R2_BUCKET, Key=path))
                    skipped += 1
                    return
                except Exception:
                    pass  # Not in R2 yet

                try:
                    # Download from Supabase
                    resp = await client.get(
                        f"{SUPABASE_URL}/storage/v1/object/{SB_BUCKET}/{_quoted_path(path)}",
                        headers=SB_HEADERS,
                    )
                    resp.raise_for_status()
                    content = resp.content
                    content_type = resp.headers.get("content-type", "application/octet-stream").split(";")[0]

                    # Upload to R2
                    import io
                    await loop.run_in_executor(
                        None,
                        lambda: r2.put_object(
                            Bucket=R2_BUCKET,
                            Key=path,
                            Body=io.BytesIO(content),
                            ContentType=content_type,
                        ),
                    )
                    ok += 1
                    if ok % 50 == 0:
                        log.info("Progress: %d/%d copied, %d skipped, %d failed", ok, len(paths), skipped, failed)
                except Exception as exc:
                    failed += 1
                    log.error("FAILED %s: %s", path, exc)

        await asyncio.gather(*[copy_one(p) for p in paths])
        log.info("Done: %d copied, %d already in R2, %d failed.", ok, skipped, failed)
        if failed:
            sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate Supabase Storage → Cloudflare R2")
    parser.add_argument("--dry-run", action="store_true", help="List objects without copying")
    parser.add_argument("--workers", type=int, default=8, help="Concurrent transfer workers")
    args = parser.parse_args()
    asyncio.run(migrate(dry_run=args.dry_run, workers=args.workers))


if __name__ == "__main__":
    main()
