"""Skillek gyűjtése megbízható GitHub-repókból.

Csak a SKILL.md szövegét vesszük át, a mellékelt programokat soha. Telepíteni csak a felhasználó
jóváhagyásával lehet, és pontosan azt a szöveget telepítjük, amelyet a katalógus letöltött.
"""

import io
import logging
import re
import zipfile
from datetime import date
from pathlib import Path

import httpx2
import yaml

from .storage import load_json, read_text, save_json, write_text

log = logging.getLogger(__name__)

MAX_DOWNLOAD = 80_000_000
MAX_SKILL = 100_000
REPO = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*/[A-Za-z0-9_-][A-Za-z0-9._-]*")


def parse(text: str) -> str | None:
    """A skill leírása a fejlécből, vagy None, ha nem érvényes skill."""
    match = re.match(r"\ufeff?---\s*\n(.*?)\n---\s*(\n|$)", text, re.S)
    try:
        header = yaml.safe_load(match[1]) if match else None
    except yaml.YAMLError:
        return None
    description = header.get("description") if isinstance(header, dict) else None
    return " ".join(str(description).split()) if description else None


def extract(repo: str, archive: bytes) -> list[dict]:
    found = []
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for info in z.infolist():
            parts = info.filename.split("/")
            if parts[-1] != "SKILL.md" or len(parts) < 3 or info.file_size > MAX_SKILL:
                continue
            text = z.read(info).decode("utf-8", "replace").replace("\r\n", "\n")
            if description := parse(text):
                found.append({"id": f"{repo}:{'/'.join(parts[1:-1])}", "description": description, "text": text})
    return found


class Skills:
    def __init__(self, sources_file: Path, data_dir: Path, http: httpx2.Client | None = None):
        self.sources_file = sources_file
        self.folder = data_dir / "skills"
        self.catalog_file = data_dir / "katalogus.json"
        self.catalog = load_json(self.catalog_file, {"date": "", "skills": [], "offered": []})
        self._http = http or httpx2.Client(timeout=60, follow_redirects=True)

    def sources(self) -> list[str]:
        lines = [line.split("#")[0].strip() for line in read_text(self.sources_file).splitlines()]
        return [line for line in lines if REPO.fullmatch(line)]

    def refresh(self, force: bool = False) -> list[str]:
        """Naponta egyszer frissíti a katalógust; az elérhetetlen források nevét adja vissza."""
        today = date.today().isoformat()
        if self.catalog["date"] == today and not force:
            return []
        skills, failed = [], []
        for repo in self.sources():
            try:
                skills += extract(repo, self._download(repo))
            except (httpx2.HTTPError, zipfile.BadZipFile, ValueError) as e:
                log.info("Forrás: %s: %s", repo, e)
                failed.append(repo)
                skills += [s for s in self.catalog["skills"] if s["id"].startswith(f"{repo}:")]
        self.catalog |= {"skills": skills, "date": "" if failed else today}
        self._save()
        return failed

    def _download(self, repo: str) -> bytes:
        data = bytearray()
        with self._http.stream("GET", f"https://codeload.github.com/{repo}/zip/HEAD") as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) > MAX_DOWNLOAD:
                    raise ValueError("túl nagy letöltés")
        return bytes(data)

    def _path(self, skill_id: str) -> Path:
        return self.folder / (re.sub(r"[^A-Za-z0-9_-]+", "--", skill_id) + ".md")

    def installed(self) -> dict[str, str]:
        """Név -> leírás."""
        return {p.stem: parse(read_text(p)) or "" for p in sorted(self.folder.glob("*.md"))}

    def read(self, name: str) -> str:
        if name not in self.installed():
            raise ValueError(f"Nincs ilyen telepített skill: {name}")
        return read_text(self.folder / f"{name}.md")

    def available(self) -> list[dict]:
        return [s for s in self.catalog["skills"] if not self._path(s["id"]).exists()]

    def new(self) -> list[dict]:
        """Amit még nem ajánlottunk fel."""
        offered = set(self.catalog["offered"])
        return [s for s in self.available() if s["id"] not in offered]

    def mark_offered(self, skills: list[dict]) -> None:
        self.catalog["offered"] = sorted({*self.catalog["offered"], *(s["id"] for s in skills)})
        self._save()

    def find(self, skill_id: str) -> dict:
        for skill in self.catalog["skills"]:
            if skill["id"] == skill_id:
                return skill
        raise ValueError(f"Nincs ilyen skill a katalógusban: {skill_id}")

    def search(self, query: str) -> list[dict]:
        words = query.casefold().split()
        scored = [
            (sum(w in f"{s['id']} {s['description']}".casefold() for w in words), s) for s in self.available()
        ]
        return [s for score, s in sorted(scored, key=lambda x: -x[0]) if score][:10]

    def install(self, skill: dict) -> None:
        write_text(self._path(skill["id"]), skill["text"])

    def _save(self) -> None:
        save_json(self.catalog_file, self.catalog)
