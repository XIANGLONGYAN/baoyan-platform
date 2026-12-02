import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('install_qr',Path(__file__).parents[1]/'install_qr_collector.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class ArtifactTests(unittest.TestCase):
    def test_corruption_manifest_drift_and_receipt_drift_block_install(self):
        with tempfile.TemporaryDirectory(dir='/volume/pt-dev/users/yxiang03/tmp/pr174-issues157-158') as folder:
            root=Path(folder);binary=root/'binary';receipt=root/'receipt';binary.write_bytes(b'reviewed')
            expected=hashlib.sha256(b'reviewed').hexdigest();data={'binary_sha256':expected,'upstream_commit':module.COMMIT,'platform':'linux-amd64'}
            manifest={'assets':{'linux-amd64':{'sha256':expected}}}
            with patch.object(module,'EXPECTED',expected):
                receipt.write_text(json.dumps(data));module.require_artifact(binary,receipt,manifest)
                binary.write_bytes(b'corrupt')
                with self.assertRaises(ValueError):module.require_artifact(binary,receipt,manifest)
                binary.write_bytes(b'reviewed');receipt.write_text(json.dumps(data|{'upstream_commit':'unreviewed'}))
                with self.assertRaises(ValueError):module.require_artifact(binary,receipt,manifest)
                receipt.write_text(json.dumps(data));manifest['assets']['linux-amd64']['sha256']='old'
                with self.assertRaises(ValueError):module.require_artifact(binary,receipt,manifest)
    def test_symlink_artifact_is_rejected_before_reading(self):
        with tempfile.TemporaryDirectory(dir='/volume/pt-dev/users/yxiang03/tmp/pr174-issues157-158') as folder:
            root=Path(folder);binary=root/'binary';binary.symlink_to(root/'private')
            with self.assertRaises(ValueError):module.require_artifact(binary,root/'receipt',{})

if __name__=='__main__':unittest.main()
