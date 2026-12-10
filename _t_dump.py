import sys, os
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtWidgets, QtCore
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
page = EnvCheckPage(app=FakeApp(), theme_manager=ThemeManager())
page.resize(1240, 1560)
page.show()

state={"d":False}; orig=page._on_check_done
def hook(r): orig(r); state["d"]=True
page._on_check_done=hook
page.refresh()
loop=QtCore.QEventLoop(); t=QtCore.QTimer(); t.setInterval(200)
t.timeout.connect(lambda: loop.quit() if state["d"] else None); t.start()
QtCore.QTimer.singleShot(60000, loop.quit); loop.exec_()

def dump(tb, title):
    print(f"===== {title} ({tb.rowCount()} rows) =====")
    hdr=[tb.horizontalHeaderItem(c).text() for c in range(tb.columnCount())]
    print(" | ".join(hdr))
    for r in range(tb.rowCount()):
        cells=[]
        for c in range(tb.columnCount()):
            it=tb.item(r,c)
            cells.append((it.text() if it else "")[:52])
        print(f"  r{r}: " + " | ".join(cells))
dump(page._dep_table, "依赖体检")
dump(page._w_table, "权重")
print()
print("summary text:", page._summary.text() if hasattr(page,"_summary") else "n/a")
