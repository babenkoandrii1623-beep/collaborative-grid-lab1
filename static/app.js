const socket = io();
const gridContainer = document.getElementById("grid-container");
const totalCells = 6000;
const rows = 60;
const cols = 100;

const exportStartBtn = document.getElementById("export-start-btn");
const exportRefreshBtn = document.getElementById("export-refresh-btn");
const exportDownloadLink = document.getElementById("export-download-link");
const exportStatusNode = document.getElementById("export-status");
const exportTaskIdNode = document.getElementById("export-task-id");
const exportUpdatedAtNode = document.getElementById("export-updated-at");
const exportArtifactNode = document.getElementById("export-artifact");
const exportMessageNode = document.getElementById("export-message");

const exportStates = new Set(["PENDING", "STARTED", "SUCCESS", "FAILURE", "RETRY"]);
let currentExportStatusUrl = null;

function createGrid() {
    gridContainer.innerHTML = "";
    gridContainer.style.gridTemplateColumns = `repeat(${cols}, 15px)`;

    for (let i = 0; i < totalCells; i += 1) {
        const cell = document.createElement("div");
        cell.className = "cell";
        cell.id = `cell-${i}`;
        cell.addEventListener("click", () => {
            const isActive = cell.classList.contains("active");
            socket.emit("cell_clicked", { index: i, state: !isActive });
        });
        gridContainer.appendChild(cell);
    }

    socket.emit("announce_launch");
}

createGrid();

socket.on("grid_update", (data) => {
    data.cells.forEach((state, index) => {
        const cell = document.getElementById(`cell-${index}`);
        if (cell) {
            cell.classList.toggle("active", Boolean(state));
        }
    });

    document.getElementById("stat-total").textContent = totalCells;
    document.getElementById("stat-filled").textContent = data.active_count;
    document.getElementById("stat-percent").textContent = (
        (data.active_count / totalCells) *
        100
    ).toFixed(2);
    document.getElementById("stat-entropy").textContent = data.entropy || "0.0000";
});

document.getElementById("fill-btn").addEventListener("click", () => {
    socket.emit("fill_all");
});

function setExportStatus(status) {
    const normalizedStatus = exportStates.has(status) ? status : "PENDING";
    exportStatusNode.textContent = normalizedStatus;
    exportStatusNode.className = `export-status status-${normalizedStatus.toLowerCase()}`;
    exportRefreshBtn.disabled = !currentExportStatusUrl;
}

function getFileName(path) {
    if (!path) {
        return "-";
    }
    return path.split(/[\\/]/).pop() || path;
}

function setExportControlsBusy(isBusy) {
    exportStartBtn.disabled = isBusy;
    exportRefreshBtn.disabled = isBusy || !currentExportStatusUrl;
}

function updateExportPanel(data) {
    const metadata = data.metadata || {};
    currentExportStatusUrl = data.status_url || currentExportStatusUrl;

    exportTaskIdNode.textContent = data.task_id || "-";
    exportUpdatedAtNode.textContent = metadata.updated_at || "-";
    exportArtifactNode.textContent = getFileName(metadata.artifact_path);
    exportMessageNode.textContent =
        metadata.error_message ||
        (data.reused ? "Повторно використано попередній результат" : "-");

    if (data.status === "SUCCESS" && data.download_url) {
        exportDownloadLink.href = data.download_url;
        exportDownloadLink.classList.remove("hidden");
    } else {
        exportDownloadLink.removeAttribute("href");
        exportDownloadLink.classList.add("hidden");
    }

    setExportStatus(data.status);
}

async function readJsonResponse(response) {
    try {
        return await response.json();
    } catch (error) {
        return {
            error: "Некоректна відповідь сервера",
        };
    }
}

async function startExport() {
    setExportControlsBusy(true);
    exportMessageNode.textContent = "Запит на запуск...";

    try {
        const response = await fetch("/api/exports", { method: "POST" });
        const data = await readJsonResponse(response);
        if (data.task_id) {
            updateExportPanel(data);
        }
        if (!response.ok) {
            throw new Error(data.metadata?.error_message || data.error || "Помилка запуску");
        }
    } catch (error) {
        setExportStatus("FAILURE");
        exportMessageNode.textContent = error.message;
    } finally {
        setExportControlsBusy(false);
    }
}

async function refreshExportStatus() {
    if (!currentExportStatusUrl) {
        return;
    }

    setExportControlsBusy(true);
    exportMessageNode.textContent = "Перевірка статусу...";

    try {
        const response = await fetch(currentExportStatusUrl, { cache: "no-store" });
        const data = await readJsonResponse(response);
        if (!response.ok) {
            throw new Error(data.error || "Помилка перевірки статусу");
        }
        updateExportPanel(data);
    } catch (error) {
        setExportStatus("FAILURE");
        exportMessageNode.textContent = error.message;
    } finally {
        setExportControlsBusy(false);
    }
}

exportStartBtn.addEventListener("click", startExport);
exportRefreshBtn.addEventListener("click", refreshExportStatus);
setExportStatus("PENDING");

function urlBase64ToUint8Array(base64String) {
    const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
    const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
    const rawData = window.atob(base64);
    const outputArray = new Uint8Array(rawData.length);
    for (let i = 0; i < rawData.length; i += 1) {
        outputArray[i] = rawData.charCodeAt(i);
    }
    return outputArray;
}

function updateNetworkState() {
    const net = document.getElementById("network-status");
    if (navigator.onLine) {
        net.textContent = "Online";
        net.style.color = "#168a52";
    } else {
        net.textContent = "Offline";
        net.style.color = "#dc2626";
    }
}

if ("serviceWorker" in navigator) {
    navigator.serviceWorker
        .register("/service-worker.js")
        .then(async (reg) => {
            document.getElementById("sw-state").textContent = "Активовано (PWA)";
            document.getElementById("sw-state").style.color = "#168a52";

            const sub = await reg.pushManager.getSubscription();
            updatePushUI(sub);
        })
        .catch(() => {
            document.getElementById("sw-state").textContent = "Помилка";
            document.getElementById("sw-state").style.color = "#dc2626";
        });
}

window.addEventListener("online", updateNetworkState);
window.addEventListener("offline", updateNetworkState);
updateNetworkState();

function updatePushUI(subscription) {
    const stateNode = document.getElementById("push-state");
    const btn = document.getElementById("push-btn");
    if (subscription) {
        stateNode.textContent = "Активна";
        btn.textContent = "Вимкнути сповіщення";
        btn.style.background = "#dc2626";
    } else {
        stateNode.textContent = "Відсутня";
        btn.textContent = "Увімкнути сповіщення";
        btn.style.background = "#2563eb";
    }
}

document.getElementById("push-btn").addEventListener("click", async () => {
    const reg = await navigator.serviceWorker.ready;
    const existingSub = await reg.pushManager.getSubscription();

    try {
        if (existingSub) {
            await existingSub.unsubscribe();
            await fetch("/api/push/unsubscribe", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(existingSub),
            });
            updatePushUI(null);
        } else {
            const res = await fetch("/api/push/public-key");
            const { publicKey } = await res.json();

            const sub = await reg.pushManager.subscribe({
                userVisibleOnly: true,
                applicationServerKey: urlBase64ToUint8Array(publicKey),
            });

            await fetch("/api/push/subscribe", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(sub),
            });
            updatePushUI(sub);
        }
    } catch (err) {
        console.error("Push error:", err);
    }
});
