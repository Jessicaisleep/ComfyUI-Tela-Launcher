import sys
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
from core import tela_weights as tw
cm = r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\ComfyUI\models"
r = tw.check(r"D:\ComfyUI\tela-work\pack", cm)
print("=== comfy_models 传入 ===")
print("roots:", r.get("roots"))
for it in r["items"]:
    print(f"  {it['id']:26s} dl={str(it['downloaded']):5s} {it.get('path','')[:70]}")
print()
print("missing_required:", r["missing_required"])
print("total_missing GB:", round((r["total_missing_bytes"] or 0)/1024**3,1))
