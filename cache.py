from threading import Lock

class InMemoryCache:
    def __init__(self) -> None:
        self._values = {}
        self._lock = Lock() # Захист від одночасного доступу [cite: 70]

    def get(self, key, default=None):
        with self._lock:
            return self._values.get(key, default)

    def set(self, key, value):
        with self._lock:
            self._values[key] = value
            return value

    def delete(self, key):
        with self._lock:
            return self._values.pop(key, None)

    def clear(self):
        with self._lock:
            self._values.clear()

    def get_or_set(self, key, factory):
        """Отримати дані або обчислити їх, якщо кеш порожній [cite: 78-82]"""
        with self._lock:
            if key not in self._values:
                self._values[key] = factory()
            return self._values[key]