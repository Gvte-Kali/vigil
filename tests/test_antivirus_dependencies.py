"""Non-root installer regression checks with a completely mocked APT backend."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts/lib/vigil-antivirus-packages.sh"
UNINSTALL = ROOT / "scripts/post-install/uninstall.sh"


class DependencyManagementTests(unittest.TestCase):
    def configure(self, folder, *, installed, simulate_removal=False):
        root = Path(folder)
        site = root / "site"
        data = site / "data"
        data.mkdir(parents=True)
        (data / "apt-installed-by-vigil.txt").write_text("yara\n", encoding="utf-8")
        current = root / "installed.txt"
        current.write_text("\n".join(installed) + "\n", encoding="utf-8")
        fake = root / "fake-bin"
        fake.mkdir()

        scripts = {
            "dpkg-query": """#!/usr/bin/bash
set -e
if [[ "$*" == *binary:Package* ]]; then
    while IFS= read -r pkg; do
        [[ -n "$pkg" ]] && printf 'ii %s\\n' "$pkg"
    done < "$FAKE_INSTALLED"
else
    pkg="${@: -1}"
    grep -Fxq -- "$pkg" "$FAKE_INSTALLED" || exit 1
    printf 'ii '
fi
""",
            "apt-cache": """#!/usr/bin/bash
case "${@: -1}" in pdfid|osslsigncode) exit 0 ;; *) exit 1 ;; esac
""",
            "apt-get": """#!/usr/bin/bash
set -e
if [[ "$1" == "-s" ]]; then
    if [[ "${FAKE_REMOVAL:-0}" == 1 ]]; then
        printf 'Remv desktop-package [1.0]\\n'
    else
        printf 'Inst osslsigncode (2.9)\\n'
    fi
    exit 0
fi
[[ "$1" == "install" ]] || exit 4
printf '%s\\n' osslsigncode libvigilav >> "$FAKE_INSTALLED"
for package in "$@"; do
    if [[ "$package" == pdfid ]]; then
        printf '%s\\n' pdfid >> "$FAKE_INSTALLED"
    fi
done
sort -u "$FAKE_INSTALLED" -o "$FAKE_INSTALLED"
""",
            "sudo": """#!/usr/bin/bash
exec "$@"
""",
        }
        for name, script in scripts.items():
            path = fake / name
            path.write_text(script, encoding="utf-8")
            path.chmod(0o755)
        env = dict(os.environ, PATH=f"{fake}:{os.environ['PATH']}",
                   FAKE_INSTALLED=str(current), FAKE_REMOVAL="1" if simulate_removal else "0")
        return site, current, env

    def execute(self, site, env):
        return subprocess.run(
            ["bash", "-c", 'source "$1"; vigil_antivirus_optional_packages "$2"',
             "vigil-test", str(HELPER), str(site)],
            env=env, capture_output=True, text=True, timeout=30, check=False,
        )

    def test_existing_system_packages_never_enter_vigil_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            site, installed, env = self.configure(
                directory, installed=["basecore", "pdfid"])
            result = self.execute(site, env)
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = (site / "data/apt-installed-by-vigil.txt").read_text().splitlines()
            self.assertEqual(manifest, ["libvigilav", "osslsigncode", "yara"])
            self.assertNotIn("pdfid", manifest)
            self.assertNotIn("basecore", manifest)
            self.assertIn("osslsigncode", installed.read_text())

    def test_both_missing_packages_are_tracked_for_safe_uninstall(self):
        with tempfile.TemporaryDirectory() as directory:
            site, installed, env = self.configure(directory, installed=["basecore"])
            result = self.execute(site, env)
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = (site / "data/apt-installed-by-vigil.txt").read_text().splitlines()
            self.assertEqual(manifest, ["libvigilav", "osslsigncode", "pdfid", "yara"])
            self.assertNotIn("basecore", manifest)

    def test_simulation_refuses_removals_and_keeps_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            site, installed, env = self.configure(
                directory, installed=["basecore"], simulate_removal=True)
            result = self.execute(site, env)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((site / "data/apt-installed-by-vigil.txt").read_text(), "yara\n")
            self.assertEqual(installed.read_text(), "basecore\n")

    def test_symlink_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            site, _, env = self.configure(directory, installed=["basecore"])
            manifest = site / "data/apt-installed-by-vigil.txt"
            manifest.unlink()
            manifest.symlink_to(site / "fake-inventory.txt")
            result = self.execute(site, env)
            self.assertNotEqual(result.returncode, 0)

    def test_uninstaller_never_auto_removes_shared_dependencies(self):
        content = UNINSTALL.read_text(encoding="utf-8")
        self.assertIn("--no-auto-remove", content)
        self.assertIn('manifest="$site/data/apt-installed-by-vigil.txt"', content)
        self.assertIn("Unexpected APT removal", content)
        self.assertIn("Aucun autoremove automatique.", content)


if __name__ == "__main__":
    unittest.main()
