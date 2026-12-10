import json
from pathlib import Path
p = Path(r"D:\ComfyUI\tela-launcher\launcher\config.json")
c = json.loads(p.read_text(encoding="utf-8"))
print("paths:", json.dumps(c.get("paths"), ensure_ascii=False, indent=1))
print("\nactive_env_id:", c.get("active_env_id"))
envs = c.get("environments") or {}
print("environments:", list(envs.keys()))
for k,v in envs.items():
    print(f"  {k}: {json.dumps({kk:vv for kk,vv in v.items() if 'path' in kk or 'root' in kk or kk=='name'}, ensure_ascii=False)}")
