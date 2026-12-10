import sys, os, traceback
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtWidgets
app = QtWidgets.QApplication([])
import comfyui_launcher_pyqt as M
inst = M.PyQtLauncher()

w = inst._window if hasattr(inst, "_window") else None
print("=== 导航按钮 ===")
btns = getattr(inst, "nav_btns", None) or getattr(inst, "_nav_btns", None)
print("nav keys:", list(btns.keys()) if isinstance(btns, dict) else btns)
print("has envcheck in nav:", ("envcheck" in btns) if isinstance(btns, dict) else "?")

pages = getattr(inst, "_new_pages", {})
print("=== _new_pages keys ===")
print(list(pages.keys()))
print("AboutMePage gone:", "about" not in pages)
print("envcheck page:", type(pages.get("envcheck")).__name__)

tabs = getattr(inst, "_about_tabs", None)
if tabs:
    print("=== 关于页标签 ===", [tabs.tabText(i) for i in range(tabs.count())])
