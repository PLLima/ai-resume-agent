"""
Cloudinary raw-document upload and cleanup client following def-cloudinary-structure.md.
"""

import hashlib
import logging
import os
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote, urlparse

import httpx

from src.config import Config

logger = logging.getLogger(__name__)

_VERSION_SEGMENT_RE = re.compile(r"(/(?:raw|image)/upload)/v\d+/")
_ASSET_AFTER_UPLOAD_RE = re.compile(r"/(raw|image)/upload/(?:v\d+/)?(.+)$")


@dataclass(frozen=True)
class CloudinaryLatexAssetSpec:
    """Mapping between a LaTeX filename and its Cloudinary profile asset."""

    local_filename: str
    cloudinary_name: str
    asset_format: str
    resource_type: str = "image"


MANAGED_LATEX_ASSETS: dict[str, CloudinaryLatexAssetSpec] = {
    "ProfilePhoto.jpg": CloudinaryLatexAssetSpec(
        local_filename="ProfilePhoto.jpg",
        cloudinary_name="profile-photo-default",
        asset_format="jpg",
        resource_type="image",
    ),
    "ProfilePhoto_light.jpg": CloudinaryLatexAssetSpec(
        local_filename="ProfilePhoto_light.jpg",
        cloudinary_name="profile-photo-default-light",
        asset_format="jpg",
        resource_type="image",
    ),
    "Signature.pdf": CloudinaryLatexAssetSpec(
        local_filename="Signature.pdf",
        cloudinary_name="signature",
        asset_format="pdf",
        resource_type="image",
    ),
}


def _has_valid_asset_magic_bytes(data: bytes, asset_format: str) -> bool:
    fmt = asset_format.lower()
    if fmt in {"jpg", "jpeg"}:
        return data.startswith(b"\xff\xd8\xff")
    if fmt == "pdf":
        return data.startswith(b"%PDF-")
    if fmt == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    return len(data) > 0


@dataclass(frozen=True)
class CloudinaryCredentials:
    """Resolved Cloudinary API credentials."""

    cloud_name: str
    api_key: str
    api_secret: str


@dataclass(frozen=True)
class CloudinaryUploadResult:
    """Structured result returned after uploading a PDF to Cloudinary."""

    public_id: str
    secure_url: str
    bytes_uploaded: int | None = None


def parse_cloudinary_url(cloudinary_url: str) -> CloudinaryCredentials | None:
    """Parse `cloudinary://<api_key>:<api_secret>@<cloud_name>` into credentials."""
    raw = cloudinary_url.strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    if parsed.scheme != "cloudinary":
        return None
    if not parsed.username or not parsed.password or not parsed.hostname:
        return None
    return CloudinaryCredentials(
        cloud_name=unquote(parsed.hostname),
        api_key=unquote(parsed.username),
        api_secret=unquote(parsed.password),
    )


def build_cloudinary_asset_folder(
    document_type: str,
    language: str,
    root_folder: str = "portfolio",
) -> str:
    """
    Build the Cloudinary Media Library `asset_folder` matching def-cloudinary-structure.md:
    `portfolio/{resumes|cover-letters}/{language}`.
    """
    folder_type = "resumes" if document_type == "resume" else "cover-letters"
    normalized_lang = language.strip().lower().replace("_", "-")
    root = root_folder.strip("/")
    return f"{root}/{folder_type}/{normalized_lang}"


def build_cloudinary_public_id(
    pdf_path: str,
    document_type: str,
    language: str,
    root_folder: str = "portfolio",
) -> str:
    """
    Build the Cloudinary raw `public_id` matching def-cloudinary-structure.md:
    `portfolio/{resumes|cover-letters}/{language}/{filename.pdf}`.
    """
    asset_folder = build_cloudinary_asset_folder(
        document_type=document_type,
        language=language,
        root_folder=root_folder,
    )
    filename = os.path.basename(pdf_path)
    return f"{asset_folder}/{filename}"


def strip_cloudinary_version(url: str) -> str:
    """Remove `/v<digits>/` version segments from Cloudinary delivery URLs."""
    return _VERSION_SEGMENT_RE.sub(r"\1/", url, count=1)


def extract_asset_info_from_url(url: str) -> tuple[str, str] | None:
    """
    Extract `(resource_type, public_id)` from a Cloudinary `/raw/upload/` or
    legacy `/image/upload/` PDF URL. Raw assets retain their file extension;
    image-typed PDFs omit the extension per Cloudinary's destroy API contract.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or "cloudinary.com" not in parsed.netloc:
        return None
    match = _ASSET_AFTER_UPLOAD_RE.search(parsed.path)
    if not match:
        return None
    resource_type = match.group(1)
    public_id = unquote(match.group(2)).lstrip("/")
    if resource_type == "image" and public_id.lower().endswith(".pdf"):
        public_id = public_id[:-4]
    return (resource_type, public_id)


def extract_public_id_from_url(url: str) -> str | None:
    """Extract the Cloudinary `public_id` from a raw or image PDF delivery URL."""
    asset_info = extract_asset_info_from_url(url)
    return asset_info[1] if asset_info is not None else None


def sign_cloudinary_params(params: dict[str, str], api_secret: str) -> str:
    """Compute Cloudinary's SHA-1 API signature over sorted request parameters."""
    filtered = {
        key: str(val)
        for key, val in params.items()
        if val is not None and str(val) != ""
    }
    serialized = "&".join(f"{key}={filtered[key]}" for key in sorted(filtered))
    digest_input = f"{serialized}{api_secret}".encode()
    return hashlib.sha1(digest_input).hexdigest()


class CloudinaryClient:
    """
    Minimal, strongly-typed Cloudinary HTTP client for `resource_type="raw"` PDFs.
    """

    def __init__(
        self,
        credentials: CloudinaryCredentials | None = None,
        root_folder: str = Config.CLOUDINARY_ROOT_FOLDER,
        timeout: float = Config.CLOUDINARY_TIMEOUT,
        http_client: httpx.Client | None = None,
    ):
        self.credentials = (
            credentials if credentials is not None else self._resolve_credentials()
        )
        self.root_folder = root_folder
        self.timeout = timeout
        self._http_client = http_client

    @staticmethod
    def _resolve_credentials() -> CloudinaryCredentials | None:
        if Config.CLOUDINARY_URL:
            parsed = parse_cloudinary_url(Config.CLOUDINARY_URL)
            if parsed is not None:
                return parsed
        if all(
            (
                Config.CLOUDINARY_CLOUD_NAME,
                Config.CLOUDINARY_API_KEY,
                Config.CLOUDINARY_API_SECRET,
            )
        ):
            return CloudinaryCredentials(
                cloud_name=Config.CLOUDINARY_CLOUD_NAME,
                api_key=Config.CLOUDINARY_API_KEY,
                api_secret=Config.CLOUDINARY_API_SECRET,
            )
        return None

    def is_configured(self) -> bool:
        """Return True when valid Cloudinary credentials are available."""
        return self.credentials is not None

    def ping(self, *, timeout: float = 3.0) -> tuple[bool, str]:
        """Verify live Cloudinary API connectivity and credentials via Admin `/ping`."""
        if self.credentials is None:
            return (False, "Cloudinary credentials are not configured.")

        endpoint = (
            f"https://api.cloudinary.com/v1_1/{self.credentials.cloud_name}/ping"
        )
        auth = (self.credentials.api_key, self.credentials.api_secret)
        try:
            if self._http_client is not None:
                response = self._http_client.get(endpoint, auth=auth)
            else:
                with httpx.Client(
                    timeout=timeout,
                    transport=httpx.HTTPTransport(retries=1),
                ) as client:
                    response = client.get(endpoint, auth=auth)
            if response.status_code == 200:
                return (True, f"Connected to Cloudinary cloud '{self.credentials.cloud_name}'.")
            return (
                False,
                f"Cloudinary ping failed (HTTP {response.status_code}). Check API key/secret.",
            )
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            return (False, f"Cloudinary unreachable: {type(exc).__name__}.")

    def _require_credentials(self) -> CloudinaryCredentials:
        if self.credentials is None:
            raise RuntimeError(
                "Cloudinary is not configured. Set CLOUDINARY_URL or "
                "CLOUDINARY_CLOUD_NAME/CLOUDINARY_API_KEY/CLOUDINARY_API_SECRET."
            )
        return self.credentials

    def _post(
        self,
        url: str,
        *,
        data: dict[str, str],
        files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self._http_client is not None:
            response = self._http_client.post(url, data=data, files=files)
        else:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(url, data=data, files=files)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise TypeError("Unexpected non-object response from Cloudinary API.")
        return payload

    def upload_document(
        self,
        pdf_path: str,
        *,
        document_type: str,
        language: str,
        overwrite: bool = True,
    ) -> CloudinaryUploadResult:
        """
        Upload a compiled PDF to Cloudinary with `resource_type="raw"` and return
        a versionless delivery URL matching def-cloudinary-structure.md.
        """
        creds = self._require_credentials()
        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"PDF file not found for upload: {pdf_path}")

        asset_folder = build_cloudinary_asset_folder(
            document_type=document_type,
            language=language,
            root_folder=self.root_folder,
        )
        public_id = build_cloudinary_public_id(
            pdf_path=pdf_path,
            document_type=document_type,
            language=language,
            root_folder=self.root_folder,
        )
        timestamp = str(int(time.time()))
        signed_params = {
            "asset_folder": asset_folder,
            "overwrite": "true" if overwrite else "false",
            "public_id": public_id,
            "timestamp": timestamp,
        }
        signature = sign_cloudinary_params(signed_params, creds.api_secret)

        endpoint = (
            f"https://api.cloudinary.com/v1_1/{creds.cloud_name}/raw/upload"
        )
        form_data = {
            **signed_params,
            "api_key": creds.api_key,
            "signature": signature,
        }

        with open(pdf_path, "rb") as pdf_handle:
            payload = self._post(
                endpoint,
                data=form_data,
                files={
                    "file": (
                        os.path.basename(pdf_path),
                        pdf_handle,
                        "application/pdf",
                    )
                },
            )

        raw_url = str(payload.get("secure_url") or payload.get("url") or "")
        if not raw_url:
            raise RuntimeError("Cloudinary upload response omitted secure_url.")

        clean_url = strip_cloudinary_version(raw_url)
        raw_bytes = payload.get("bytes")
        return CloudinaryUploadResult(
            public_id=str(payload.get("public_id") or public_id),
            secure_url=clean_url,
            bytes_uploaded=int(raw_bytes) if isinstance(raw_bytes, int) else None,
        )

    def delete_document_by_url(self, asset_url: str) -> bool:
        """
        Delete a superseded PDF asset from Cloudinary given its delivery URL
        (supports both `/raw/upload/` and legacy `/image/upload/` URLs).
        Returns True if deleted, or False if the URL is not a Cloudinary asset.
        """
        asset_info = extract_asset_info_from_url(asset_url)
        if asset_info is None:
            return False

        resource_type, public_id = asset_info
        creds = self._require_credentials()
        timestamp = str(int(time.time()))
        signed_params = {
            "invalidate": "true",
            "public_id": public_id,
            "timestamp": timestamp,
        }
        signature = sign_cloudinary_params(signed_params, creds.api_secret)

        endpoint = (
            f"https://api.cloudinary.com/v1_1/{creds.cloud_name}"
            f"/{resource_type}/destroy"
        )
        form_data = {
            **signed_params,
            "api_key": creds.api_key,
            "signature": signature,
        }
        payload = self._post(endpoint, data=form_data)
        return payload.get("result") == "ok"

    def _get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        auth: tuple[str, str] | None = None,
    ) -> httpx.Response:
        if self._http_client is not None:
            return self._http_client.get(url, params=params, auth=auth)
        with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
            return client.get(url, params=params, auth=auth)

    def _resolve_profile_asset_urls(
        self, creds: CloudinaryCredentials
    ) -> dict[str, str]:
        """
        Query Cloudinary's Dynamic Folder API (`portfolio/images/profile`) to obtain
        authoritative delivery URLs indexed by normalized `display_name` and `public_id`.
        """
        folder = f"{self.root_folder.strip('/')}/images/profile"
        endpoint = (
            f"https://api.cloudinary.com/v1_1/{creds.cloud_name}"
            "/resources/by_asset_folder"
        )
        resolved: dict[str, str] = {}
        try:
            response = self._get(
                endpoint,
                params={"asset_folder": folder, "max_results": 50},
                auth=(creds.api_key, creds.api_secret),
            )
            if response.status_code != 200:
                return resolved
            payload = response.json()
            resources = payload.get("resources") if isinstance(payload, dict) else None
            if not isinstance(resources, list):
                return resolved
            for item in resources:
                if not isinstance(item, dict):
                    continue
                secure_url = str(item.get("secure_url") or item.get("url") or "").strip()
                if not secure_url:
                    continue
                for key_field in ("display_name", "public_id"):
                    key_val = str(item.get(key_field) or "").strip().lower()
                    if key_val:
                        resolved[key_val] = secure_url
                        resolved[os.path.basename(key_val)] = secure_url
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            logger.debug("Cloudinary profile folder lookup failed: %s", exc)
        return resolved

    def sync_latex_assets(
        self,
        target_dir: str,
        *,
        filenames: Sequence[str] | None = None,
        force: bool = False,
    ) -> dict[str, str]:
        """
        Ensure required LaTeX image/signature assets (`ProfilePhoto.jpg`,
        `ProfilePhoto_light.jpg`, `Signature.pdf`) are cached locally from
        Cloudinary's `portfolio/images/profile` folder.
        """
        creds = self._require_credentials()
        os.makedirs(target_dir, exist_ok=True)

        requested = (
            list(filenames) if filenames is not None else list(MANAGED_LATEX_ASSETS)
        )
        synced: dict[str, str] = {}
        missing_specs: list[CloudinaryLatexAssetSpec] = []

        for name in requested:
            spec = MANAGED_LATEX_ASSETS.get(name)
            if spec is None:
                continue
            dest_path = os.path.join(target_dir, spec.local_filename)
            if not force and os.path.exists(dest_path) and os.path.getsize(dest_path) > 0:
                synced[spec.local_filename] = os.path.abspath(dest_path)
            else:
                missing_specs.append(spec)

        if not missing_specs:
            return synced

        folder_urls = self._resolve_profile_asset_urls(creds)
        for spec in missing_specs:
            url = folder_urls.get(spec.cloudinary_name.lower()) or (
                f"https://res.cloudinary.com/{creds.cloud_name}/"
                f"{spec.resource_type}/upload/{spec.cloudinary_name}.{spec.asset_format}"
            )
            dest_path = os.path.join(target_dir, spec.local_filename)
            tmp_path = f"{dest_path}.tmp"
            try:
                response = self._get(url)
                response.raise_for_status()
                raw_bytes = response.content
                if not _has_valid_asset_magic_bytes(raw_bytes, spec.asset_format):
                    raise ValueError(
                        f"Downloaded bytes for '{spec.local_filename}' did not match "
                        f"expected {spec.asset_format.upper()} signature."
                    )
                with open(tmp_path, "wb") as handle:
                    handle.write(raw_bytes)
                os.replace(tmp_path, dest_path)
                synced[spec.local_filename] = os.path.abspath(dest_path)
            except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
                logger.warning(
                    "Failed to sync LaTeX asset '%s' from Cloudinary: %s",
                    spec.local_filename,
                    exc,
                )
        return synced
