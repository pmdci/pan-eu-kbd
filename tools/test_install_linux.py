"""Integration checks with a disposable home and no desktop or network access."""

import importlib.util
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "install.sh"
HAS_GNOME = (shutil.which("gsettings") and importlib.util.find_spec("gi") and
             "org.gnome.desktop.input-sources" in subprocess.check_output(
                 ["gsettings", "list-schemas"], text=True).splitlines())


class Installation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.config = self.home / "config"
        self.xkb = self.config / "xkb"
        self.registry = self.xkb / "rules/evdev.xml"
        self.compose = self.home / ".XCompose"
        self.gtk = self.config / "gtk-3.0/Compose"
        self.env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.config))
        self.env.pop("XCOMPOSEFILE", None)
        self.env["GSETTINGS_BACKEND"] = "keyfile"
        self.env["XDG_CURRENT_DESKTOP"] = "KDE"
        tools = tempfile.TemporaryDirectory()
        self.addCleanup(tools.cleanup)
        localectl = Path(tools.name) / "localectl"
        localectl.write_text("#!/bin/sh\necho 'X11 Layout: gb'\n")
        localectl.chmod(0o700)
        self.env["PATH"] = tools.name + ":" + self.env["PATH"]

    def invoke(self, *args, success=True, pipe=False):
        result = subprocess.run(
            ["bash", "-s", "--", *args] if pipe else ["bash", str(SCRIPT), *args],
            env=self.env, cwd=self.home, input=SCRIPT.read_text() if pipe else "",
            text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def files(self):
        return {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}

    def test_round_trip(self):
        self.invoke("--install", "uk", "--dry-run")
        self.assertEqual(self.files(), {})
        self.invoke("--install", "uk", "-y")
        uk = self.files()
        self.invoke("--install", "us", "-y")
        for code in ("uk", "us"):
            self.assertIn(f"Pan-European DOXdesk ({code.upper()})", self.registry.read_text())
            rules = (self.xkb / f"eurokb_{code}.XCompose").read_bytes()
            self.assertEqual(self.compose.read_bytes().count(rules), 1)
        self.assertIn("No changes", self.invoke("--install", "uk", "us", "-y"))
        self.invoke("--remove", "us", "-y")
        self.assertEqual(self.files(), uk)
        self.invoke("--uninstall", "-y")
        self.assertEqual(self.files(), {})

    def test_updates_are_explicit_for_any_file_difference(self):
        self.invoke("--install", "uk", "-y")
        package = self.home / "package"
        (package / "tools").mkdir(parents=True)
        shutil.copy(ROOT / "tools/install_linux.py", package / "tools")
        shutil.copy(SCRIPT, package)
        for country in ("UK", "US"):
            folder = Path("src/DOXdesk_eurokb") / country / "Linux"
            shutil.copytree(ROOT / folder, package / folder)

        def install(code):
            return subprocess.check_output(
                ["bash", str(package / "install.sh"), "--install", code, "-y"],
                env=self.env, text=True,
            )

        rules = package / "src/DOXdesk_eurokb/UK/Linux/XCompose"
        rules.write_bytes(b"# New credits\n" + rules.read_bytes())
        self.assertIn("Keep     DOXdesk", install("us"))
        self.assertNotIn(b"New credits", self.compose.read_bytes())
        self.assertIn("Update   DOXdesk", install("uk"))
        self.assertIn(rules.read_bytes(), self.compose.read_bytes())
        self.assertIn("No changes needed", install("uk"))

    def test_pmdci_alone_and_with_doxdesk(self):
        output = self.invoke("--install", "pmdci-uk", "-y")
        self.assertIn("PMDCI · Pan-European (UK)", output)
        self.assertIn("Pan-European PMDCI (UK)", self.registry.read_text())
        self.assertTrue((self.xkb / "symbols/pmdci_uk").is_file())
        self.assertNotIn("Pan-European (DOXdesk)", self.registry.read_text())
        pmdci = self.files()
        self.invoke("--install", "uk", "us", "-y")
        for name in ("pmdci_uk", "eurokb_uk", "eurokb_us"):
            rules = (self.xkb / (name + ".XCompose")).read_bytes()
            self.assertEqual(self.compose.read_bytes().count(rules), 1)
        self.invoke("--remove", "uk", "us", "-y")
        self.assertEqual(self.files(), pmdci)
        self.invoke("--remove", "pmdci-uk", "-y")
        self.assertEqual(self.files(), {})

    def test_preserve_user_files(self):
        self.gtk.parent.mkdir(parents=True)
        self.registry.parent.mkdir(parents=True)
        self.gtk.write_bytes(b'# personal GTK rules\n')
        self.compose.write_bytes(b'include "%L"\n# no trailing newline')
        self.registry.write_text("<xkbConfigRegistry><layoutList><layout/></layoutList></xkbConfigRegistry>")
        original = self.files()
        self.invoke("--install", "us", "uk", "pmdci-uk", "-y")
        self.assertIn("personal GTK rules", self.gtk.read_text())
        self.assertIn("<UE161> <bracketright>", self.gtk.read_text())
        self.assertIn("<UE227> <a>", self.gtk.read_text())
        self.assertIn("no trailing newline", self.compose.read_text())
        self.invoke("--uninstall", "-y")
        self.assertEqual(self.files(), original)

    def test_plasma_custom_labels_and_removal(self):
        plasma = self.config / "kxkbrc"
        self.invoke("--install", "uk", "pmdci-uk", "-y")
        text = plasma.read_text()
        self.assertIn("DisplayNames=,EU,EU", text)
        self.assertIn("LayoutList=gb,eurokb,pmdci", text)
        self.assertIn("VariantList=,uk,uk", text)
        plasma.write_text(text.replace(",EU,EU", ",EU,MY") + "[Other]\nSetting=custom\n")
        self.invoke("--remove", "uk", "-y")
        self.assertIn("DisplayNames=,MY", plasma.read_text())
        self.invoke("--uninstall", "-y")
        self.assertIn("LayoutList=gb\n", plasma.read_text())
        self.assertIn("Setting=custom", plasma.read_text())

    def test_plasma_existing_layouts(self):
        self.config.mkdir()
        plasma = self.config / "kxkbrc"
        original = "[Layout]\nLayoutList=gb,us\nVariantList=,intl\nDisplayNames=GB,EN\nUse=true\n"
        plasma.write_text(original)
        self.invoke("--install", "uk", "pmdci-uk", "-y")
        self.assertIn("VariantList=,intl,uk,uk", plasma.read_text())
        before = self.files()
        self.invoke("--install", "us", "-y", success=False)
        self.assertEqual(self.files(), before)
        self.invoke("--uninstall", "-y")
        self.assertEqual(plasma.read_text(), original)

    def test_grouped_variants(self):
        self.env["XDG_CURRENT_DESKTOP"] = "GNOME"
        output = self.invoke("--install", "uk", "us", "pmdci-uk", "-y")
        self.assertIn("KDE Plasma keyboard settings updated.", output)
        self.assertIn("If a layout is missing", output)
        self.assertEqual(self.registry.read_text().count("<layout>"), 2)
        self.assertEqual(self.registry.read_text().count("<variant>"), 3)
        plasma = self.config / "kxkbrc"
        self.assertIn("DisplayNames=,EU,EU,EU", plasma.read_text())
        self.invoke("--remove", "uk", "-y")
        self.assertIn("LayoutList=gb,eurokb,pmdci", plasma.read_text())
        self.assertIn("VariantList=,us,uk", plasma.read_text())
        wrapper = (self.xkb / "symbols/eurokb").read_text()
        self.assertIn('include "eurokb_us(basic)"', wrapper)
        self.assertNotIn("eurokb_uk", wrapper)
        self.invoke("--uninstall", "-y")
        self.assertEqual(self.files(), {})

    def gnome_sources(self, value=None):
        import ast
        self.env["XDG_CURRENT_DESKTOP"] = "ubuntu:GNOME"
        schema = "org.gnome.desktop.input-sources"
        if value is not None:
            subprocess.run(["gsettings", "set", schema, "sources", repr(value)],
                           env=self.env, check=True)
        result = subprocess.check_output(["gsettings", "get", schema, "sources"],
                                         text=True, env=self.env)
        return ast.literal_eval(result.removeprefix("@a(ss) "))

    @unittest.skipUnless(HAS_GNOME, "requires GNOME settings and PyGObject")
    def test_gnome_sources(self):
        original = [("xkb", "gb"), ("ibus", "mozc-jp")]
        self.gnome_sources(original)
        install = ("--install", "uk", "us", "pmdci-uk")
        output = self.invoke(*install, "--dry-run")
        self.assertIn("GNOME input sources will be updated", output)
        self.assertEqual(self.gnome_sources(), original)
        self.assertFalse(self.xkb.exists())
        self.invoke(*install, "-y")
        added = [("xkb", k) for k in ("eurokb+uk", "eurokb+us", "pmdci+uk")]
        self.assertEqual(self.gnome_sources(), original + added)
        self.assertIn("No changes", self.invoke(*install, "-y"))
        self.gnome_sources(original + added[1:])
        self.invoke("--install", "uk", "-y")
        self.assertEqual(self.gnome_sources(), original + added[1:] + added[:1])
        self.gnome_sources([("xkb", "eurokb"), added[1], ("xkb", "fr")] + original)
        self.invoke("--remove", "uk", "-y")
        self.assertEqual(self.gnome_sources(), [added[1], ("xkb", "fr")] + original)
        self.invoke("--uninstall", "-y")
        self.assertEqual(self.gnome_sources(), [("xkb", "fr")] + original)

    @unittest.skipUnless(HAS_GNOME, "requires GNOME settings and PyGObject")
    def test_gnome_last_keyboard(self):
        self.gnome_sources([("xkb", "gb")])
        self.invoke("--install", "uk", "-y")
        self.gnome_sources([("xkb", "eurokb+uk")])
        before = self.files()
        self.assertIn("last keyboard", self.invoke("--uninstall", "-y", success=False))
        self.assertEqual(self.files(), before)

    @unittest.skipUnless(HAS_GNOME, "requires GNOME settings and PyGObject")
    def test_gnome_preserves_us_default_when_adding_uk(self):
        self.gnome_sources([("xkb", "gb")])
        self.invoke("--install", "us", "-y")
        self.gnome_sources([("xkb", "eurokb")])
        self.invoke("--install", "uk", "-y")
        self.assertEqual(self.gnome_sources(), [("xkb", "eurokb+us"), ("xkb", "eurokb+uk")])

    def test_conflicts(self):
        self.compose.symlink_to(self.home / "other")
        self.invoke("--install", "uk", "-y", success=False)
        self.assertTrue(self.compose.is_symlink())
        self.assertFalse(self.xkb.exists())
        self.compose.unlink()
        self.invoke("--install", "uk", "-y")
        self.compose.write_text("# user edit")
        prior = self.files()
        self.invoke("--uninstall", "-y", success=False)
        self.assertEqual(self.files(), prior)

    def test_pipe(self):
        # Substitute a local archive for GitHub. Bash reads the launcher on stdin.
        with ZipFile(self.home / "main.zip", "w") as archive:
            for name in ["tools/install_linux.py", "src/DOXdesk_eurokb/UK/Linux/symbols/eurokb_uk",
                         "src/DOXdesk_eurokb/UK/Linux/XCompose"]:
                archive.write(ROOT / name, "pan-eu-kbd-main/" + name)
        curl = self.home / "curl"
        curl.write_text('#!/bin/bash\ncp main.zip "${!#}"\n')
        curl.chmod(0o700)
        self.env["PATH"] = str(self.home) + ":" + self.env["PATH"]
        self.invoke("--install", "uk", "-y", pipe=True)
        self.assertTrue(self.compose.exists())

    def test_macos(self):
        uname = self.home / "uname"
        uname.write_text("#!/bin/sh\necho Darwin\n")
        uname.chmod(0o700)
        self.env["PATH"] = str(self.home) + ":" + self.env["PATH"]
        before = self.files()
        self.assertIn("macOS", self.invoke(success=False))
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()
