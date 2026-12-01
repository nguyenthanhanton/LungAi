"""Sybil provenance metadata tests (no checkpoint or DICOM required)."""
import ast
import unittest
from pathlib import Path


class SybilProvenanceTests(unittest.TestCase):
    def test_worker_accepts_original_and_derived_variants(self):
        source = (Path(__file__).resolve().parents[1] / "desktop" / "sybil_worker.py").read_text(encoding="utf-8")
        module = ast.parse(source)
        method = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "infer")
        args = [arg.arg for arg in method.args.args]
        self.assertIn("input_variant", args)
        self.assertIn('"input_variant": input_variant', source)
        self.assertIn("RED-CNN", source)

    def test_ui_passes_branch_to_worker(self):
        source = (Path(__file__).resolve().parents[1] / "desktop" / "ai_page.py").read_text(encoding="utf-8")
        self.assertIn('"--input-variant", branch', source)


if __name__ == "__main__":
    unittest.main()
