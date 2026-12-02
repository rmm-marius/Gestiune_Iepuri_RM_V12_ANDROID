from datetime import datetime
from backend.platform_paths import audit_path
def log(action, detail=''):
    p=audit_path(); p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('a',encoding='utf-8') as f: f.write(f'{datetime.now():%Y-%m-%d %H:%M:%S} | {action} | {detail}\n')
