"""Teste statice fără Android / SQLite, pentru Etapa 3."""
import ast
from datetime import date
from pathlib import Path

source = Path(__file__).resolve().parents[1] / "ui_mobile" / "main_window.py"
tree = ast.parse(source.read_text(encoding="utf-8"))
functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
for name in ("age_in_days", "age_in_months", "age_label"):
    assert name in functions, f"Lipsește {name}"
assert any(isinstance(n, ast.ClassDef) and n.name == "DescendantsPage" for n in tree.body)
assert '"descendants", DescendantsPage(self.db)' in source.read_text(encoding="utf-8")
print("OK: verificări structurale și sintaxă V14.9 Etapa 3")
