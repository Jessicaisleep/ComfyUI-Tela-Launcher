import sys, os
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt5 import QtWidgets
app = QtWidgets.QApplication([])

# 复用启动器自己的 App 构造路径
import comfyui_launcher_pyqt as M
print("main module:", M.__file__)
names = [n for n in dir(M) if "App" in n or "Launcher" in n]
print("candidates:", names[:10])
