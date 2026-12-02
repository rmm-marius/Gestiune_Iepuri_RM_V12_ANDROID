from pathlib import Path
import shutil,tempfile,uuid
from PySide6.QtCore import QFile,QIODevice
from PySide6.QtWidgets import QFileDialog
TEMP_ROOT=Path(tempfile.gettempdir())/'GestiuneIepuriRM'; TEMP_ROOT.mkdir(parents=True,exist_ok=True)
def is_content_uri(v): return str(v or '').startswith('content://')
def copy_qt(src,dst):
    a=QFile(str(src)); b=QFile(str(dst))
    if not a.open(QIODevice.OpenModeFlag.ReadOnly): raise OSError(a.errorString())
    try:
        if not b.open(QIODevice.OpenModeFlag.WriteOnly|QIODevice.OpenModeFlag.Truncate): raise OSError(b.errorString())
        try:
            while True:
                d=a.read(1024*1024)
                if not d: break
                if b.write(d)<0: raise OSError(b.errorString())
            b.flush()
        finally:b.close()
    finally:a.close()
def open_document(parent,title,file_filter,suffix):
    v,_=QFileDialog.getOpenFileName(parent,title,'',file_filter); v=str(v or '')
    if not v:return ''
    if not is_content_uri(v):return v
    p=TEMP_ROOT/f'open_{uuid.uuid4().hex}{suffix}'; copy_qt(v,p); return str(p)
def save_document(parent,source_path,title,file_filter,suggested_name):
    v,_=QFileDialog.getSaveFileName(parent,title,suggested_name,file_filter); v=str(v or '')
    if not v:return ''
    if is_content_uri(v):copy_qt(source_path,v)
    else:
        p=Path(v);p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source_path,p)
    return v
def temp_file(name): TEMP_ROOT.mkdir(parents=True,exist_ok=True); return TEMP_ROOT/name
