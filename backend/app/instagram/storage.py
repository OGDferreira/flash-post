import asyncio
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import PurePosixPath
from urllib.parse import quote, urlsplit

import httpx

from app.core.config import get_settings

MEDIA_BUCKET = "instagram-media"
# Supabase Storage rejects object keys with characters outside a safe set
# (e.g. "#" from Instagram hashtag filenames → HTTP 400). Keep only
# alphanumerics, dot, dash and underscore in the key; the real display name
# is stored separately on the media row.
_UNSAFE_KEY_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
SIGNED_URL_TTL_SECONDS = 4 * 60 * 60
SIGN_MAX_ATTEMPTS = 4
SIGN_BACKOFF_SECONDS = 2
_RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}
_INVISIBLE_CHARS = {"\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u00a0"}


class SupabaseStorageError(RuntimeError):
    pass


class SupabaseStorage:
    def __init__(self, base_url: str, service_role_key: str) -> None:
        parsed = urlsplit(base_url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise RuntimeError("SUPABASE_URL must be a valid project URL.")
        self.base_url = f"{parsed.scheme}://{parsed.netloc}"
        self.headers = {
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
        }

    @classmethod
    def from_settings(cls) -> "SupabaseStorage":
        settings = get_settings()
        if settings.supabase_url is None or settings.supabase_service_role_key is None:
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured."
            )
        return cls(
            settings.supabase_url,
            settings.supabase_service_role_key.get_secret_value(),
        )

    @staticmethod
    def _quoted_path(path: str) -> str:
        return "/".join(quote(part, safe="") for part in path.split("/"))

    @staticmethod
    def safe_object_name(filename: str, *, fallback: str = "arquivo") -> str:
        """Nome de arquivo seguro pra chave do Storage (sem #, espaços etc.).

        Preserva a extensão e deixa só [A-Za-z0-9._-]; o resto vira "_".
        O nome bonito (com hashtags) continua guardado na linha da mídia.
        """
        name = PurePosixPath(filename.replace("\\", "/")).name
        stem = PurePosixPath(name).stem
        suffix = PurePosixPath(name).suffix
        clean_stem = _UNSAFE_KEY_CHARS.sub("_", stem).strip("._-")
        clean_suffix = _UNSAFE_KEY_CHARS.sub("", suffix)
        safe = (clean_stem or fallback) + clean_suffix
        return safe[:200]

    @staticmethod
    def normalize_path(path: str) -> str:
        """Remove espaços invisíveis, barras duplas e barras nas pontas."""
        cleaned = "".join(
            ch for ch in path if ch.isprintable() and ch not in _INVISIBLE_CHARS
        )
        parts = [part.strip() for part in cleaned.replace("\\", "/").split("/")]
        parts = [part for part in parts if part]
        if not parts or any(part in {".", ".."} for part in parts):
            raise SupabaseStorageError("The media storage path is invalid.")
        return "/".join(parts)

    async def upload(self, path: str, content: bytes, content_type: str, *, upsert: bool = False) -> None:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
            response = await client.post(
                f"{self.base_url}/storage/v1/object/{MEDIA_BUCKET}/{self._quoted_path(path)}",
                headers={
                    **self.headers,
                    "Content-Type": content_type,
                    "x-upsert": "true" if upsert else "false",
                },
                content=content,
            )
        if response.is_error:
            raise SupabaseStorageError(
                f"Supabase Storage rejected the upload (HTTP {response.status_code})."
            )

    async def download(self, path: str) -> bytes:
        """Download object bytes using the service role key (no signed URL needed)."""
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
            response = await client.get(
                f"{self.base_url}/storage/v1/object/{MEDIA_BUCKET}/{self._quoted_path(path)}",
                headers=self.headers,
            )
        if response.is_error:
            raise SupabaseStorageError(
                f"Supabase Storage download failed (HTTP {response.status_code})."
            )
        return response.content

    async def create_signed_url(self, path: str) -> str:
        path = self.normalize_path(path)
        response: httpx.Response | None = None
        last_error: Exception | None = None
        for attempt in range(SIGN_MAX_ATTEMPTS):
            if attempt:
                await asyncio.sleep(SIGN_BACKOFF_SECONDS * 2 ** (attempt - 1))
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
                    response = await client.post(
                        f"{self.base_url}/storage/v1/object/sign/{MEDIA_BUCKET}/{self._quoted_path(path)}",
                        headers={**self.headers, "Content-Type": "application/json"},
                        json={"expiresIn": SIGNED_URL_TTL_SECONDS},
                    )
            except httpx.TransportError as exc:
                last_error = exc
                response = None
                continue
            if response.status_code in _RETRYABLE_STATUS:
                continue
            break
        if response is None:
            raise SupabaseStorageError(
                f"Supabase Storage could not be reached to sign the media URL ({type(last_error).__name__})."
            )
        if response.is_error:
            raise SupabaseStorageError(
                f"Supabase Storage could not sign the media URL (HTTP {response.status_code})."
            )
        payload = response.json()
        signed_url = payload.get("signedURL") if isinstance(payload, dict) else None
        if not isinstance(signed_url, str) or not signed_url:
            raise SupabaseStorageError("Supabase Storage returned an invalid signed URL.")
        if signed_url.startswith("/storage/v1/"):
            return f"{self.base_url}{signed_url}"
        if signed_url.startswith("/"):
            return f"{self.base_url}/storage/v1{signed_url}"
        parsed = urlsplit(signed_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise SupabaseStorageError("Supabase Storage returned an unsafe signed URL.")
        return signed_url

    async def copy(self, source: str, destination: str) -> None:
        """Server-side copy inside the bucket (partner template copies)."""
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
            response = await client.post(
                f"{self.base_url}/storage/v1/object/copy",
                headers={**self.headers, "Content-Type": "application/json"},
                json={
                    "bucketId": MEDIA_BUCKET,
                    "sourceKey": self.normalize_path(source),
                    "destinationKey": self.normalize_path(destination),
                },
            )
        if response.is_error:
            raise SupabaseStorageError(
                f"Supabase Storage could not copy the media (HTTP {response.status_code})."
            )

    async def delete(self, path: str) -> None:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
            response = await client.delete(
                f"{self.base_url}/storage/v1/object/{MEDIA_BUCKET}",
                headers={**self.headers, "Content-Type": "application/json"},
                json={"prefixes": [path]},
            )
        if response.is_error:
            raise SupabaseStorageError(
                f"Supabase Storage could not delete the media (HTTP {response.status_code})."
            )


# Thread pool for running synchronous boto3 calls off the event loop.
_r2_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="r2")


class R2Storage:
    """Cloudflare R2 storage — same interface as SupabaseStorage, zero egress fees."""

    def __init__(
        self,
        account_id: str,
        access_key_id: str,
        secret_access_key: str,
        bucket: str,
        public_url: str | None = None,
    ) -> None:
        import boto3

        self._bucket = bucket
        self._public_url = public_url.rstrip("/") if public_url else None
        self._client = boto3.client(
            "s3",
            endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name="auto",
        )

    async def _run(self, fn, *args, **kwargs):
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(_r2_executor, lambda: fn(*args, **kwargs))

    @classmethod
    def from_settings(cls) -> "R2Storage":
        settings = get_settings()
        if (
            not settings.r2_account_id
            or not settings.r2_access_key_id
            or settings.r2_secret_access_key is None
        ):
            raise RuntimeError("R2_ACCOUNT_ID, R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY must be configured.")
        return cls(
            account_id=settings.r2_account_id,
            access_key_id=settings.r2_access_key_id,
            secret_access_key=settings.r2_secret_access_key.get_secret_value(),
            bucket=settings.r2_bucket_name,
            public_url=settings.r2_public_url,
        )

    # Delegate static helpers — same implementation, so R2Storage callers work too.
    @staticmethod
    def safe_object_name(filename: str, *, fallback: str = "arquivo") -> str:
        return SupabaseStorage.safe_object_name(filename, fallback=fallback)

    @staticmethod
    def normalize_path(path: str) -> str:
        return SupabaseStorage.normalize_path(path)

    async def upload(self, path: str, content: bytes, content_type: str, *, upsert: bool = False) -> None:
        import io

        try:
            await self._run(
                self._client.put_object,
                Bucket=self._bucket,
                Key=path,
                Body=io.BytesIO(content),
                ContentType=content_type,
            )
        except Exception as exc:
            raise SupabaseStorageError(f"R2 upload failed: {exc}") from exc

    async def download(self, path: str) -> bytes:
        try:
            response = await self._run(self._client.get_object, Bucket=self._bucket, Key=path)
            return response["Body"].read()
        except Exception as exc:
            raise SupabaseStorageError(f"R2 download failed: {exc}") from exc

    async def create_signed_url(self, path: str) -> str:
        path = SupabaseStorage.normalize_path(path)
        if self._public_url:
            return f"{self._public_url}/{path}"
        try:
            url: str = await self._run(
                self._client.generate_presigned_url,
                "get_object",
                Params={"Bucket": self._bucket, "Key": path},
                ExpiresIn=86400,  # 24 h — enough for Meta's transcode queue
            )
            return url
        except Exception as exc:
            raise SupabaseStorageError(f"R2 presigned URL generation failed: {exc}") from exc

    async def copy(self, source: str, destination: str) -> None:
        source = SupabaseStorage.normalize_path(source)
        destination = SupabaseStorage.normalize_path(destination)
        try:
            await self._run(
                self._client.copy_object,
                Bucket=self._bucket,
                CopySource={"Bucket": self._bucket, "Key": source},
                Key=destination,
            )
        except Exception as exc:
            raise SupabaseStorageError(f"R2 copy failed: {exc}") from exc

    async def delete(self, path: str) -> None:
        try:
            await self._run(self._client.delete_object, Bucket=self._bucket, Key=path)
        except Exception as exc:
            raise SupabaseStorageError(f"R2 delete failed: {exc}") from exc


def get_storage() -> "SupabaseStorage | R2Storage":
    """Return R2Storage when R2 is configured, otherwise fall back to Supabase."""
    settings = get_settings()
    if settings.r2_account_id and settings.r2_access_key_id and settings.r2_secret_access_key:
        return R2Storage.from_settings()
    return SupabaseStorage.from_settings()
