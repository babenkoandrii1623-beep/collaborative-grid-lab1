const socket = io();
const container = document.getElementById("grid-container");

// Створюємо унікальний ID для кожної клітинки, щоб легко її знаходити
const getCellId = (row, col) => `cell-${row}-${col}`;

// Початкова ініціалізація сітки
socket.on("state_init", (payload) => {
    const { rows, cols, active } = payload;
    container.innerHTML = ""; 
    container.style.gridTemplateColumns = `repeat(${cols}, 15px)`;

    for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
            const cell = document.createElement("button");
            cell.className = "cell";
            cell.id = getCellId(r, c);
            
            // При кліку тільки відправляємо подію, самі не фарбуємо! [cite: 18]
            cell.addEventListener("click", () => {
                socket.emit("toggle_cell", { row: r, col: c });
            });

            container.appendChild(cell);
        }
    }

    // Зафарбовуємо ті, що вже активні в базі сервера
    active.forEach(pos => {
        const cell = document.getElementById(getCellId(pos.row, pos.col));
        if (cell) cell.classList.add("active");
    });
});

// ОБРОБКА ОНОВЛЕННЯ (саме тут змінюється колір) [cite: 15, 29]
socket.on("cell_updated", (payload) => {
    const { row, col, state } = payload;
    const cell = document.getElementById(getCellId(row, col));
    
    if (cell) {
        if (state === 1) {
            cell.classList.add("active"); // Фарбуємо в синій
        } else {
            cell.classList.remove("active"); // Повертаємо білий
        }
    }
});

socket.on("server_error", (payload) => {
    console.error("Помилка від сервера:", payload.message);
});