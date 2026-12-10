import sys, json
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
from core import tela_weights as tw
rep = tw.check(
    pkg_root=r"D:\ComfyUI\tela-work\pack",
    comfy_models=r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\ComfyUI\models",
)
print("ok=%s  missing_required=%s" % (rep["ok"], rep["missing_required"]))
print("roots:", rep["roots"])
print("total missing bytes: %.1f GB" % (rep["total_missing_bytes"]/1024**3))
print()
for it in rep["items"]:
    mark = "✔" if it["downloaded"] else ("✗" if it["required"] else "·")
    print(f"{mark} {it['name']:<32} {it['size_text']:>8}  {it['match'] or '-'}")
    if it["downloaded"]: print(f"     -> {it['path']}")
