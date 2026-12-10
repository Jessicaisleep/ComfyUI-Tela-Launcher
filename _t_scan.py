import sys
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
from utils import env_scan as es
import inspect
print("funcs:", [n for n,_ in inspect.getmembers(es, inspect.isfunction)])
print()
roots = es.default_scan_roots()
print("default_scan_roots:", roots)
print()
found = es.scan(roots) if hasattr(es, "scan") else None
print("scan ->", type(found))
import json
print(json.dumps(found, ensure_ascii=False, indent=1)[:1500])
