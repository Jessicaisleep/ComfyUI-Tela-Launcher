import sys, os
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtWidgets, QtCore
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
p.resize(1240, 1500); p.show()
st={"d":False}; o=p._on_check_done
def h(r): o(r); st["d"]=True
p._on_check_done=h
p.refresh()
loop=QtCore.QEventLoop(); t=QtCore.QTimer(); t.setInterval(200)
t.timeout.connect(lambda: loop.quit() if st["d"] else None); t.start()
QtCore.QTimer.singleShot(90000, loop.quit); loop.exec_()

def dump(tb,title):
    print(f"===== {title} =====")
    for r in range(tb.rowCount()):
        cells=[(tb.item(r,c).text() if tb.item(r,c) else "")[:44] for c in range(tb.columnCount())]
        print("  " + " | ".join(cells))
dump(p._dep_table,"依赖")
dump(p._w_table,"权重")
print()
print("SUMMARY:", p._summary.text())
p.grab().save(r"D:\tela-work\outputs\envcheck_page.png")
print("screenshot saved")
