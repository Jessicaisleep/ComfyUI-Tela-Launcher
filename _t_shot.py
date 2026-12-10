import sys, os
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtWidgets, QtCore, QtGui
app = QtWidgets.QApplication([])

class FakeCfgMgr:
    def save(self, cfg): return cfg
class FakeSvc:
    config = FakeCfgMgr()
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
        "paths": {"comfyui_root": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101",
                  "python_embeded": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\python_embeded\python.exe"},
    }
    services = FakeSvc()
    logger = FakeLogger()

from ui_qt.theme_manager import ThemeManager
from ui_qt.pages.env_check_page import EnvCheckPage
tm = ThemeManager()
page = EnvCheckPage(app=FakeApp(), theme_manager=tm)
page.resize(1180, 1500)
page.refresh()

page.show()
app.processEvents()

pix = page.grab()
out = r"D:\tela-work\outputs\envcheck_page.png"
os.makedirs(os.path.dirname(out), exist_ok=True)
pix.save(out)
print("saved:", out, pix.width(), "x", pix.height())
print("dep rows:", page._dep_table.rowCount())
print("weight rows:", page._w_table.rowCount())
