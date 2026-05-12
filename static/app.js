// --- 1. НАЛАШТУВАННЯ ТА ПІДКЛЮЧЕННЯ ---
const socket = io();
const gridContainer = document.getElementById('grid-container');
const totalCells = 6000; // Кількість клітинок з вашої роботи
const rows = 60; 
const cols = 100;

// Функція для створення сітки при завантаженні (щоб вона не зникала)
function createGrid() {
    gridContainer.innerHTML = ''; // Очищуємо перед створенням
    gridContainer.style.gridTemplateColumns = `repeat(${cols}, 15px)`;
    
    for (let i = 0; i < totalCells; i++) {
        const cell = document.createElement('div');
        cell.className = 'cell';
        cell.id = `cell-${i}`;
        // Додаємо обробник кліку для кожної клітинки
        cell.addEventListener('click', () => {
            const isActive = cell.classList.contains('active');
            socket.emit('cell_clicked', { index: i, state: !isActive });
        });
        gridContainer.appendChild(cell);
    }

    // Етап 9: Сповіщаємо сервер про запуск нового клієнта 
    socket.emit('announce_launch');
}

// Викликаємо створення сітки негайно
createGrid();

// --- 2. ЛОГІКА SOCKET.IO (СИНХРОНІЗАЦІЯ ТА СТАТИСТИКА) ---
socket.on('grid_update', (data) => {
    // Оновлення стану клітинок
    data.cells.forEach((state, index) => {
        const cell = document.getElementById(`cell-${index}`);
        if (cell) {
            state ? cell.classList.add('active') : cell.classList.remove('active');
        }
    });

    // Оновлення статистики
    document.getElementById('stat-total').textContent = totalCells;
    document.getElementById('stat-filled').textContent = data.active_count;
    document.getElementById('stat-percent').textContent = ((data.active_count / totalCells) * 100).toFixed(2);
    document.getElementById('stat-entropy').textContent = data.entropy || "0.0000";
});

// Обробка кнопки "Заповнити все поле"
document.getElementById('fill-btn').addEventListener('click', () => {
    socket.emit('fill_all');
});

// --- 3. PWA ТА PUSH-СПОТВІЩЕННЯ (ЕТАП 8 ТА 9) ---

// Допоміжна функція для ключа
function urlBase64ToUint8Array(base64String) {
    const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
    const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
    const rawData = window.atob(base64);
    const outputArray = new Uint8Array(rawData.length);
    for (let i = 0; i < rawData.length; ++i) {
        outputArray[i] = rawData.charCodeAt(i);
    }
    return outputArray;
}

// Реєстрація Service Worker та оновлення статусів
if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/service-worker.js").then(async (reg) => {
        document.getElementById('sw-state').textContent = "Активовано (PWA)";
        document.getElementById('sw-state').style.color = "#28a745";
        
        const sub = await reg.pushManager.getSubscription();
        updatePushUI(sub);
    });
}

// Моніторинг мережі
window.addEventListener('online', () => {
    const net = document.getElementById('network-status');
    net.textContent = "Online";
    net.style.color = "#28a745";
});
window.addEventListener('offline', () => {
    const net = document.getElementById('network-status');
    net.textContent = "Offline";
    net.style.color = "#dc3545";
});

function updatePushUI(subscription) {
    const stateNode = document.getElementById("push-state");
    const btn = document.getElementById("push-btn");
    if (subscription) {
        stateNode.textContent = "Активна";
        btn.textContent = "Вимкнути сповіщення";
        btn.style.background = "#dc3545";
    } else {
        stateNode.textContent = "Відсутня";
        btn.textContent = "Увімкнути сповіщення";
        btn.style.background = "#007bff";
    }
}

// Логіка кнопки сповіщень
document.getElementById("push-btn").addEventListener("click", async () => {
    const reg = await navigator.serviceWorker.ready;
    const existingSub = await reg.pushManager.getSubscription();

    try {
        if (existingSub) {
            await existingSub.unsubscribe();
            await fetch("/api/push/unsubscribe", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(existingSub)
            });
            updatePushUI(null);
        } else {
            const res = await fetch("/api/push/public-key");
            const { publicKey } = await res.json();

            const sub = await reg.pushManager.subscribe({
                userVisibleOnly: true,
                applicationServerKey: urlBase64ToUint8Array(publicKey)
            });

            await fetch("/api/push/subscribe", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(sub)
            });
            updatePushUI(sub);
        }
    } catch (err) {
        console.error("Помилка Push:", err);
    }
});