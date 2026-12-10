import sys, os, traceback
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtWidgets
app = QtWidgets.QApplication([])
import comfyui_launcher_pyqt as M
try:
    inst = M.PyQtLauncher()
    print("PyQtLauncher constructed OK")
    win = getattr(inst, "window", None) or getattr(inst, "main_window", None)
    print("window attr:", type(win).__name__ if win else None)
except Exception:
    traceback.print_exc()
