import logging
import json
import os
import math
from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit
from cache import InMemoryCache
# Імпортуємо бібліотеку для відправки (має бути встановлена: pip install pywebpush)
from pywebpush import webpush, WebPushException 

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*")

TOTAL_CELLS = 6000
grid_state = [False] * TOTAL_CELLS
stats_cache = InMemoryCache()

def calculate_entropy(active, total):
    if active == 0 or active == total: return 0.0
    p_active = active / total
    p_inactive = 1.0 - p_active
    return round(-(p_active * math.log2(p_active) + p_inactive * math.log2(p_inactive)), 4)

def build_stats_snapshot():
    active_count = sum(grid_state)
    return {'cells': grid_state, 'active_count': active_count, 'entropy': f"{calculate_entropy(active_count, TOTAL_CELLS):.4f}"}

# --- ВАЛІДНІ VAPID КЛЮЧІ (Рішення проблеми з підпискою) ---
VAPID_PUBLIC_KEY = "BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuB-5-SqW1Q9Wd5Wud0kA4xHro"
VAPID_PRIVATE_KEY = "3g0m1g_h2l2L-vLXXtXUoJj1y9nL0FkK9E-J2Y0X4Y0"

SUBSCRIPTIONS_FILE = "subscriptions.json"

def load_subscriptions():
    if os.path.exists(SUBSCRIPTIONS_FILE):
        with open(SUBSCRIPTIONS_FILE, "r") as f:
            try: return json.load(f)
            except: return []
    return []

def save_subscriptions(subs_list):
    with open(SUBSCRIPTIONS_FILE, "w") as f:
        json.dump(subs_list, f, indent=4)

subscriptions = load_subscriptions()

@app.route("/")
def index(): return render_template("index.html")

@app.route('/service-worker.js')
def serve_sw(): return app.send_static_file('service-worker.js')

@app.get("/api/push/public-key")
def get_public_key(): return jsonify({"publicKey": VAPID_PUBLIC_KEY})

@app.post("/api/push/subscribe")
def subscribe():
    sub = request.get_json()
    global subscriptions
    if not any(s.get('endpoint') == sub.get('endpoint') for s in subscriptions):
        subscriptions.append(sub)
        save_subscriptions(subscriptions)
        logger.info("[PUSH] Нова підписка успішна!")
    return jsonify({"status": "ok"})

@app.post("/api/push/unsubscribe")
def unsubscribe():
    sub_to_remove = request.get_json()
    global subscriptions
    subscriptions = [s for s in subscriptions if s.get('endpoint') != sub_to_remove.get('endpoint')]
    save_subscriptions(subscriptions)
    return jsonify({"status": "ok"})

# --- ЕТАП 9: ВІДПРАВКА PUSH-ПОВІДОМЛЕННЯ ---
def send_launch_push():
    payload = json.dumps({"title": "Collaborative Grid", "body": "Новий користувач запустив застосунок!"})
    for sub in subscriptions:
        try:
            webpush(
                subscription_info=sub,
                data=payload,
                vapid_private_key=VAPID_PRIVATE_KEY,
                vapid_claims={"sub": "mailto:admin@example.com"}
            )
        except WebPushException as e:
            logger.error(f"Помилка відправки push: {e}")

@socketio.on('announce_launch')
def handle_announce_launch():
    """Спрацьовує, коли новий клієнт підключається"""
    send_launch_push()

@socketio.on('connect')
def handle_connect():
    stats = stats_cache.get_or_set('grid_stats', build_stats_snapshot)
    emit('grid_update', stats)

@socketio.on('cell_clicked')
def handle_cell_click(data):
    index, state = data.get('index'), data.get('state')
    if 0 <= index < TOTAL_CELLS:
        grid_state[index] = state
        stats_cache.delete('grid_stats')
        emit('grid_update', stats_cache.get_or_set('grid_stats', build_stats_snapshot), broadcast=True)

@socketio.on('fill_all')
def handle_fill_all():
    global grid_state
    grid_state = [True] * TOTAL_CELLS
    stats_cache.delete('grid_stats')
    emit('grid_update', stats_cache.get_or_set('grid_stats', build_stats_snapshot), broadcast=True)

if __name__ == "__main__":
    if not os.path.exists(SUBSCRIPTIONS_FILE): save_subscriptions([])
    socketio.run(app, debug=True, port=5000)