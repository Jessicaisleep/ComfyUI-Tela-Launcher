import sys, os
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtWidgets
app = QtWidgets.QApplication([])

class FakeSvc:
    class config:
        @staticmethod
        def save(c): return c
class FakeLogger:
    def warning(self,*a,**k): pass
    def info(self,*a,**k): pass
    def error(self,*a,**k): pass
class FakeApp:
    config = {
        "environments": [{"id":"env_rob4101","name":"ROB4101",
                          "comfyui_root": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101"}],
        "active_environment": "env_rob4101",
        "services": {"tela": {"root": r"D:\ComfyUI\tela-work\pack"}},
        "paths": {"comfyui_root": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\ComfyUI",
                  "python_embeded": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\python_embeded\python.exe"},
    }
    services = FakeSvc
    logger = FakeLogger()

from ui_qt.theme_manager import ThemeManager
from ui_qt.pages.env_check_page import EnvCheckPage
p = EnvCheckPage(app=FakeApp(), theme_manager=ThemeManager())
print("_pkg_root    :", p._pkg_root())
print("_tela_exe    :", p._tela_exe())
print("_comfy_models:", p._comfy_models())
print("_comfy_python:", p._comfy_python())
