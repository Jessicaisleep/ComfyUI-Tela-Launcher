import sys, time, json
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
from core import runtime_check as rc
t0=time.time()
rep = rc.run_all(
    exe=r"D:\ComfyUI\tela-work\pack\bin\tela.exe",
    comfy_python=r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\python_embeded\python.exe",
    pkg_root=__import__("pathlib").Path(r"D:\ComfyUI\tela-launcher"),
)
el = time.time()-t0
print("elapsed %.2fs  ok=%s  blocking=%s" % (el, rep["ok"], rep["blocking"]))
print("summary:", rc.summarize(rep))
print()
for it in rep["items"]:
    flag = "OK  " if it["ok"] else ("FAIL" if it["required"] else "WARN")
    print(f"[{flag}] {it['name']:<20} {it['detail'][:88]}")
    if it["fix_hint"]: print(f"         -> {it['fix_hint'][:88]}")
