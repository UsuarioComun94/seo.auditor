"""Modo local: todo en una carpeta de tu computadora, sin GitHub ni Google.

Estructura de la carpeta de trabajo:
  clientes.csv                      los sitios (mismas columnas que la pestaña Clientes; spreadsheet_id no hace falta)
  panel.json                        Comparativa y Benchmark (una fila por sitio)
  sitios/<nombre>/libro.json        las mismas pestañas que la planilla del sitio (Resumen, Issues, Historico...)
  informes/                         los PDF

LocalStore y LocalPanel tienen la misma interfaz que SheetsPublisher y SheetsPanel, así que el motor
no distingue de dónde escribe y el estado entre corridas (nuevo / recurrente / resuelto) funciona igual.
"""

from __future__ import annotations

import csv
import json
import os
import re
import tempfile
from pathlib import Path

from .sheets import PublishError

CLIENTES_HEADER = ["nombre", "dominio", "modo", "autorizado", "max_urls", "delay_seconds", "render_js",
                   "comparar_googlebot", "robots_url", "search_console", "pagespeed", "activo", "notas", "meta_ads", "chatgpt_ads", "tiktok_ads", "google_ads"]


def safe_name(name: str) -> str:
    """Nombre apto para carpeta: sin separadores ni puntos iniciales."""
    cleaned = re.sub(r"[^\w.-]+", "_", name.strip(), flags=re.UNICODE).lstrip(".")
    return cleaned or "sitio"


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, path)          # escritura atómica: un corte no deja el libro a medias
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as exc:
        raise PublishError(f"no se pudo leer {path.name}: {exc}") from exc


class LocalWorkspace:
    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser()

    @property
    def clientes(self) -> Path:
        return self.root / "clientes.csv"

    @property
    def panel(self) -> Path:
        return self.root / "panel.json"

    def site_dir(self, name: str) -> Path:
        return self.root / "sitios" / safe_name(name)

    def book_path(self, name: str) -> Path:
        return self.site_dir(name) / "libro.json"

    def reports_dir(self) -> Path:
        return self.root / "informes"

    def init(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        if not self.clientes.exists():
            with self.clientes.open("w", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerow(CLIENTES_HEADER)

    def read_book(self, name: str) -> dict:
        return _read_json(self.book_path(name), {"tabs": {}})

    def sites(self) -> list[str]:
        base = self.root / "sitios"
        return sorted(p.name for p in base.iterdir() if (p / "libro.json").exists()) if base.exists() else []

    def read_panel(self) -> dict:
        return _read_json(self.panel, {})


class LocalStore:
    """Equivalente local de SheetsPublisher para un sitio."""

    def __init__(self, ws: LocalWorkspace, site: str, schema: dict):
        self.ws, self.site = ws, site
        self.tabs = {t["name"]: t for t in schema["tabs"]}

    def ensure_tabs(self) -> None:
        book = self.ws.read_book(self.site)
        for name, tab in self.tabs.items():
            book["tabs"].setdefault(name, {"columns": tab["columns"], "rows": []})
            book["tabs"][name]["columns"] = tab["columns"]
        _write_json(self.ws.book_path(self.site), book)

    def _rows(self, book: dict, tab: str) -> list[list]:
        return book["tabs"].get(tab, {}).get("rows", [])

    def read_previous(self, domain: str):
        from .state import parse_previous
        book = self.ws.read_book(self.site)
        return parse_previous(self._rows(book, "Issues"), self._rows(book, "Historico"), domain,
                              self.tabs["Issues"]["columns"], self.tabs["Historico"]["columns"],
                              self._rows(book, "Crawl"), self.tabs["Crawl"]["columns"])

    def write_all(self, tabs: dict[str, list[list]]) -> None:
        book = self.ws.read_book(self.site)
        for name, rows in tabs.items():
            tab = self.tabs[name]
            cur = book["tabs"].setdefault(name, {"columns": tab["columns"], "rows": []})
            if tab.get("write_mode", "append") == "replace":
                cur["rows"] = rows
            elif tab.get("write_mode", "append") == "append":
                cur["rows"] = cur["rows"] + rows
        book["updated"] = tabs.get("Resumen", [[None, ""]])[0][1] if tabs.get("Resumen") else ""
        _write_json(self.ws.book_path(self.site), book)


class LocalPanel:
    """Equivalente local de SheetsPanel: clientes.csv + panel.json."""

    def __init__(self, ws: LocalWorkspace, schema: dict):
        self.ws = ws
        self.tabs = {t["name"]: t for t in schema["panel"]["tabs"]}

    def ensure_tabs(self) -> None:
        self.ws.init()

    def read_clients(self):
        from .panel import parse_clients
        self.ws.init()
        with self.ws.clientes.open(newline="", encoding="utf-8-sig") as fh:
            values = list(csv.reader(fh))
        if len(values) < 2:
            raise PublishError(f"clientes.csv no tiene sitios: agregá una fila en {self.ws.clientes}")
        return parse_clients(values[0], values[1:], require_sheet=False)

    def upsert_comparativa(self, rows: list[dict]) -> None:
        self.upsert("Comparativa", rows)

    def upsert_benchmark(self, rows: list[dict]) -> None:
        self.upsert("Benchmark", rows)

    def upsert(self, tab: str, rows: list[dict]) -> None:
        columns = self.tabs[tab]["columns"]
        data = self.ws.read_panel()
        merged = {str(r[0]).strip().casefold(): r for r in data.get(tab, {}).get("rows", []) if r and str(r[0]).strip()}
        for new in rows:
            merged[new["nombre"].casefold()] = [("" if new.get(c) is None else new.get(c)) for c in columns]
        data[tab] = {"columns": columns, "rows": list(merged.values())}
        _write_json(self.ws.panel, data)
