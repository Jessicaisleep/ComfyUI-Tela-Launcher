import sys, os
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtWidgets
app = QtWidgets.QApplication([])
import ui_qt.qt_app
import ui_qt.pages as P
print("qt_app + pages import OK")
print("pages __all__:", P.__all__)
