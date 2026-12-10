import json
from pathlib import Path
c = json.loads(Path(r"D:\ComfyUI\tela-launcher\launcher\config.json").read_text(encoding="utf-8"))
envs = c.get("environments") or []
print("environments type:", type(envs).__name__, "count:", len(envs))
for e in envs:
    print("\n--- id=%s name=%s ---" % (e.get("id"), e.get("name")))
    for k,v in e.items():
        if k in ("id","name"): continue
        if isinstance(v,(str,int,bool)) or v is None:
            print(f"   {k} = {v!r}")
        else:
            print(f"   {k} = <{type(v).__name__}>")
