"""Az ügynök eszközei. Parancsot nem futtat, és csak a munkamappába ír."""

from collections.abc import Callable
from pathlib import Path

from anthropic import beta_tool

from .skills import Skills
from .storage import write_text

MAX_READ = 200_000


def build_tools(workspace: Path, skills: Skills, approve: Callable[[str], bool]) -> tuple[list, list]:
    """(csak olvasó eszközök, módosító eszközök)"""
    workspace.mkdir(parents=True, exist_ok=True)
    root = workspace.resolve()

    def inside(name: str) -> Path:
        path = (root / name).resolve()
        if path == root or not path.is_relative_to(root):
            raise ValueError("Csak a munkamappán belüli fájl érhető el.")
        return path

    @beta_tool
    def list_files() -> str:
        """Felsorolja a munkamappa fájljait."""
        files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
        return "\n".join(files[:500]) or "(üres)"

    @beta_tool
    def read_file(path: str) -> str:
        """Beolvas egy szövegfájlt a munkamappából.

        Args:
            path: A fájl útvonala a munkamappán belül.
        """
        file = inside(path)
        if not file.is_file():
            raise ValueError("Nincs ilyen fájl.")
        if file.stat().st_size > MAX_READ:
            raise ValueError("Túl nagy fájl.")
        return file.read_text(encoding="utf-8-sig")

    @beta_tool
    def read_skill(name: str) -> str:
        """Megmutatja egy telepített skill teljes útmutatóját. Olvasd el, mielőtt hozzá illő feladatba kezdesz.

        Args:
            name: A skill neve a telepített skillek listájából.
        """
        return skills.read(name)

    @beta_tool
    def search_skills(query: str) -> str:
        """Még nem telepített skilleket keres a katalógusban.

        Args:
            query: Angol kulcsszavak, mert a leírások többsége angol.
        """
        return "\n".join(f"{s['id']}: {s['description'][:300]}" for s in skills.search(query)) or "Nincs találat."

    @beta_tool
    def write_file(path: str, content: str) -> str:
        """Szövegfájlt ment a munkamappába. Meglévő fájl felülírását a felhasználó hagyja jóvá.

        Args:
            path: A fájl útvonala a munkamappán belül.
            content: A fájl teljes tartalma.
        """
        file = inside(path)
        if file.exists() and not approve(f"Felülírhatom ezt a fájlt? {file.relative_to(root)}"):
            return "A felhasználó nem engedélyezte a felülírást."
        write_text(file, content)
        return f"Elmentve: {file.relative_to(root)}"

    @beta_tool
    def install_skill(id: str, reason: str) -> str:
        """Skill telepítését javasolja; a felhasználó dönt róla. Csak valóban hasznos skillre használd.

        Args:
            id: A skill azonosítója a search_skills találataiból.
            reason: Egy mondat arról, mire lesz jó.
        """
        skill = skills.find(id)
        if not approve(f"Telepítsem ezt a skillt? {skill['id']}\n  Leírása: {skill['description'][:300]}\n  Miért: {reason}"):
            return "A felhasználó nem kérte."
        skills.install(skill)
        return f"Telepítve. Az útmutatója:\n{skill['text']}"

    return [list_files, read_file, read_skill, search_skills], [write_file, install_skill]
