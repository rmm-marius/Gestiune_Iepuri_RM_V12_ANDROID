from PySide6.QtWidgets import QLabel, QPushButton
APP_STYLE='''QWidget{background:#F4F7F5;color:#17221D;font-size:15px} QLabel#title{font-size:24px;font-weight:700} QFrame#card{background:#fff;border:1px solid #D8E2DC;border-radius:12px} QPushButton{min-height:46px;border:0;border-radius:10px;padding:8px;background:#E4F1EB;font-weight:600} QPushButton#primary{background:#176B4D;color:white} QLineEdit,QComboBox,QDateEdit,QSpinBox,QDoubleSpinBox,QTextEdit{min-height:42px;background:white;border:1px solid #BBC9C1;border-radius:8px;padding:5px} QScrollArea{border:0}'''
def title(text):
    x=QLabel(text); x.setObjectName('title'); return x
def muted(text):
    x=QLabel(text); x.setWordWrap(True); x.setStyleSheet('color:#65746C'); return x
def button(text, primary=False):
    b=QPushButton(text); b.setObjectName('primary' if primary else ''); return b
