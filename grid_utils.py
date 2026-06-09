import hashlib
import json
import math

ROWS = 60
COLUMNS = 100
TOTAL_CELLS = ROWS * COLUMNS


def normalize_cells(cells):
    normalized = [bool(cell) for cell in cells[:TOTAL_CELLS]]
    if len(normalized) < TOTAL_CELLS:
        normalized.extend([False] * (TOTAL_CELLS - len(normalized)))
    return normalized


def calculate_entropy(active, total):
    if total == 0 or active == 0 or active == total:
        return 0.0

    p_active = active / total
    p_inactive = 1.0 - p_active
    return round(
        -(p_active * math.log2(p_active) + p_inactive * math.log2(p_inactive)),
        4,
    )


def build_statistics(cells):
    normalized = normalize_cells(cells)
    total = len(normalized)
    active_count = sum(normalized)
    inactive_count = total - active_count
    active_percent = round((active_count / total) * 100, 2) if total else 0.0

    return {
        "total_cells": total,
        "active_count": active_count,
        "inactive_count": inactive_count,
        "active_percent": active_percent,
        "entropy": f"{calculate_entropy(active_count, total):.4f}",
    }


def build_realtime_snapshot(cells):
    normalized = normalize_cells(cells)
    statistics = build_statistics(normalized)
    return {
        "cells": normalized,
        "active_count": statistics["active_count"],
        "entropy": statistics["entropy"],
    }


def fingerprint_cells(cells):
    normalized = normalize_cells(cells)
    payload = json.dumps(normalized, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_export_payload(cells, task_id, fingerprint, captured_at, generated_at):
    normalized = normalize_cells(cells)
    return {
        "metadata": {
            "application": "Collaborative Grid",
            "task_id": task_id,
            "fingerprint": fingerprint,
            "captured_at": captured_at,
            "generated_at": generated_at,
            "idempotency": {
                "strategy": "sha256 fingerprint of normalized grid cells",
                "same_input_reuses_artifact": True,
            },
        },
        "grid": {
            "rows": ROWS,
            "columns": COLUMNS,
            "total_cells": TOTAL_CELLS,
            "cells": normalized,
        },
        "statistics": build_statistics(normalized),
    }
