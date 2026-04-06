from flask import Flask, render_template
from flask_socketio import SocketIO, emit

app = Flask(__name__)
# Налаштовуємо Socket.IO для підтримки двосторонньої комунікації [cite: 3, 46]
socketio = SocketIO(app, cors_allowed_origins="*")

# Константи розміру поля 100х60 [cite: 6, 27]
ROWS = 60
COLS = 100

# Джерело істини: стан активних клітинок у пам'яті сервера [cite: 17, 20]
grid_state = {}

@app.get("/")
def index():
    """Маршрут для віддачі сторінки Collaborative Grid [cite: 25, 41]"""
    return render_template("index.html")

@socketio.on("connect")
def handle_connect():
    """Початкова синхронізація при підключенні (state_init) [cite: 12, 28, 51]"""
    active_cells = [{"row": r, "col": c} for (r, c) in grid_state.keys()]
    emit("state_init", {
        "rows": ROWS,
        "cols": COLS,
        "active": active_cells
    })

@socketio.on("toggle_cell")
def handle_toggle_cell(payload):
    """
    Обробика зміни стану клітинки та ТРАНСЛЯЦІЯ (Завдання №6)
    """
    row = payload.get("row")
    col = payload.get("col")

    # Серверна валідація координат (Завдання №4) [cite: 27, 60]
    if not isinstance(row, int) or not isinstance(col, int):
        emit("server_error", {"message": "Invalid coordinates type."}) [cite: 16, 60]
        return

    if row < 0 or row >= ROWS or col < 0 or col >= COLS:
        emit("server_error", {"message": "Coordinates out of bounds."}) [cite: 74]
        return

    # Зміна стану в пам'яті (Single Source of Truth) [cite: 17]
    if (row, col) in grid_state:
        del grid_state[(row, col)]
        new_state = 0
    else:
        grid_state[(row, col)] = 1
        new_state = 1

    # ЗАВДАННЯ №6: Трансляція події cell_updated усім клієнтам [cite: 15, 29, 61]
    # Параметр broadcast=True надсилає повідомлення абсолютно всім підключеним користувачам
    emit("cell_updated", {
        "row": row, 
        "col": col, 
        "state": new_state
    }, broadcast=True)

if __name__ == "__main__":
    # Запуск сервера [cite: 85]
    socketio.run(app, debug=True)