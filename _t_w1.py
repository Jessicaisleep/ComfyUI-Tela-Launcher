import sys
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
from core import tela_weights as tw
print("=== check 签名 ===")
import inspect
print(inspect.signature(tw.check))
print()
r = tw.check(r"D:\ComfyUI\tela-work\pack", None)
print("=== comfy_models=None ==")
print("keys:", list(r.keys()))
for it in r["items"]:
    print(f"  {it['id']:28s} downloaded={it['downloaded']}  path={it.get('path','')[:60]}")
