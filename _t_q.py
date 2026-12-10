import sys, os
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtWidgets
app = QtWidgets.QApplication([])
import ui_qt.qt_app as Q
print("qt_app import OK")
print("AboutMePage still imported?", hasattr(Q, "AboutMePage"))
from ui_qt.pages.about_launcher_page import LAUNCHER_REPO_URL, UPSTREAM_REPO_URL
print("our repo:", LAUNCHER_REPO_URL)
print("upstream:", UPSTREAM_REPO_URL)
