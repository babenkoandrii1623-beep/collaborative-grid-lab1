const socket = io();
const container = document.getElementById("grid-container");

const updateStatsUI = (stats) => {
    if (!stats) return;
    document.getElementById("stat-total").textContent = stats.total;
    document.getElementById("stat-filled").textContent = stats.filled;
    document.getElementById("stat-percent").textContent = stats.percent.toFixed(2); // [cite: 125, 131]
    document.getElementById("stat-entropy").textContent = stats.entropy.toFixed(4); // [cite: 132]
};

const getCellId = (row, col) => `cell-${row}-${col}`;

socket.on("state_init", (payload) => {
    const { rows, cols, active, stats } = payload;
    container.innerHTML = ""; 
    container.style.gridTemplateColumns = `repeat(${cols}, 15px)`;

    for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
            const cell = document.createElement("button");
            cell.className = "cell";
            cell.id = getCellId(r, c);
            cell.addEventListener("click", () => socket.emit("toggle_cell", { row: r, col: c }));
            container.appendChild(cell);
        }
    }
    active.forEach(pos => {
        const cell = document.getElementById(getCellId(pos.row, pos.col));
        if (cell) cell.classList.add("active");
    });
    updateStatsUI(stats);
});

socket.on("cell_updated", (payload) => {
    const { row, col, state } = payload;
    const cell = document.getElementById(getCellId(row, col));
    if (cell) state === 1 ? cell.classList.add("active") : cell.classList.remove("active");
});

socket.on("stats_updated", (newStats) => updateStatsUI(newStats));

document.getElementById("fill-btn").addEventListener("click", () => socket.emit("fill_all"));