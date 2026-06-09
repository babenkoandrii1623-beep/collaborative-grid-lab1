import json
import logging
import os
from threading import Lock
from uuid import uuid4

from flask import Flask, jsonify, render_template, request, send_file, url_for
from flask_socketio import SocketIO, emit
from pywebpush import WebPushException, webpush

from cache import InMemoryCache
from celery_app import celery_app
from export_store import (
    artifact_path_for,
    create_task_metadata,
    find_reusable_export,
    get_task_metadata,
    resolve_artifact_path,
    update_task_metadata,
    utc_now,
)
from grid_utils import (
    TOTAL_CELLS,
    build_realtime_snapshot,
    build_statistics,
    fingerprint_cells,
)
from tasks import create_grid_export

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*")

grid_state = [False] * TOTAL_CELLS
grid_lock = Lock()
stats_cache = InMemoryCache()

VAPID_PUBLIC_KEY = (
    "BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuB-5-SqW1Q9Wd5Wud0kA4xHro"
)
VAPID_PRIVATE_KEY = "3g0m1g_h2l2L-vLXXtXUoJj1y9nL0FkK9E-J2Y0X4Y0"

SUBSCRIPTIONS_FILE = "subscriptions.json"


def get_grid_cells_snapshot():
    with grid_lock:
        return list(grid_state)


def build_stats_snapshot():
    return build_realtime_snapshot(get_grid_cells_snapshot())


def load_subscriptions():
    if os.path.exists(SUBSCRIPTIONS_FILE):
        with open(SUBSCRIPTIONS_FILE, "r", encoding="utf-8") as subscriptions_file:
            try:
                return json.load(subscriptions_file)
            except json.JSONDecodeError:
                return []
    return []


def save_subscriptions(subs_list):
    with open(SUBSCRIPTIONS_FILE, "w", encoding="utf-8") as subscriptions_file:
        json.dump(subs_list, subscriptions_file, ensure_ascii=False, indent=4)


subscriptions = load_subscriptions()


def build_export_response(metadata, reused=False, celery_status=None):
    task_id = metadata["task_id"]
    status = metadata.get("status", "PENDING")
    download_url = None
    if status == "SUCCESS":
        download_url = url_for("download_export", task_id=task_id)

    response = {
        "task_id": task_id,
        "status": status,
        "status_url": url_for("export_status", task_id=task_id),
        "download_url": download_url,
        "reused": reused,
        "metadata": {
            "fingerprint": metadata.get("fingerprint"),
            "created_at": metadata.get("created_at"),
            "updated_at": metadata.get("updated_at"),
            "started_at": metadata.get("started_at"),
            "finished_at": metadata.get("finished_at"),
            "artifact_path": metadata.get("artifact_path"),
            "artifact_size_bytes": metadata.get("artifact_size_bytes"),
            "statistics": metadata.get("statistics"),
            "error_message": metadata.get("error_message"),
        },
    }

    if celery_status:
        response["celery_status"] = celery_status

    return response


def refresh_task_metadata(metadata):
    task_id = metadata["task_id"]
    stored_status = metadata.get("status", "PENDING")
    celery_status = stored_status

    try:
        async_result = celery_app.AsyncResult(task_id)
        celery_status = async_result.status
    except Exception as exc:
        logger.warning("Could not read Celery state for %s: %s", task_id, exc)
        return metadata, celery_status

    if stored_status in {"SUCCESS", "FAILURE"}:
        return metadata, celery_status

    if celery_status in {"STARTED", "RETRY"}:
        metadata = update_task_metadata(task_id, status=celery_status)
    elif celery_status == "SUCCESS":
        result = async_result.result if isinstance(async_result.result, dict) else {}
        metadata = update_task_metadata(
            task_id,
            status="SUCCESS",
            finished_at=metadata.get("finished_at") or utc_now(),
            artifact_path=result.get("artifact_path", metadata.get("artifact_path")),
            artifact_size_bytes=result.get(
                "artifact_size_bytes", metadata.get("artifact_size_bytes")
            ),
            statistics=result.get("statistics", metadata.get("statistics")),
            error_message=None,
        )
    elif celery_status == "FAILURE":
        metadata = update_task_metadata(
            task_id,
            status="FAILURE",
            finished_at=metadata.get("finished_at") or utc_now(),
            error_message=str(async_result.info),
        )

    return metadata, celery_status


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/service-worker.js")
def serve_sw():
    return app.send_static_file("service-worker.js")


@app.get("/api/push/public-key")
def get_public_key():
    return jsonify({"publicKey": VAPID_PUBLIC_KEY})


@app.post("/api/push/subscribe")
def subscribe():
    sub = request.get_json(silent=True) or {}
    global subscriptions
    if not any(s.get("endpoint") == sub.get("endpoint") for s in subscriptions):
        subscriptions.append(sub)
        save_subscriptions(subscriptions)
        logger.info("[PUSH] New subscription saved")
    return jsonify({"status": "ok"})


@app.post("/api/push/unsubscribe")
def unsubscribe():
    sub_to_remove = request.get_json(silent=True) or {}
    global subscriptions
    subscriptions = [
        s
        for s in subscriptions
        if s.get("endpoint") != sub_to_remove.get("endpoint")
    ]
    save_subscriptions(subscriptions)
    return jsonify({"status": "ok"})


@app.post("/api/exports")
def start_export():
    cells = get_grid_cells_snapshot()
    fingerprint = fingerprint_cells(cells)
    reusable_metadata = find_reusable_export(fingerprint)

    if reusable_metadata:
        return jsonify(build_export_response(reusable_metadata, reused=True)), 202

    task_id = str(uuid4())
    captured_at = utc_now()
    artifact_path = artifact_path_for(fingerprint)
    metadata = create_task_metadata(
        {
            "task_id": task_id,
            "fingerprint": fingerprint,
            "captured_at": captured_at,
            "status": "PENDING",
            "artifact_path": str(artifact_path),
            "artifact_size_bytes": None,
            "statistics": build_statistics(cells),
            "error_message": None,
        }
    )

    try:
        create_grid_export.apply_async(
            args=[
                {
                    "cells": cells,
                    "fingerprint": fingerprint,
                    "captured_at": captured_at,
                }
            ],
            task_id=task_id,
        )
    except Exception as exc:
        logger.exception("Could not enqueue export task")
        metadata = update_task_metadata(
            task_id,
            status="FAILURE",
            finished_at=utc_now(),
            error_message=f"Could not enqueue export task: {exc}",
        )
        return jsonify(build_export_response(metadata)), 503

    return jsonify(build_export_response(metadata)), 202


@app.get("/api/exports/<task_id>")
@app.get("/api/exports/<task_id>/status")
def export_status(task_id):
    metadata = get_task_metadata(task_id)
    if not metadata:
        return jsonify({"error": "Task not found"}), 404

    metadata, celery_status = refresh_task_metadata(metadata)
    return jsonify(build_export_response(metadata, celery_status=celery_status))


@app.get("/api/exports/<task_id>/download")
def download_export(task_id):
    metadata = get_task_metadata(task_id)
    if not metadata:
        return jsonify({"error": "Task not found"}), 404

    if metadata.get("status") != "SUCCESS":
        return jsonify({"error": "Export is not ready yet"}), 409

    artifact_path = resolve_artifact_path(metadata.get("artifact_path"))
    if not artifact_path or not artifact_path.exists():
        return jsonify({"error": "Export artifact not found"}), 404

    return send_file(
        artifact_path,
        mimetype="application/json",
        as_attachment=True,
        download_name=artifact_path.name,
    )


def send_launch_push():
    payload = json.dumps(
        {
            "title": "Collaborative Grid",
            "body": "Новий користувач запустив застосунок!",
        },
        ensure_ascii=False,
    )
    for sub in subscriptions:
        try:
            webpush(
                subscription_info=sub,
                data=payload,
                vapid_private_key=VAPID_PRIVATE_KEY,
                vapid_claims={"sub": "mailto:admin@example.com"},
            )
        except WebPushException as exc:
            logger.error("Push delivery error: %s", exc)


@socketio.on("announce_launch")
def handle_announce_launch():
    send_launch_push()


@socketio.on("connect")
def handle_connect():
    stats = stats_cache.get_or_set("grid_stats", build_stats_snapshot)
    emit("grid_update", stats)


@socketio.on("cell_clicked")
def handle_cell_click(data):
    data = data or {}
    index = data.get("index")
    state = bool(data.get("state"))

    if not isinstance(index, int) or not 0 <= index < TOTAL_CELLS:
        return

    with grid_lock:
        grid_state[index] = state

    stats_cache.delete("grid_stats")
    emit(
        "grid_update",
        stats_cache.get_or_set("grid_stats", build_stats_snapshot),
        broadcast=True,
    )


@socketio.on("fill_all")
def handle_fill_all():
    global grid_state
    with grid_lock:
        grid_state = [True] * TOTAL_CELLS

    stats_cache.delete("grid_stats")
    emit(
        "grid_update",
        stats_cache.get_or_set("grid_stats", build_stats_snapshot),
        broadcast=True,
    )


if __name__ == "__main__":
    if not os.path.exists(SUBSCRIPTIONS_FILE):
        save_subscriptions([])
    socketio.run(app, debug=True, port=5000)
