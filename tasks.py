import json
import os

from celery_app import celery_app
from export_store import (
    artifact_path_for,
    cleanup_stale_exports as cleanup_stale_export_records,
    ensure_storage,
    update_task_metadata,
    utc_now,
)
from grid_utils import build_export_payload


@celery_app.task(bind=True, max_retries=3, name="exports.create_grid_export")
def create_grid_export(self, snapshot):
    task_id = self.request.id
    fingerprint = snapshot["fingerprint"]
    cells = snapshot["cells"]
    captured_at = snapshot.get("captured_at") or utc_now()
    artifact_path = artifact_path_for(fingerprint)

    update_task_metadata(
        task_id,
        status="STARTED",
        started_at=utc_now(),
        error_message=None,
        artifact_path=str(artifact_path),
    )

    try:
        ensure_storage()
        generated_at = utc_now()
        artifact_existed = artifact_path.exists()
        payload = build_export_payload(
            cells=cells,
            task_id=task_id,
            fingerprint=fingerprint,
            captured_at=captured_at,
            generated_at=generated_at,
        )

        if not artifact_existed:
            temp_path = artifact_path.with_suffix(f".{task_id}.tmp")
            with temp_path.open("w", encoding="utf-8") as export_file:
                json.dump(payload, export_file, ensure_ascii=False, indent=2)
            os.replace(temp_path, artifact_path)

        statistics = payload["statistics"]
        update_task_metadata(
            task_id,
            status="SUCCESS",
            finished_at=utc_now(),
            artifact_path=str(artifact_path),
            artifact_size_bytes=artifact_path.stat().st_size,
            statistics=statistics,
            error_message=None,
        )

        return {
            "artifact_path": str(artifact_path),
            "artifact_size_bytes": artifact_path.stat().st_size,
            "fingerprint": fingerprint,
            "reused_artifact": artifact_existed,
            "statistics": statistics,
        }
    except OSError as exc:
        if self.request.retries < self.max_retries:
            update_task_metadata(
                task_id,
                status="RETRY",
                error_message=str(exc),
                artifact_path=str(artifact_path),
            )
            raise self.retry(exc=exc, countdown=5)

        update_task_metadata(
            task_id,
            status="FAILURE",
            finished_at=utc_now(),
            error_message=str(exc),
            artifact_path=str(artifact_path),
        )
        raise
    except Exception as exc:
        update_task_metadata(
            task_id,
            status="FAILURE",
            finished_at=utc_now(),
            error_message=str(exc),
            artifact_path=str(artifact_path),
        )
        raise


@celery_app.task(name="exports.cleanup_stale_exports")
def cleanup_stale_exports(max_age_seconds=None):
    return cleanup_stale_export_records(max_age_seconds)
