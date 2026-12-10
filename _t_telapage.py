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
class FakeSvc:
    config = FakeCfgMgr()
class FakeApp:
    config = {
        "environments": [{"id":"env_rob4101","name":"ROB4101",
                          "comfyui_root": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101"}],
        "active_environment": "env_rob4101",
        "services": {"tela": {"root": r"D:\ComfyUI\tela-work\pack", "port": 8765,
                              "comfyui_models": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\ComfyUI\models"}},
        "paths": {"comfyui_root": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\ComfyUI",
                  "python_embeded": r"D:\ComfyUI\COMFYUI\ComfyUI_ROB4101\python_embeded\python.exe"},
    }
    services = FakeSvc()
    logger = FakeLogger()

from ui_qt.theme_manager import ThemeManager
from ui_qt.pages.tela_page import TelaPage
p = TelaPage(app=FakeApp(), theme_manager=ThemeManager())
p.resize(1100, 2400); p.show()

# 等权重异步结果
loop = QtCore.QEventLoop()
QtCore.QTimer.singleShot(6000, loop.quit)
loop.exec_()

print("=== 节点指引表 ===")
t = None
for gb in p.findChildren(QtWidgets.QGroupBox):
    if "怎么在 ComfyUI" in gb.title():
        t = gb.findChild(QtWidgets.QTableWidget)
        print("group:", gb.title())
for r in range(t.rowCount() if t else 0):
    print("  ", (t.item(r,0).text() if t.item(r,0) else ''), "|", (t.item(r,1).text() if t.item(r,1) else ''))

print()
print("=== 权重摘要 ===")
print(" ", p._weights_summary.text())
print()
print("=== section 顺序 ===")
for gb in p.findChildren(QtWidgets.QGroupBox):
    print("  -", gb.title())
p.grab().save(r"D:\tela-work\outputs\tela_page.png")
print("screenshot saved")
