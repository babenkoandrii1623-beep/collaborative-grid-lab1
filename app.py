import logging
from math import log2
from flask import Flask, render_template
from flask_socketio import SocketIO, emit
from cache import InMemoryCache

# Налаштування журналювання [cite: 87-89]
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*")

ROWS, COLS = 60, 100
grid_state = {}
cache = InMemoryCache()

def compute_entropy(active: int, total: int) -> float:
    """Математичний розрахунок ентропії Шеннона """
    if total <= 0: return 0.0
    p_active = active / total
    p_inactive = 1.0 - p_active
    entropy = 0.0
    if p_active > 0: entropy -= p_active * log2(p_active)
    if p_inactive > 0: entropy -= p_inactive * log2(p_inactive)
    return entropy

def build_stats_snapshot():
    """Функція ПОВНОГО перерахунку статистики [cite: 37, 91-95]"""
    total = ROWS * COLS
    active = len(grid_state)
    
    # Лог з'являється ТІЛЬКИ при реальному перерахунку [cite: 27, 83]
    logger.info(f">>> RECOMPUTING STATS (Active: {active})")
    
    return {
        "total": total,
        "filled": active,
        "percent": (active / total) * 100 if total > 0 else 0,
        "entropy": compute_entropy(active, total)
    }

@app.get("/")
def index():
    return render_template("index.html")

@socketio.on("connect")
def handle_connect():
    """Передача даних новому клієнту через кеш [cite: 38, 96-97, 110]"""
    active_cells = [{"row": r, "col": c} for (r, c) in grid_state.keys()]
    stats = cache.get_or_set("grid_stats", build_stats_snapshot)
    emit("state_init", {"rows": ROWS, "cols": COLS, "active": active_cells, "stats": stats})

@socketio.on("toggle_cell")
def handle_toggle_cell(payload):
    row, col = payload.get("row"), payload.get("col")
    if not (0 <= row < ROWS and 0 <= col < COLS): return

    if (row, col) in grid_state:
        del grid_state[(row, col)]
        new_state = 0
    else:
        grid_state[(row, col)] = 1
        new_state = 1

    # Оновлення кешу та розсилка всім [cite: 111, 119-120]
    new_stats = cache.set("grid_stats", build_stats_snapshot())
    emit("cell_updated", {"row": row, "col": col, "state": new_state}, broadcast=True)
    emit("stats_updated", new_stats, broadcast=True)

@socketio.on("fill_all")
def handle_fill_all():
    """Бонус: заповнення всього поля одним кліком"""
    global grid_state
    for r in range(ROWS):
        for c in range(COLS):
            grid_state[(r, c)] = 1
    new_stats = cache.set("grid_stats", build_stats_snapshot())
    active_cells = [{"row": r, "col": c} for (r, c) in grid_state.keys()]
    emit("state_init", {"rows": ROWS, "cols": COLS, "active": active_cells, "stats": new_stats}, broadcast=True)

if __name__ == "__main__":
    # Ініціалізація кешу при старті [cite: 38]
    cache.set("grid_stats", build_stats_snapshot())
    socketio.run(app, debug=True)