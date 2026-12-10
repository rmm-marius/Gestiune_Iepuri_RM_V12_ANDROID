"""Preflight V14.9: verificări de cod și calcule fără Qt/SQLite sau build APK."""
import ast
from datetime import date
from pathlib import Path

root = Path(__file__).resolve().parents[1]
source = (root / "ui_mobile" / "main_window.py").read_text(encoding="utf-8")
tree = ast.parse(source)
classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
required = ["MobileMainWindow", "HerdPage", "LittersPage", "DescendantsPage",
            "ReproductionCalendarPage", "GeneticsPage", "HealthPage", "ReportsPage"]
for name in required:
    assert name in classes, f"Pagina lipsă: {name}"
for key in ["herd", "litters", "descendants", "calendar", "genetics", "health", "reports"]:
    assert f'"{key}"' in source, f"Navigare lipsă: {key}"
assert '"data",\n            DataToolsPage(' not in source
assert 'if key == "data":' in source

# Test real of age helpers extracted directly from production AST.
helpers = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in
           {"age_in_days", "age_in_months", "age_label"}]
namespace = {"date": date}
exec(compile(ast.Module(body=helpers, type_ignores=[]), str(root / "ui_mobile" / "main_window.py"), "exec"), namespace)
assert namespace["age_in_days"](date.today().isoformat()) == 0
assert namespace["age_label"](date.today().isoformat()) == "0,0 luni"
assert namespace["age_in_days"]("invalid") is None
assert namespace["age_in_days"]("2999-01-01") is None
assert namespace["age_in_months"](None) is None
print("OK: pagini, navigare, protecție import/export și calcule vârstă")
