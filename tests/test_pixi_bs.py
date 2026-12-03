import concurrent.futures
import hashlib
import io
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import tarfile
import tempfile
import unittest


BOOTSTRAP = Path(__file__).resolve().parents[1] / "pixi-bs"
FAKE_PIXI = """\
#!/usr/bin/python3
import json, os, sys
args = sys.argv[1:]
end = args.index("--")
if (args[:2] != ["run", "--manifest-path"] or end != 5
        or not args[3].startswith("--environment=") or args[4] != "--executable"):
    sys.exit(90)
with open(os.environ["FAKE_PIXI_LOG"], "a") as log:
    log.write(json.dumps([args[2], os.environ.get("_PIXI_BS_ACTIVE_ENVIRONMENT")]) + "\\n")
if os.environ.get("FAKE_PIXI_FAIL"):
    sys.exit(42)
os.environ["FAKE_ACTIVATED"] = args[2]
os.execvp(args[end + 1], args[end + 1:])
"""


def bootstrap_env():
    env = os.environ.copy()
    for name in (
        "_PIXI_BS_ACTIVE_ENVIRONMENT", "PIXI_VERSION",
        "PIXI_URL", "PIXI_BIN_CACHE", "PIXI_CACHE_DIR",
    ):
        env.pop(name, None)
    return env


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pixi-bs-test-")
        self.root = Path(self.tmp.name)
        self.project = self.root / "project with spaces"
        self.project.mkdir()
        (self.project / "pixi.toml").write_text("")
        self.pixi = self.root / "pixi-binaries" / "0.70.0" / "pixi"
        self.pixi.parent.mkdir(parents=True)
        self.pixi.write_text(FAKE_PIXI)
        self.pixi.chmod(0o755)
        self.log = self.root / "pixi.log"
        self.env = bootstrap_env()
        self.env.update(XDG_CACHE_HOME=str(self.root), FAKE_PIXI_LOG=str(self.log))

    def tearDown(self):
        self.tmp.cleanup()

    def run_bs(self, project, *args, **kwargs):
        return subprocess.run(
            [str(BOOTSTRAP), str(project), *map(str, args)],
            cwd=self.root,
            env=kwargs.pop("env", self.env),
            capture_output=True,
            text=True,
            **kwargs,
        )

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_absolute_binary_cache_without_home(self):
        env = self.env.copy()
        env.pop("HOME", None)
        env.pop("XDG_CACHE_HOME")
        env["PIXI_BIN_CACHE"] = str(self.pixi.parent.parent)
        result = self.run_bs(self.project, "/bin/true", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_relative_binary_cache_is_rejected(self):
        env = self.env | {"PIXI_BIN_CACHE": "pixi-binaries"}
        result = self.run_bs(self.project, "/bin/true", env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must be an absolute path", result.stderr)

    def test_directory_is_not_an_executable_cache_hit(self):
        self.pixi.unlink()
        self.pixi.mkdir()
        result = self.run_bs(self.project, "/bin/true")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Pixi binary path is populated with something other than a file", result.stderr)

    def test_literal_arguments_cwd_stdin_and_status(self):
        code = (
            "import json,os,sys; print(json.dumps([os.getcwd(),sys.argv[1:],"
            "sys.stdin.read(),os.environ['FAKE_ACTIVATED'],"
            "os.environ['_PIXI_BS_ACTIVE_ENVIRONMENT']])); sys.exit(23)"
        )
        args = ["-n", "", "space and 'quotes'", ";echo unsafe", "line\nbreak"]
        result = self.run_bs(self.project, "/usr/bin/python3", "-c", code, *args, input="input\n")
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            [str(self.root), args, "input\n", str(self.project / "pixi.toml"), f"{self.project}#default"],
        )
        self.assertEqual(self.calls(), [[str(self.project / "pixi.toml"), None]])

    def test_same_project_bypasses_pixi_and_canonicalizes_symlinks(self):
        alias = self.root / "alias"
        alias.symlink_to(self.project, target_is_directory=True)
        code = (
            "import os,subprocess,sys; "
            "sys.exit(subprocess.call([sys.argv[1],sys.argv[2],'/bin/true']))"
        )
        result = self.run_bs(
            self.project, "/usr/bin/python3", "-c", code, BOOTSTRAP, f"{alias}/#default",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_project_path_with_leading_dash(self):
        alias = self.root / "-project"
        alias.symlink_to(self.project, target_is_directory=True)
        result = self.run_bs(alias.name, "/bin/true")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [[str(self.project / "pixi.toml"), None]])

    def test_invalid_environment_selectors_are_rejected_before_pixi(self):
        for selector in ("#tools", f"{self.project}#"):
            with self.subTest(selector=selector):
                result = self.run_bs(selector, "/bin/true")
                self.assertEqual(result.returncode, 1)
                self.assertIn("pixi-bs:", result.stderr)
        self.assertFalse(self.log.exists())

    def test_different_project_switches_and_parent_is_unchanged(self):
        other = self.root / "other"
        other.mkdir()
        (other / "pixi.toml").write_text("")
        code = (
            "import os,subprocess,sys; "
            "before=os.environ['_PIXI_BS_ACTIVE_ENVIRONMENT']; "
            "subprocess.run([sys.argv[1],sys.argv[2],'/bin/true'],check=True); "
            "print(before,os.environ['_PIXI_BS_ACTIVE_ENVIRONMENT'])"
        )
        result = self.run_bs(self.project, "/usr/bin/python3", "-c", code, BOOTSTRAP, other)
        self.assertEqual(result.returncode, 0, result.stderr)
        active = f"{self.project}#default"
        self.assertEqual(result.stdout.strip(), f"{active} {active}")
        self.assertEqual(
            self.calls(),
            [[str(self.project / "pixi.toml"), None], [str(other / "pixi.toml"), active]],
        )

    def test_failures_are_propagated_without_running_interpreter(self):
        env = self.env | {"FAKE_PIXI_FAIL": "1"}
        result = self.run_bs(self.project, "/bin/true", env=env)
        self.assertEqual(result.returncode, 42)
        self.assertEqual(self.calls(), [[str(self.project / "pixi.toml"), None]])
        result = self.run_bs(self.root / "missing", "/bin/true")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not exist", result.stderr)

    def test_concurrent_bootstrap_and_wget_fallback(self):
        bindir = self.root / "bin"
        bindir.mkdir()
        for name in (
            "bash", "dirname", "mkdir", "flock", "uname", "mktemp", "cut",
            "sha256sum", "tar", "gzip", "mv", "rm", "readlink", "sync", "chmod",
        ):
            (bindir / name).symlink_to(shutil.which(name))
        archive = self.root / "pixi.tar.gz"
        payload = FAKE_PIXI.encode()
        with tarfile.open(archive, "w:gz") as tar:
            info = tarfile.TarInfo("pixi")
            info.mode = 0o755
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
        (self.root / "pixi.sha256").write_text(hashlib.sha256(archive.read_bytes()).hexdigest() + "\n")
        downloader = bindir / "wget"
        downloader.write_text(
            "#!/usr/bin/python3\n"
            "import os,shutil,sys,time\n"
            "dest,url=sys.argv[2:4]\n"
            "with open(os.environ['DOWNLOAD_LOG'],'a') as f: f.write(url+'\\n')\n"
            "time.sleep(0.1)\n"
            "shutil.copyfile(os.environ['CHECKSUM'] if url.endswith('.sha256') "
            "else os.environ['ARCHIVE'],dest)\n"
        )
        downloader.chmod(0o755)
        env = self.env.copy()
        env.update(
            PATH=str(bindir), PIXI_BIN_CACHE=str(self.root / "binary cache"),
            PIXI_VERSION="1.2.3", PIXI_URL="https://example.invalid/releases/",
            DOWNLOAD_LOG=str(self.root / "downloads"), ARCHIVE=str(archive),
            CHECKSUM=str(self.root / "pixi.sha256"),
        )
        projects = []
        for index in range(6):
            project = self.root / f"project-{index}"
            project.mkdir()
            (project / "pixi.toml").write_text("")
            projects.append(project)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda p: self.run_bs(p, "/bin/true", env=env), projects))
        self.assertTrue(all(result.returncode == 0 for result in results), [r.stderr for r in results])
        downloads = (self.root / "downloads").read_text().splitlines()
        url = f"https://example.invalid/releases/v1.2.3/pixi-{os.uname().machine}-unknown-linux-musl.tar.gz"
        self.assertEqual(downloads, [url, f"{url}.sha256"])
        cache = self.root / "binary cache"
        self.assertTrue((cache / "1.2.3" / "pixi").is_file())
        self.assertEqual(list(cache.rglob(".pixi-download.*")), [])


@unittest.skipUnless(os.environ.get("PIXI_TEST_BINARY"), "set PIXI_TEST_BINARY for real Pixi integration")
class PixiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pixi-bs-integration-")
        self.root = Path(self.tmp.name)
        self.env = bootstrap_env()
        pixi = self.root / "binaries" / "0.70.0" / "pixi"
        pixi.parent.mkdir(parents=True)
        pixi.symlink_to(Path(self.env["PIXI_TEST_BINARY"]).resolve())
        self.env.update(
            PIXI_BIN_CACHE=str(self.root / "binaries"), PIXI_NO_CONFIG="true",
            PIXI_CACHE_DIR=str(self.root / "cache"),
        )
        self.activation_log = self.root / "activation.log"
        self.env["ACTIVATION_LOG"] = str(self.activation_log)
        self.projects = []
        for name in ("a", "b"):
            project = self.root / name
            project.mkdir()
            (project / "pixi.toml").write_text(
                f'[workspace]\nname = "{name}"\nversion = "0.1.0"\n'
                'channels = []\nplatforms = ["linux-64"]\n'
                '[activation]\nscripts = ["activate.sh"]\n'
                f'[activation.env]\nVALUE_{name.upper()} = "{name}"\n'
            )
            (project / "activate.sh").write_text(
                f'echo {name} >> "$ACTIVATION_LOG"\nexport PATH="/opt/activation-{name}:$PATH"\n'
            )
            self.projects.append(project)

    def tearDown(self):
        self.tmp.cleanup()

    def run_bs(self, project, *args):
        return subprocess.run(
            [str(BOOTSTRAP), str(project), *map(str, args)],
            cwd=self.root, env=self.env, text=True, capture_output=True,
        )

    def test_lock_activation_shebang_and_nested_calls(self):
        a, b = self.projects
        inner = self.root / "inner"
        inner.write_text(
            f"#!/usr/bin/env -S {BOOTSTRAP} {a} bash\n"
            'printf "%s|%s|%s\\n" "$PWD" "$VALUE_A" "$1"\n'
        )
        inner.chmod(0o755)
        other = self.root / "other"
        other.write_text(
            f"#!/usr/bin/env -S {BOOTSTRAP} {b} bash\n"
            'printf "%s|%s|%s\\n" "$VALUE_A" "$VALUE_B" "$_PIXI_BS_ACTIVE_ENVIRONMENT"\n'
        )
        other.chmod(0o755)
        code = (
            '"$1" "argument with spaces"; "$2"; '
            'printf "%s|%s|%s\\n" "$VALUE_A" "${VALUE_B-unset}" "$_PIXI_BS_ACTIVE_ENVIRONMENT"; '
            'case ":$PATH:" in *:/opt/activation-a:*) ;; *) exit 99;; esac'
        )
        result = self.run_bs(a, "bash", "-c", code, "_", inner, other)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.splitlines(),
            [f"{self.root}|a|argument with spaces", f"a|b|{b}#default", f"a|unset|{a}#default"],
        )
        self.assertEqual(self.activation_log.read_text().splitlines(), ["a", "b"])
        self.assertTrue((a / "pixi.lock").exists())
        self.assertTrue((b / "pixi.lock").exists())

    def test_named_shebang_reuses_exact_match_and_switches_to_default(self):
        project = self.projects[0]
        with (project / "pixi.toml").open("a") as manifest:
            manifest.write(
                '\n[feature.tools.activation]\nscripts = ["tools.sh"]\n'
                '[environments]\ntools = {features = ["tools"], no-default-feature = true}\n'
            )
        (project / "tools.sh").write_text('echo tools >> "$ACTIVATION_LOG"\n')

        script = self.root / "named"
        script.write_text(
            f'#!/usr/bin/env -S {BOOTSTRAP} "{project}/#tools" bash\n'
            'printf "%s|%s\\n" "$PIXI_ENVIRONMENT_NAME" "$1"\n'
        )
        script.chmod(0o755)
        probe = 'printf "%s\\n" "$PIXI_ENVIRONMENT_NAME"'
        code = '"$1" "two words" && "$2" "$3" /bin/bash -c "$4" && /bin/bash -c "$4"'
        result = self.run_bs(
            f"{project}#tools", "/bin/bash", "-c", code, "_", script, BOOTSTRAP, project, probe,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["tools|two words", "default", "tools"])
        self.assertEqual(self.activation_log.read_text().splitlines(), ["tools", "a"])

    def test_pixi_updates_stale_lockfile_from_local_channel(self):
        project = self.projects[0]
        channel = self.root / "channel"
        for subdir in ("linux-64", "noarch"):
            directory = channel / subdir
            directory.mkdir(parents=True)
            packages = {}
            if subdir == "linux-64":
                index = {
                    "name": "demo-tool", "version": "1.0", "build": "0",
                    "build_number": 0, "subdir": subdir, "depends": [],
                }
                archive = directory / "demo-tool-1.0-0.tar.bz2"
                with tarfile.open(archive, "w:bz2") as tar:
                    for name, contents in (
                        ("info/index.json", json.dumps(index).encode()),
                        ("info/files", b""),
                    ):
                        info = tarfile.TarInfo(name)
                        info.size = len(contents)
                        tar.addfile(info, io.BytesIO(contents))
                data = archive.read_bytes()
                index.update(
                    size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                    md5=hashlib.md5(data).hexdigest(),
                )
                packages[archive.name] = index
            (directory / "repodata.json").write_text(json.dumps({
                "info": {"subdir": subdir}, "packages": packages, "packages.conda": {},
            }))
        manifest = project / "pixi.toml"
        manifest.write_text(manifest.read_text().replace("channels = []", f'channels = ["{channel.as_uri()}"]'))
        result = self.run_bs(project, "/bin/true")
        self.assertEqual(result.returncode, 0, result.stderr)
        lock = project / "pixi.lock"
        self.assertNotIn("demo-tool", lock.read_text())
        with manifest.open("a") as handle:
            handle.write('\n[dependencies]\ndemo-tool = "*"\n')
        result = self.run_bs(project, "/bin/true")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("demo-tool-1.0-0.tar.bz2", lock.read_text())
        self.assertTrue(any((self.root / "cache").rglob("demo-tool*")))

    def test_same_project_high_frequency_calls(self):
        project = self.projects[0]
        code = (
            "import concurrent.futures,subprocess,sys; "
            "pool=concurrent.futures.ThreadPoolExecutor(max_workers=10); "
            "results=list(pool.map(lambda _:subprocess.call([sys.argv[1],sys.argv[2],'/bin/true']),"
            "range(100))); sys.exit(any(results))"
        )
        result = self.run_bs(project, "/usr/bin/python3", "-c", code, BOOTSTRAP, project)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.activation_log.read_text().splitlines(), ["a"])

    def test_command_exit_status(self):
        result = self.run_bs(self.projects[0], "/bin/bash", "-c", "exit 37")
        self.assertEqual(result.returncode, 37, result.stderr)
        result = self.run_bs(self.projects[0], "/bin/bash", "-c", "kill -TERM $$")
        self.assertEqual(result.returncode, -signal.SIGTERM, result.stderr)
        result = self.run_bs(self.projects[0], "/nonexistent-pixi-bs-interpreter")
        self.assertEqual(result.returncode, 127, result.stderr)

    def test_activation_failure_stops_interpreter(self):
        project = self.projects[0]
        (project / "activate.sh").write_text("exit 37\n")
        output = self.root / "interpreter-ran"
        result = self.run_bs(project, "/usr/bin/touch", output)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(output.exists())

    def test_pixi_rejects_environment_name_with_extra_separator(self):
        project = self.projects[0]
        output = self.root / "interpreter-ran"
        result = self.run_bs(f"{project}#tools#extra", "/usr/bin/touch", output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Failed to parse environment name 'tools#extra'", result.stderr)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
