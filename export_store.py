import json
import os
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

if os.name == "nt":
    import msvcrt
else:
    import fcntl

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("GRID_DATA_DIR", BASE_DIR / "data"))
EXPORT_DIR = Path(os.environ.get("GRID_EXPORT_DIR", BASE_DIR / "exports"))
METADATA_FILE = Path(
    os.environ.get("GRID_EXPORT_METADATA_FILE", DATA_DIR / "export_tasks.json")
)
EXPORT_MAX_AGE_SECONDS = int(
    os.environ.get("GRID_EXPORT_MAX_AGE_SECONDS", str(7 * 24 * 60 * 60))
)

EXPORT_STATES = {"PENDING", "STARTED", "SUCCESS", "FAILURE", "RETRY"}
TERMINAL_STATES = {"SUCCESS", "FAILURE"}
REUSABLE_STATES = {"PENDING", "STARTED", "SUCCESS", "RETRY"}

_store_lock = Lock()


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )


def _parse_timestamp(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def ensure_storage():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    with _store_lock:
        with _metadata_file_lock():
            if not METADATA_FILE.exists():
                _write_metadata_unlocked({})


@contextmanager
def _metadata_file_lock():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    lock_path = METADATA_FILE.with_suffix(".lock")
    with lock_path.open("a+", encoding="utf-8") as lock_file:
        while True:
            try:
                lock_file.seek(0)
                if os.name == "nt":
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                time.sleep(0.05)

        try:
            yield
        finally:
            lock_file.seek(0)
            if os.name == "nt":
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def artifact_path_for(fingerprint):
    return EXPORT_DIR / f"grid-export-{fingerprint}.json"


def _read_metadata_unlocked():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not METADATA_FILE.exists():
        return {}

    with METADATA_FILE.open("r", encoding="utf-8") as metadata_file:
        try:
            data = json.load(metadata_file)
        except json.JSONDecodeError:
            return {}

    return data if isinstance(data, dict) else {}


def _write_metadata_unlocked(data):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temp_path = METADATA_FILE.with_suffix(".tmp")
    with temp_path.open("w", encoding="utf-8") as metadata_file:
        json.dump(data, metadata_file, ensure_ascii=False, indent=2)
    os.replace(temp_path, METADATA_FILE)


def create_task_metadata(metadata):
    with _store_lock:
        with _metadata_file_lock():
            data = _read_metadata_unlocked()
            now = utc_now()
            record = {
                **metadata,
                "created_at": metadata.get("created_at", now),
                "updated_at": now,
            }
            data[record["task_id"]] = record
            _write_metadata_unlocked(data)
            return dict(record)


def get_task_metadata(task_id):
    with _store_lock:
        with _metadata_file_lock():
            return dict(_read_metadata_unlocked().get(task_id, {}))


def load_all_metadata():
    with _store_lock:
        with _metadata_file_lock():
            return _read_metadata_unlocked()


def update_task_metadata(task_id, **updates):
    with _store_lock:
        with _metadata_file_lock():
            data = _read_metadata_unlocked()
            record = data.get(task_id, {"task_id": task_id, "created_at": utc_now()})
            record.update(updates)
            record["updated_at"] = utc_now()
            data[task_id] = record
            _write_metadata_unlocked(data)
            return dict(record)


def find_reusable_export(fingerprint):
    with _store_lock:
        with _metadata_file_lock():
            records = [
                record
                for record in _read_metadata_unlocked().values()
                if record.get("fingerprint") == fingerprint
                and record.get("status") in REUSABLE_STATES
            ]

    def priority(record):
        status_priority = {
            "SUCCESS": 0,
            "STARTED": 1,
            "RETRY": 2,
            "PENDING": 3,
        }.get(record.get("status"), 9)
        created_at = _parse_timestamp(record.get("created_at")) or datetime.min.replace(
            tzinfo=timezone.utc
        )
        return (status_priority, datetime.max.replace(tzinfo=timezone.utc) - created_at)

    for record in sorted(records, key=priority):
        if record.get("status") != "SUCCESS":
            return dict(record)
        artifact_path = resolve_artifact_path(record.get("artifact_path"))
        if artifact_path and artifact_path.exists():
            return dict(record)

    return None


def resolve_artifact_path(path_value):
    if not path_value:
        return None

    path = Path(path_value)
    if not path.is_absolute():
        path = BASE_DIR / path

    try:
        resolved_path = path.resolve()
        resolved_export_dir = EXPORT_DIR.resolve()
        resolved_path.relative_to(resolved_export_dir)
    except (OSError, ValueError):
        return None

    return resolved_path


def cleanup_stale_exports(max_age_seconds=None):
    max_age = max_age_seconds or EXPORT_MAX_AGE_SECONDS
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=max_age)
    removed_tasks = []
    removed_artifacts = []

    with _store_lock:
        with _metadata_file_lock():
            data = _read_metadata_unlocked()
            kept_data = {}

            for task_id, record in data.items():
                status = record.get("status")
                finished_at = _parse_timestamp(record.get("finished_at"))
                created_at = _parse_timestamp(record.get("created_at"))
                comparison_time = finished_at or created_at

                if status in TERMINAL_STATES and comparison_time and comparison_time < cutoff:
                    artifact_path = resolve_artifact_path(record.get("artifact_path"))
                    if artifact_path and artifact_path.exists():
                        artifact_path.unlink()
                        removed_artifacts.append(str(artifact_path))
                    removed_tasks.append(task_id)
                    continue

                kept_data[task_id] = record

            _write_metadata_unlocked(kept_data)

    return {
        "removed_tasks": removed_tasks,
        "removed_artifacts": removed_artifacts,
        "kept_tasks": len(kept_data),
    }
