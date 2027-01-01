"""A két modell előfizetéssel: a gépre telepített Claude Code-ot és Codexet hívja, API-kulcs nélkül.

Mindkettőt a saját eszközei nélkül indítjuk (a webes keresés kivételével), ezért se parancsot nem futtatnak, se
fájlhoz nem férnek hozzá. Az ügynök eszközeit szövegesen kérik, és azokat ez a program hajtja végre.
"""

import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .budget import CallLimit
from .providers import ModelError, run_tool

log = logging.getLogger(__name__)

MAX_ROUNDS = 10
TIMEOUT = 900
# Ha ezek be vannak állítva, a programok előfizetés helyett API-díjat számolnának fel.
KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN")
STEP = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "calls": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"tool": {"type": "string"}, "arguments": {"type": "string"}},
                "required": ["tool", "arguments"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["answer", "calls"],
    "additionalProperties": False,
}
PROTOCOL = """\
Az alábbi eszközöket használhatod. Ha szükséged van valamelyikre, sorold fel a calls listában (tool: a neve, \
arguments: a paraméterei JSON-szövegként), az answer pedig legyen üres; a következő körben megkapod az eredményt. \
Ha nincs több eszközre szükséged, a calls legyen üres, és az answer mezőbe írd a teljes, végleges választ. Más módon \
ne próbálj fájlt elérni.

Eszközök:
"""


def clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in KEYS}


def locate(name: str, *fallbacks: Path) -> str | None:
    """A friss telepítés csak új ablakban kerül a PATH-ba, ezért a szokásos helyén is megnézzük."""
    return shutil.which(name) or next((str(p) for p in fallbacks if p.is_file()), None)


def find_claude() -> str | None:
    return locate("claude", Path.home() / ".local/bin/claude.exe", Path.home() / ".local/bin/claude")


def find_codex() -> str | None:
    local = os.environ.get("LOCALAPPDATA")
    return locate("codex", *([Path(local) / "Programs/OpenAI/Codex/bin/codex.exe"] if local else []))


def transcript(messages: list[dict]) -> str:
    who = {"user": "Felhasználó", "assistant": "Te"}
    return "\n\n".join(f"=== {who[m['role']]} ===\n{m['content']}" for m in messages)


class CliModel:
    key = label = ""

    def __init__(self, program: str, model: str, limit: CallLimit):
        self.program, self.model, self.limit = program, model, limit

    def ask(self, system, messages, tools=(), web=False, schema=None, effort="medium") -> str:
        prompt = transcript(messages)
        if schema or not tools:
            return self._call(system, prompt, web, schema, effort)
        by_name = {t.name: t for t in tools}
        specs = [t.to_dict() for t in tools]
        system += "\n\n" + PROTOCOL + "\n".join(
            f"- {s['name']}: {s['description']}\n  Paraméterek: {json.dumps(s['input_schema'], ensure_ascii=False)}"
            for s in specs
        )
        for _ in range(MAX_ROUNDS):
            try:
                step = json.loads(self._call(system, prompt, web, STEP, effort))
                answer, calls = step["answer"], [(c["tool"], c["arguments"]) for c in step["calls"]]
            except (ValueError, KeyError, TypeError) as e:
                raise ModelError(f"{self.label} hibás formában válaszolt.") from e
            if not calls:
                return answer.strip()
            for name, arguments in calls:
                result, _ = run_tool(by_name, name, arguments or "{}")
                prompt += f"\n\n=== Eszközhívás: {name} {arguments} ===\n{result}"
        raise ModelError(f"{self.label}: túl sok lépés kellett volna, ezért leállt.")

    def _call(self, system: str, prompt: str, web: bool, schema: dict | None, effort: str) -> str:
        self.limit.check()
        self.limit.add(self.label)
        # Üres ideiglenes mappában fut, így a modell a gép egyetlen fájlját sem látja maga körül.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            return self._run(Path(folder), system, prompt, web, schema, effort)

    def _run(self, folder, system, prompt, web, schema, effort) -> str:
        raise NotImplementedError

    def _execute(self, args: list[str], folder: Path, text: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                [self.program, *args], input=text, cwd=folder, env=clean_env(), timeout=TIMEOUT,
                capture_output=True, encoding="utf-8", errors="replace",
            )
        except subprocess.TimeoutExpired as e:
            raise ModelError(f"{self.label} nem válaszolt {TIMEOUT // 60} perc alatt.") from e
        except OSError as e:
            raise ModelError(f"{self.label}: nem indítható el ({self.program}).") from e

    def _fail(self, message: str) -> ModelError:
        return ModelError(f"{self.label} hibát jelzett: {' '.join(message.split())[:400] or 'ismeretlen ok'}")


class ClaudeCode(CliModel):
    key, label = "opus", "Opus"

    def _run(self, folder, system, prompt, web, schema, effort):
        (folder / "system.txt").write_text(system, encoding="utf-8")
        args = [
            "-p", "--model", self.model, "--effort", effort, "--output-format", "json",
            "--system-prompt-file", "system.txt", "--safe-mode", "--strict-mcp-config", "--no-session-persistence",
            "--tools", "WebSearch" if web else "",
        ]
        if web:
            args += ["--allowedTools", "WebSearch"]
        if schema:
            args += ["--json-schema", json.dumps(schema, separators=(",", ":"))]
        done = self._execute(args, folder, prompt)
        try:
            data = json.loads(done.stdout)
        except ValueError:
            raise self._fail(done.stderr or done.stdout) from None
        if data.get("is_error") or done.returncode:
            raise self._fail(str(data.get("result") or data.get("subtype") or done.stderr))
        if schema:
            if data.get("structured_output") is None:
                raise ModelError(f"{self.label} hibás formában válaszolt.")
            return json.dumps(data["structured_output"], ensure_ascii=False)
        return str(data.get("result", "")).strip()


class Codex(CliModel):
    key, label = "astra", "Astra"
    OFF = ("shell_tool", "unified_exec", "apps", "plugins", "image_generation", "view_image")

    def _run(self, folder, system, prompt, web, schema, effort):
        args = [
            "exec", "--model", self.model, "--effort", effort, "--sandbox", "read-only", "--json",
            "--ignore-user-config", "--ignore-rules", "--ephemeral", "--skip-git-repo-check",
            "--web-search", "live" if web else "disabled", "-o", "answer.txt",
        ]
        for feature in self.OFF:
            args += ["--disable", feature]
        if schema:
            (folder / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
            args += ["--output-schema", "schema.json"]
        done = self._execute([*args, "-"], folder, f"{system}\n\n{prompt}")
        answer = folder / "answer.txt"
        text = answer.read_text(encoding="utf-8").strip() if answer.exists() else ""
        if done.returncode or not text:
            raise self._fail(self._error(done.stdout) or done.stderr)
        return text

    @staticmethod
    def _error(output: str) -> str:
        """Az utolsó hibaüzenet a soronkénti JSON-eseményekből."""
        found = ""
        for line in output.splitlines():
            try:
                event = json.loads(line)
                found = event.get("message") or (event.get("error") or {}).get("message") or found
            except (ValueError, AttributeError):
                continue
        return str(found)


# --- bejelentkezés ---


def claude_login(program: str) -> str:
    """"ok", "nincs" vagy "kulcs" (bejelentkezve, de nem előfizetéssel)"""
    try:
        status = json.loads(_output([program, "auth", "status"]))
    except ValueError:
        return "nincs"
    if not status.get("loggedIn"):
        return "nincs"
    return "ok" if status.get("authMethod") in ("claude.ai", "oauth_token") else "kulcs"


def codex_login(program: str) -> str:
    text = _output([program, "login", "status"]).lower()
    if "not logged in" in text or "logged in" not in text:
        return "nincs"
    return "ok" if "chatgpt" in text else "kulcs"


def _output(command: list[str]) -> str:
    try:
        done = subprocess.run(
            command, env=clean_env(), timeout=60, capture_output=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        log.info("%s: %s", command, e)
        return ""
    # a Codex a hibakimenetre írja az állapotot
    return done.stdout or done.stderr


def ensure_login(name: str, program: str, check, login: list[str], ask) -> str | None:
    """Szükség esetén elindítja a bejelentkezést. Hibaüzenetet ad vissza, vagy None, ha rendben van."""
    state = check(program)
    if state == "nincs":
        ask(f"{name}: be kell jelentkezned az előfizetéses fiókoddal. Enter után megnyílik a böngésző. ")
        subprocess.run([program, *login], env=clean_env(), check=False)
        state = check(program)
    if state == "nincs":
        return f"{name}: nem sikerült a bejelentkezés. Indítsd el újra a programot."
    if state == "kulcs":
        return (
            f"{name}: nem előfizetéssel vagy bejelentkezve, ezért külön díjat számolna fel. Jelentkezz ki belőle "
            "(claude auth logout, illetve codex logout), és indítsd el újra ezt a programot."
        )
    return None
