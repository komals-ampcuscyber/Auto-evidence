"""Google Drive read-only evidence collection."""

from datetime import datetime
from typing import Any, Callable

from app.connectors.base import RawFetchResult, make_raw_result
from app.connectors.google_common.auth import GoogleAuthSession, build_api_service

FILE_FIELDS = (
    "nextPageToken,files(id,name,mimeType,shared,owners,permissions,"
    "createdTime,modifiedTime,webViewLink,visibility,sharingUser,"
    "driveId,parents,capabilities)"
)
DEFAULT_MAX_FILES = 200


def _max_files(config: dict) -> int:
    return int(config.get("max_files_to_scan") or DEFAULT_MAX_FILES)


def _folder_ids(config: dict) -> list[str]:
    raw = config.get("drive_folder_ids") or config.get("policy_folder_ids") or []
    if isinstance(raw, str):
        return [f.strip() for f in raw.split(",") if f.strip()]
    if isinstance(raw, list):
        return [str(f).strip() for f in raw if str(f).strip()]
    return []


def _paginate_files(
    request_fn: Callable[..., dict],
    *,
    max_items: int,
) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    page_token: str | None = None
    while len(files) < max_items:
        kwargs: dict[str, Any] = {"pageSize": min(100, max_items - len(files))}
        if page_token:
            kwargs["pageToken"] = page_token
        result = request_fn(**kwargs)
        batch = result.get("files", [])
        files.extend(batch)
        page_token = result.get("nextPageToken")
        if not page_token or not batch:
            break
    return files[:max_items]


def _drive_list_params() -> dict[str, Any]:
    return {
        "supportsAllDrives": True,
        "includeItemsFromAllDrives": True,
        "corpora": "allDrives",
        "fields": FILE_FIELDS,
    }


from app.connectors.fetch_errors import generic_safe_fetch
from app.db.models import ProviderType


def _safe_fetch(step: str, fn: Callable[[], list[RawFetchResult]]) -> list[RawFetchResult]:
    return generic_safe_fetch(ProviderType.GOOGLE_DRIVE, step, fn)


def fetch_policy_documents(session: GoogleAuthSession, now: datetime) -> list[RawFetchResult]:
    drive = build_api_service(session, "drive", "v3")
    folder_ids = _folder_ids(session.config)
    max_files = _max_files(session.config)
    records: list[RawFetchResult] = []

    if folder_ids:
        for folder_id in folder_ids:
            files = _paginate_files(
                lambda **kw: drive.files()
                .list(
                    q=f"'{folder_id}' in parents and trashed=false",
                    **_drive_list_params(),
                    **kw,
                )
                .execute(),
                max_items=max_files,
            )
            records.append(
                make_raw_result(
                    api_source="google.drive.files.list",
                    resource_type="google_drive.folder",
                    resource_id=folder_id,
                    raw_response={
                        "folder_id": folder_id,
                        "files": files,
                        "file_count": len(files),
                        "purpose": "policy_documents",
                    },
                    fetched_at=now,
                )
            )
        return records

    files = _paginate_files(
        lambda **kw: drive.files()
        .list(
            q="trashed=false and mimeType='application/vnd.google-apps.folder'",
            **_drive_list_params(),
            **kw,
        )
        .execute(),
        max_items=min(max_files, 50),
    )
    return [
        make_raw_result(
            api_source="google.drive.files.list",
            resource_type="google_drive.folder",
            resource_id="policy_folders",
            raw_response={
                "folders": files,
                "folder_count": len(files),
                "purpose": "policy_documents",
                "note": "Configure drive_folder_ids to target specific policy folders.",
            },
            fetched_at=now,
        )
    ]


def fetch_file_permissions(session: GoogleAuthSession, now: datetime) -> list[RawFetchResult]:
    drive = build_api_service(session, "drive", "v3")
    max_files = _max_files(session.config)

    shared_files = _paginate_files(
        lambda **kw: drive.files()
        .list(
            q="sharedWithMe=false and trashed=false and shared=true",
            **_drive_list_params(),
            **kw,
        )
        .execute(),
        max_items=max_files,
    )

    permission_details: list[dict[str, Any]] = []
    for file_obj in shared_files:
        file_id = file_obj.get("id")
        if not file_id:
            continue
        perms = file_obj.get("permissions") or []
        if not perms:
            try:
                perm_result = (
                    drive.permissions()
                    .list(
                        fileId=file_id,
                        fields="permissions(id,type,role,emailAddress,domain,allowFileDiscovery,deleted)",
                        supportsAllDrives=True,
                    )
                    .execute()
                )
                perms = perm_result.get("permissions", [])
            except Exception:
                perms = []
        permission_details.append(
            {
                "file_id": file_id,
                "name": file_obj.get("name"),
                "mimeType": file_obj.get("mimeType"),
                "owners": file_obj.get("owners"),
                "webViewLink": file_obj.get("webViewLink"),
                "permissions": perms,
                "external_shares": [
                    p
                    for p in perms
                    if p.get("type") in ("anyone", "domain") or p.get("emailAddress")
                ],
            }
        )

    return [
        make_raw_result(
            api_source="google.drive.files.list",
            resource_type="google_drive.file_permissions",
            resource_id="shared_files",
            raw_response={
                "files": permission_details,
                "file_count": len(permission_details),
                "shared_file_count": len(shared_files),
            },
            fetched_at=now,
        )
    ]


def fetch_public_sharing(session: GoogleAuthSession, now: datetime) -> list[RawFetchResult]:
    drive = build_api_service(session, "drive", "v3")
    max_files = _max_files(session.config)

    public_files = _paginate_files(
        lambda **kw: drive.files()
        .list(
            q=(
                "trashed=false and "
                "(visibility='anyoneWithLink' or visibility='anyoneCanFind')"
            ),
            **_drive_list_params(),
            **kw,
        )
        .execute(),
        max_items=max_files,
    )

    exposure: list[dict[str, Any]] = []
    for file_obj in public_files:
        perms = file_obj.get("permissions") or []
        anyone_perms = [p for p in perms if p.get("type") == "anyone"]
        exposure.append(
            {
                "file_id": file_obj.get("id"),
                "name": file_obj.get("name"),
                "mimeType": file_obj.get("mimeType"),
                "visibility": file_obj.get("visibility"),
                "webViewLink": file_obj.get("webViewLink"),
                "owners": file_obj.get("owners"),
                "anyone_permissions": anyone_perms,
                "allow_file_discovery": any(p.get("allowFileDiscovery") for p in anyone_perms),
            }
        )

    return [
        make_raw_result(
            api_source="google.drive.files.list",
            resource_type="google_drive.public_sharing",
            resource_id="public_files",
            raw_response={
                "files": exposure,
                "public_file_count": len(exposure),
            },
            fetched_at=now,
        )
    ]


def fetch_shared_drives(session: GoogleAuthSession, now: datetime) -> list[RawFetchResult]:
    drive = build_api_service(session, "drive", "v3")
    try:
        result = drive.drives().list(pageSize=50).execute()
        drives = result.get("drives", [])
        return [
            make_raw_result(
                api_source="google.drive.drives.list",
                resource_type="google_drive.shared_drives",
                resource_id="shared_drives",
                raw_response={"drives": drives, "drive_count": len(drives)},
                fetched_at=now,
            )
        ]
    except Exception:
        return []
