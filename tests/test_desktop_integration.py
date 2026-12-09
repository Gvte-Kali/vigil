import os
import tempfile
import unittest
from pathlib import Path
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch

from vigil.desktop_integration import checked_descriptor, graphical_user, prepare_view, reveal_in_file_manager, mounted_view_permissions, dispatch_viewing_copy


class DesktopIntegrationTest(unittest.TestCase):
    def test_viewing_copy_is_distinct_read_only_and_keeps_original_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = Path(tmp) / "case"
            scope.mkdir()
            source = scope / "contenu"
            source.write_bytes(b"synthetic text")
            source.chmod(0o400)
            before = source.stat()
            copy = prepare_view(Path(tmp) / "cases.sqlite", source, "note & spaces.txt", scope=scope)
            self.assertNotEqual(source, copy)
            self.assertTrue(copy.is_relative_to(Path(tmp) / "viewing-copies"))
            self.assertEqual(copy.read_bytes(), b"synthetic text")
            self.assertEqual(copy.stat().st_mode & 0o777, 0o400)
            self.assertEqual(source.stat().st_mtime_ns, before.st_mtime_ns)

    def test_executable_magic_and_symlinks_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            scope = Path(tmp) / "case"
            scope.mkdir()
            source = scope / "note.txt"
            source.write_bytes(b"\x7fELFsynthetic")
            with self.assertRaisesRegex(ValueError, "Executable"):
                prepare_view(state, source, source.name, scope=scope)
            link = scope / "link.txt"
            link.symlink_to(source)
            with self.assertRaises(ValueError):
                prepare_view(state, link, link.name, scope=scope)
            with self.assertRaises(FileNotFoundError):
                with checked_descriptor(scope / "missing.txt", scope=scope):
                    self.fail("missing file opened")
            self.assertFalse((state.parent / "viewing-copies").exists())

    def test_reveal_is_optional_and_root_cannot_open_a_graphical_application(self):
        with patch("vigil.desktop_integration.shutil.which", return_value=None):
            self.assertFalse(reveal_in_file_manager(Path("/tmp/fixture")))
        with patch("vigil.desktop_integration.os.geteuid", return_value=0), \
                patch.dict("os.environ", {"WAYLAND_DISPLAY": "fixture"}):
            self.assertFalse(graphical_user())


    def test_execute_bits_require_verified_readonly_noexec_mount(self):
        flags = os.ST_RDONLY | os.ST_NOEXEC
        with patch("vigil.desktop_integration.os.fstatvfs", return_value=SimpleNamespace(f_flag=flags)):
            self.assertTrue(mounted_view_permissions(123, ("/investigation/usb", 42)))
            self.assertFalse(mounted_view_permissions(123, None))
        for flags in (0, os.ST_RDONLY, os.ST_NOEXEC):
            with patch("vigil.desktop_integration.os.fstatvfs", return_value=SimpleNamespace(f_flag=flags)):
                self.assertFalse(mounted_view_permissions(123, ("/investigation/usb", 42)))

    def test_mounted_document_copy_does_not_allow_executable_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "note.txt"
            source.write_bytes(b"synthetic text")
            source.chmod(0o755)
            state = root / "cases.sqlite"
            with self.assertRaisesRegex(ValueError, "Execute permissions"):
                prepare_view(state, source, source.name, scope=root)

            @contextmanager
            def descriptor(*args, **kwargs):
                fd = os.open(source, os.O_RDONLY)
                try:
                    yield fd
                finally:
                    os.close(fd)

            with patch("vigil.desktop_integration.checked_descriptor", descriptor), \
                 patch("vigil.desktop_integration.mounted_view_permissions", return_value=True):
                for name, payload in (("note.txt", b"synthetic text"),
                                      ("report.pdf", b"%PDF-1.7 fixture"),
                                      ("report.docx", b"PK\\x03\\x04 fixture"),
                                      ("photo.png", b"\\x89PNG\\r\\n\\x1a\\n fixture")):
                    with self.subTest(name=name):
                        source.write_bytes(payload)
                        copy = prepare_view(state, source, name, mount=("/investigation/usb", 42))
                        self.assertEqual(copy.read_bytes(), payload)
                        self.assertEqual(copy.stat().st_mode & 0o777, 0o400)
                        self.assertEqual(source.stat().st_mode & 0o777, 0o755)
                        self.assertEqual(source.read_bytes(), payload)
                source.write_bytes(b"MZsynthetic")
                with self.assertRaisesRegex(ValueError, "Executable content"):
                    prepare_view(state, source, source.name, mount=("/investigation/usb", 42))
                with self.assertRaises(ValueError):
                    prepare_view(state, source, "payload.exe", mount=("/investigation/usb", 42))

    def test_default_viewer_receives_absolute_local_path_not_uri(self):
        path = Path("/tmp/viewing-copies/view-fixture/note & spaces.txt")
        process = Mock()
        process.wait.return_value = 0
        with patch("vigil.desktop_integration.shutil.which", return_value="/usr/bin/xdg-open"), \
             patch("vigil.desktop_integration.subprocess.Popen", return_value=process) as launch:
            dispatch_viewing_copy(path)
        self.assertEqual(launch.call_args.args[0], ["/usr/bin/xdg-open", str(path)])
