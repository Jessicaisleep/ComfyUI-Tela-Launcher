import sys, os
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtWidgets
app = QtWidgets.QApplication([])

class FakeCfgMgr:
    def save(self, cfg): return cfg

class FakeSvc:
    config = FakeCfgMgr()

class FakeLogger:
    def warning(self, *a, **k): print("WARN", a)
    def info(self, *a, **k): pass
    def error(self, *a, **k): print("ERR", a)

class FakeApp:
    config = {
        "environments": [{"id": "env_rob4101", "name": "ROB4101",
                          "comfyui_root": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101"}],
        "active_environment": "env_rob4101",
        "services": {"tela": {"root": r"D:\ComfyUI\tela-work\pack"}},
        "paths": {"comfyui_root": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101",
                  "python_embeded": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\python_embeded\python.exe"},
    }
    services = FakeSvc()
    logger = FakeLogger()

from ui_qt.theme_manager import ThemeManager
from ui_qt.pages.env_check_page import EnvCheckPage
tm = ThemeManager() if ThemeManager.__init__.__code__.co_argcount <= 1 else ThemeManager(FakeApp())
page = EnvCheckPage(app=FakeApp(), theme_manager=tm)
print("constructed OK")
print("pkg_root =", page._pkg_root())
print("tela_exe =", page._tela_exe())
print("default  =", page._default_pkg_root())
page._render_checks()
print("rendered dependency table rows =", page._dep_table.rowCount() if hasattr(page, "_dep_table") else "n/a")
page._render_weights()
print("rendered weight table rows =", page._w_table.rowCount() if hasattr(page, "_w_table") else "n/a")
