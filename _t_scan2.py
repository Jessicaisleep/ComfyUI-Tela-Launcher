import sys, json
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
from utils import env_scan as es
r = es.scan_for_environments(es.default_scan_roots())
print("type:", type(r), "len:", len(r) if hasattr(r,'__len__') else 'n/a')
print(json.dumps(r, ensure_ascii=False, indent=1)[:2000])
