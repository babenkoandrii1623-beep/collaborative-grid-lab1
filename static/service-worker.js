// Оновлюємо версію для перевірки (Етап 5)
const CACHE_NAME = "grid-shell-v4";

const APP_SHELL = [
    "/",
    "/static/styles.css",
    "/static/app.js",
    "/static/manifest.json",
    "/static/icon-192.png",
    "https://cdn.socket.io/4.7.2/socket.io.min.js"
];

// Інсталяція (без змін з попереднього етапу)
self.addEventListener("install", (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL))
    );
});

// Активація та очищення старого кешу
self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys().then((keys) =>
            Promise.all(
                keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))
            )
        )
    );
    // Примусово змушуємо всі відкриті вкладки працювати з новим SW (Етап 5)
    return self.clients.claim();
});

// ПРИМУСОВА АКТИВАЦІЯ через повідомлення (Етап 5)
self.addEventListener("message", (event) => {
    if (event.data && event.data.type === "SKIP_WAITING") {
        console.log("[SW] Отримано команду SKIP_WAITING. Активація...");
        self.skipWaiting();
    }
});

self.addEventListener("fetch", (event) => {
    const requestUrl = new URL(event.request.url);
    if (event.request.method !== "GET" || requestUrl.pathname.startsWith("/api/")) {
        event.respondWith(fetch(event.request));
        return;
    }

    event.respondWith(
        caches.match(event.request).then((response) => response || fetch(event.request))
    );
});
self.addEventListener("push", (event) => {
    const payload = event.data ? event.data.json() : { title: "Grid", body: "Оновлення" };
    
    event.waitUntil(
        self.registration.showNotification(payload.title, {
            body: payload.body,
            icon: "/static/icon-192.png",
            tag: "grid-launch"
        })
    );
});
