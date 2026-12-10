import json
from pathlib import Path
c = json.loads(Path(r"D:\ComfyUI\tela-launcher\launcher\config.json").read_text(encoding="utf-8"))
for k in ("launcher_update","announcement","update","resources"):
    if k in c: print(k, "=", json.dumps(c[k], ensure_ascii=False)[:400])
print("\nall top keys:", list(c.keys()))
