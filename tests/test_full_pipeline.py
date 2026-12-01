"""Unit tests for one-button orchestration and provisional voxel mapping."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop import full_pipeline_worker


class PipelineTests(unittest.TestCase):
    def test_stage_order_and_artifact_manifest(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            (source / "00000.dcm").write_bytes(b"placeholder")
            (root / "checkpoint.ckpt").write_bytes(b"fake")
            bundle = root / "bundle"
            (bundle / "models").mkdir(parents=True)
            (bundle / "configs").mkdir()
            (bundle / "models" / "model.pt").write_bytes(b"fake")
            (bundle / "configs" / "inference.json").write_text("{}")
            calls = []

            def simulated_worker(module, environment, arguments, stage):
                calls.append((module, environment, stage))
                if "redcnn" in module:
                    return {"derived_dicom_directory": str(root / "derived")}
                if "sybil" in module:
                    return {"risk_1_to_6_years": [0.01] * 6}
                return {"world_boxes": [], "nodule_count": 0}

            with patch.object(full_pipeline_worker, "worker", side_effect=simulated_worker):
                output = full_pipeline_worker.run(
                    source, root / "output", root / "checkpoint.ckpt", bundle,
                    "lungai-sybil-clean", "lungai-detector-clean", "lungai-redcnn")
            self.assertEqual(
                [item[0] for item in calls],
                ["desktop.redcnn_worker", "desktop.sybil_worker",
                 "desktop.sybil_worker", "desktop.detector_worker"])
            self.assertEqual(output["status"], "completed")
            self.assertEqual(output["steps"]["monai"]["nodule_count"], 0)
            self.assertTrue((root / "output" / "pipeline_progress.json").is_file())
            self.assertEqual(len(json.loads((root / "output" / "pipeline_progress.json")
                                             .read_text())["steps"]), 4)


if __name__ == "__main__":
    unittest.main()
