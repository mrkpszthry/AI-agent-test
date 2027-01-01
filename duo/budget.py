"""Becsült napi költés és korlát."""

import threading
from datetime import date
from pathlib import Path

from .storage import load_json, save_json

# Dollár / millió token: bemenet, gyorsítótárból olvasott, gyorsítótárba írt, kimenet.
PRICES = {
    "claude-opus-5-6": (4, 0.20, 5, 20),
    "gpt-6.3-astra": (8, 0.40, 10, 40),
}
UNKNOWN = (10, 10, 12.5, 50)  # ismeretlen modellnél inkább felé tévedünk
LONG_ASTRA = (272_000, (16, 16, 20, 60))  # e fölött az egész Astra-kérés drágább


class BudgetError(Exception):
    pass


class Budget:
    def __init__(self, path: Path, limit: float):
        self.path = path
        self.limit = limit
        self._lock = threading.Lock()  # a két modell párhuzamosan is dolgozik
        self._data = load_json(path, {})

    def spent(self) -> float:
        return self._data.get(date.today().isoformat(), 0.0)

    def check(self) -> None:
        if self.spent() >= self.limit:
            raise BudgetError(
                f"Elértük a mai korlátot (becsült költés: {self.spent():.2f} $, korlát: {self.limit:.2f} $). "
                "A .env fájlban módosíthatod (DAILY_LIMIT_USD)."
            )

    def add(self, model: str, fresh: int, cached: int, written: int, output: int) -> None:
        prices = PRICES.get(model, UNKNOWN)
        if model.startswith("gpt-6.3-astra") and fresh + cached + written > LONG_ASTRA[0]:
            prices = LONG_ASTRA[1]
        cost = sum(n * p for n, p in zip((fresh, cached, written, output), prices, strict=True)) / 1e6
        with self._lock:
            today = date.today().isoformat()
            self._data[today] = self._data.get(today, 0.0) + cost
            save_json(self.path, self._data)
