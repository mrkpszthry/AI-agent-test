"""Indítás: python -m duo"""

import logging
import os
import sys
from pathlib import Path

import anthropic
import openai
from dotenv import load_dotenv

from . import cli
from .budget import Budget, BudgetError, CallLimit
from .providers import Astra, ModelError, Opus
from .skills import Skills
from .storage import save_json
from .team import CATEGORIES, Team
from .tools import build_tools

ROOT = Path(__file__).resolve().parent.parent
HELP = """\
Írd be a kérésed. A csapat eldönti, hogy egy modell válaszol, vagy a kettő együtt.

/duo <kérés>     mindkét modell dolgozzon rajta
/opus <kérés>    csak az Opus válaszoljon
/astra <kérés>   csak az Astra válaszoljon
/jo, /rossz      értékeld az utolsó választ; ebből tanulja, kinek adja a feladatot
/hosszu          több soros szöveg beillesztése
/gyujtes         új skillek keresése most
/allapot         mai fogyasztás, pontszámok, skillek, tanulságok
/uj              új beszélgetés
/kilepes         kilépés

A fájlokat a "munka" mappában kezeli."""


def approve(question: str) -> bool:
    try:
        return input(f"\n{question}\n  (i = igen, Enter = nem) > ").strip().lower() in ("i", "igen")
    except EOFError:
        return False


def status(team: Team, budget: Budget | CallLimit) -> str:
    lines = [budget.summary(), "Pontszámok:"]
    for key, scores in team.scores.items():
        lines.append(f"  {CATEGORIES.get(key, key)}: Opus {scores.get('opus', 0)}, Astra {scores.get('astra', 0)}")
    lines.append("Skillek: " + (", ".join(team.skills.installed()) or "még nincs"))
    lines += ["Tanulságok:", *(f"  - {x}" for x in team.lessons())]
    return "\n".join(lines)


def collect(team: Team, force: bool) -> None:
    failed = team.skills.refresh(force)
    if failed:
        print(f"Nem elérhető skillforrás: {', '.join(failed)}")
    if team.skills.new():
        print("Új skilleket találtam, a két modell válogat...")
        print(f"Telepítve: {team.collect_skills(approve)} új skill.")
    elif force:
        print("Nincs új skill a forrásokban.")


def read_long() -> str:
    print("Illeszd be a szöveget, majd egy új sorba írj egyetlen pontot.")
    lines = []
    while (line := input()) != ".":
        lines.append(line)
    return "\n".join(lines)


def process(line: str, team: Team, budget: Budget | CallLimit) -> None:
    command, _, rest = line.partition(" ")
    if command == "/hosszu":
        command, rest = "", read_long()
    if command in ("/duo", "/opus", "/astra"):
        rest = rest.strip()
        print(f"\n{team.handle(rest, command[1:])}" if rest else f"Írd a kérést is a parancs után: {command} ...")
    elif command in ("/jo", "/rossz"):
        print(team.feedback(command == "/jo"))
    elif command == "/gyujtes":
        collect(team, force=True)
    elif command == "/allapot":
        print(status(team, budget))
    elif command == "/uj":
        team.history = []
        save_json(team.history_file, [])
        print("Új beszélgetést kezdtünk.")
    elif command == "/segitseg" or (command.startswith("/") and "/" not in command[1:]):
        print(HELP)
    elif text := (rest if not command else line).strip():
        print(f"\n{team.handle(text)}")


def setting(name: str, default: str) -> str:
    return os.environ.get(name, "").strip() or default


def with_subscription(data: Path):
    """Előfizetéssel, a telepített Claude Code és Codex programon keresztül."""
    claude, codex = cli.find_claude(), cli.find_codex()
    missing = [n for n, p in (("Claude Code", claude), ("Codex", codex)) if not p]
    if missing:
        raise ValueError(f"Nincs telepítve: {', '.join(missing)}. A telepítést a README.md írja le.")
    limit = CallLimit(data / "hivasok.json", int(setting("DAILY_CALL_LIMIT", "100")))
    for args in (
        ("Claude", claude, cli.claude_login, ["auth", "login"]),
        ("ChatGPT (Codex)", codex, cli.codex_login, ["login"]),
    ):
        if problem := cli.ensure_login(*args, input):
            raise ValueError(problem)
    opus = cli.ClaudeCode(claude, setting("OPUS_MODEL", "claude-opus-5-6"), limit)
    astra = cli.Codex(codex, setting("ASTRA_MODEL", "gpt-6.3-astra"), limit)
    return opus, astra, limit


def with_api_keys(data: Path):
    missing = [k for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY") if not setting(k, "")]
    if missing:
        raise ValueError(f"Hiányzik a .env fájlból: {', '.join(missing)}")
    budget = Budget(data / "koltes.json", float(setting("DAILY_LIMIT_USD", "5").replace(",", ".")))
    opus = Opus(anthropic.Anthropic(), setting("OPUS_MODEL", "claude-opus-5-6"), budget)
    astra = Astra(openai.OpenAI(), setting("ASTRA_MODEL", "gpt-6.3-astra"), budget)
    return opus, astra, budget


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.ERROR, format="%(levelname)s %(message)s")
    load_dotenv(ROOT / ".env")
    try:
        data = ROOT / "data"
        mode = setting("MODE", "elofizetes").lower()
        if mode not in ("elofizetes", "api"):
            raise ValueError("A MODE értéke elofizetes vagy api lehet.")
        opus, astra, budget = (with_api_keys if mode == "api" else with_subscription)(data)
        skills = Skills(ROOT / "forrasok.txt", data)
        tools = build_tools(ROOT / "munka", skills, approve)
        team = Team(opus, astra, tools, skills, data, lambda text: print(f"  {text}"))
    except (ValueError, EOFError) as e:
        sys.exit(f"Nem tudok elindulni. {e}")

    print("Közös ügynök: Opus + Astra. Súgó: /segitseg\n")
    first = True
    while True:
        try:
            if first:
                first = False
                collect(team, force=False)
            line = input("\nTe> ").strip()
            if line == "/kilepes":
                return
            process(line, team, budget)
        except (ModelError, BudgetError) as e:
            print(e)
        except EOFError:
            return
        except KeyboardInterrupt:
            print("\nMegszakítva. Kilépés: /kilepes")
        except Exception:
            logging.exception("Váratlan hiba")


if __name__ == "__main__":
    main()
