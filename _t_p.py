import json, sys
from pathlib import Path
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
# config 读取路径
import core.config as cfgmod
print("config module file:", cfgmod.__file__)
try:
    from core.companion import registry, spec
    print("specs:", [s.id for s in registry.all_specs()])
except Exception as e:
    print("registry err:", e)
