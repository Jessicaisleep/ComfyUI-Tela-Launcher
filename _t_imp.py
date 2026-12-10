import sys
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtWidgets
app = QtWidgets.QApplication([])
from ui_qt.pages.env_check_page import EnvCheckPage
from core.tela_weights import check, MANIFEST
print("EnvCheckPage import OK, MANIFEST", len(MANIFEST))
