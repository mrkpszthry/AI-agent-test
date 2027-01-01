"""A claude és a codex program helyett: feljegyzi a hívást, és a soron következő választ adja."""

import json
import os
import sys
from pathlib import Path

here = Path(os.environ["FAKE_DIR"])
name, args = sys.argv[1], sys.argv[2:]
if args[:2] in (["auth", "status"], ["login", "status"]):
    print((here / f"{name}.status").read_text())
    sys.exit()
if args in (["auth", "login"], ["login"]):
    (here / f"{name}.status").write_text((here / f"{name}.after").read_text())
    sys.exit()
system = Path("system.txt")
record = {
    "args": args,
    "input": sys.stdin.buffer.read().decode("utf-8"),
    "system": system.read_text(encoding="utf-8") if system.exists() else "",
    "keys": [k for k in os.environ if k.endswith("_API_KEY")],
    "files": sorted(p.name for p in Path().iterdir()),
}
with (here / f"{name}.log").open("a", encoding="utf-8") as f:
    f.write(json.dumps(record) + "\n")
replies = json.loads((here / f"{name}.replies").read_text())
reply = replies.pop(0) if replies else {"error": "usage limit reached"}
(here / f"{name}.replies").write_text(json.dumps(replies))
failed = isinstance(reply, dict) and "error" in reply
if name == "claude":
    out = {"is_error": failed, "result": reply["error"] if failed else json.dumps(reply)}
    if "--json-schema" in args and not failed:
        out["structured_output"] = reply
    elif not failed:
        out["result"] = reply
    print(json.dumps(out))
elif failed:
    print(json.dumps({"type": "error", "message": "Reconnecting"}))
    print(json.dumps({"type": "turn.failed", "error": {"message": reply["error"]}}))
else:
    Path("answer.txt").write_text(reply if isinstance(reply, str) else json.dumps(reply), encoding="utf-8")
sys.exit(1 if failed else 0)
