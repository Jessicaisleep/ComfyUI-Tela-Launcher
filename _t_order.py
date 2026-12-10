import sys, os
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtWidgets, QtCore
app = QtWidgets.QApplication([])
class FakeCfgMgr:
    def save(self, c): return c
class FakeLogger:
    def warning(self,*a,**k): pass
    def info(self,*a,**k): pass
    def error(self,*a,**k): pass
class FakeSvc: config = FakeCfgMgr()
class FakeApp:
    config = {"environments":[{"id":"e1","name":"R","comfyui_root":r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101"}],
              "active_environment":"e1",
              "services":{"tela":{"root":r"D:\ComfyUI\tela-work\pack","port":8765}},
              "paths":{"comfyui_root":r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\ComfyUI"}}
    services = FakeSvc(); logger = FakeLogger()
from ui_qt.theme_manager import ThemeManager
from ui_qt.pages.tela_page import TelaPage
p = TelaPage(app=FakeApp(), theme_manager=ThemeManager())
loop=QtCore.QEventLoop(); QtCore.QTimer.singleShot(4000, loop.quit); loop.exec_()
lay = p.layout()
print("=== 真实布局顺序 ===")
for i in range(lay.count()):
    w = lay.itemAt(i).widget()
    if w is None:
        print(f"  [{i}] <layout>"); continue
    t = w.title() if isinstance(w, QtWidgets.QGroupBox) else w.__class__.__name__
    print(f"  [{i}] {t}")
