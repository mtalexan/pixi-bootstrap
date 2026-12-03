import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


@unittest.skipUnless(
    os.environ.get("PIXI_NETWORK_TESTS") == "1",
    "set PIXI_NETWORK_TESTS=1 to download Pixi and conda-forge packages",
)
class NetworkBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pixi-bs-network-")
        self.root = Path(self.tmp.name)
        shutil.copy2(ROOT / "pixi-bs", self.root / "pixi-bs")
        shutil.copytree(FIXTURES, self.root / "tests" / "fixtures")
        self.binaries = self.root / "binary-cache"
        self.packages = self.root / "package-cache"
        self.env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith((
                "PIXI_", "_PIXI_BS_", "CONDA_", "RATTLER_", "UV_", "PIP_",
            )) and key not in ("VIRTUAL_ENV", "PYTHONPATH")
        }
        self.env.update(
            HOME=str(self.root / "home"),
            XDG_CACHE_HOME=str(self.root / "xdg-cache"),
            XDG_CONFIG_HOME=str(self.root / "xdg-config"),
            PIXI_BIN_CACHE=str(self.binaries),
            PIXI_CACHE_DIR=str(self.packages),
            PIXI_NO_CONFIG="true",
        )
        Path(self.env["HOME"]).mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, project, script, *args, version=None, extra_env=None):
        env = self.env.copy()
        if version is not None:
            env["PIXI_VERSION"] = version
        if extra_env:
            env.update(extra_env)
        path = self.root / "tests" / "fixtures" / project / script
        return subprocess.run(
            [str(path), *args], cwd=self.root, env=env,
            capture_output=True, text=True, timeout=600,
        )

    def assert_cached_pixi(self, version):
        binary = self.binaries / version / "pixi"
        self.assertTrue(binary.is_file() and os.access(binary, os.X_OK), binary)
        result = subprocess.run(
            [str(binary), "--version"], env=self.env, cwd=self.root,
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(result.stdout.strip(), f"pixi {version}")
        return binary

    def test_cowsay_bootstraps_default_and_alternate_pixi_versions(self):
        project = self.root / "tests" / "fixtures" / "cowsay"
        for version in (None, "0.69.0"):
            with self.subTest(version=version or "0.70.0"):
                result = self.run_script("cowsay", "say.sh", "pixi cowsay works", version=version)
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = result.stdout.splitlines()
                self.assertTrue(lines[0].startswith("cowsay-path="), result.stdout)
                cowsay = Path(lines[0].partition("=")[2])
                self.assertEqual(cowsay, project / ".pixi" / "envs" / "default" / "bin" / "cowsay")
                self.assertTrue(cowsay.is_file())
                self.assertIn("pixi cowsay works", result.stdout)
                self.assert_cached_pixi(version or "0.70.0")
                self.assertTrue(any(self.packages.rglob("*cowsay*")), self.packages)

        result = self.run_script(
            "cowsay", "say.sh", "cached cowsay works",
            extra_env={"PIXI_URL": "file:///nonexistent-pixi-release"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("cached cowsay works", result.stdout)

    def test_nushell_is_installed_before_interpreting_script(self):
        if shutil.which("nu", path=self.env["PATH"]):
            self.skipTest("nu is already available outside the Pixi environment")

        result = self.run_script("nushell", "interpreter.nu")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertTrue(lines[0].startswith("nu-path="), result.stdout)
        interpreter = Path(lines[0].partition("=")[2])
        project = self.root / "tests" / "fixtures" / "nushell"
        self.assertEqual(interpreter, project / ".pixi" / "envs" / "default" / "bin" / "nu")
        self.assertIn("nushell interpreter works", lines)
        self.assert_cached_pixi("0.70.0")
        self.assertTrue(any(self.packages.rglob("*nushell*")), self.packages)


if __name__ == "__main__":
    unittest.main()
