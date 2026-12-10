import sys
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
from core.companion import tela_runtime as rt
g = rt.launch_options()
total = 0
for k, v in g.items():
    n = len(v.get("fields") or [])
    total += n
    print(f"[{k}] {v.get('title')}  ({n} 项)  source={v.get('source','')}")
    for f in (v.get("fields") or []):
        print(f"     - {f.get('key'):24s} {f.get('label','')}")
print()
print("总参数:", total, " 分组数:", len(g))
