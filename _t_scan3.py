import sys
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
from utils import env_scan
print("default_scan_roots():")
for r in env_scan.default_scan_roots(): print("   ", r)
print("\nscan D:/ComfyUI depth=3:")
for h in env_scan.scan_for_environments(["D:/ComfyUI"], max_depth=3):
    print("   ", h.get("comfyui_root"), "| main:", h.get("main_py_exists"))
print("\nscan D:/ depth=2:")
for h in env_scan.scan_for_environments(["D:/"], max_depth=2):
    print("   ", h.get("comfyui_root"))
