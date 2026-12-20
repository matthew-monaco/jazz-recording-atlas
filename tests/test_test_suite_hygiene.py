"""Guards against duplicate unittest test-method names that silently shadow earlier regression tests."""

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestSuiteHygieneTests(unittest.TestCase):
    def test_test_method_names_are_unique_within_each_class(self):
        for path in sorted((ROOT / "tests").glob("test_*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                names = [
                    child.name
                    for child in node.body
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and child.name.startswith("test_")
                ]
                duplicates = sorted({name for name in names if names.count(name) > 1})
                self.assertFalse(
                    duplicates,
                    f"{path.relative_to(ROOT)}::{node.name} defines duplicate test methods: {duplicates}",
                )


if __name__ == "__main__":
    unittest.main()
