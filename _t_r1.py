import sys
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
from core import runtime_check as rc, tela_weights as tw
r = rc.run_all(exe=r"D:\ComfyUI\tela-work\pack\bin\tela.exe",
               comfy_python=r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\python_embeded\python.exe",
               pkg_root=r"D:\ComfyUI\tela-work\pack")
print("=== run_all 结构 ===")
print("keys:", list(r.keys()))
for it in r.get("items", []):
    print(" ", it)
