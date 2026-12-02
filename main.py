from pathlib import Path
import sys,traceback,datetime,os
LOG_NAME='startup_crash_v12.txt'
def log_crash(exc):
    text='\n=== V12 STARTUP CRASH %s ===\n%s\n'%(datetime.datetime.now().isoformat(),''.join(traceback.format_exception(type(exc),exc,exc.__traceback__)))
    roots=[Path(os.environ.get('ANDROID_PRIVATE','')),Path.cwd()]
    for root in roots:
        try:
            if str(root) in ('','.'):continue
            root.mkdir(parents=True,exist_ok=True);p=root/LOG_NAME;p.write_text(text,encoding='utf-8');return p,text
        except Exception:pass
    return Path(LOG_NAME),text
def show(text,path):
    try:
        from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QLabel,QPlainTextEdit
        app=QApplication.instance() or QApplication(sys.argv);w=QWidget();w.setWindowTitle('Gestiune Iepuri RM - eroare startup');l=QVBoxLayout(w);l.addWidget(QLabel('Aplicația nu a putut porni.'));box=QPlainTextEdit();box.setReadOnly(True);box.setPlainText(text+'\nLog: '+str(path));l.addWidget(box);w.resize(430,820);w.show();app.exec()
    except Exception:pass
try:import app_runtime
except BaseException as exc:p,t=log_crash(exc);show(t,p)
