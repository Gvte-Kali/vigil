import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vigil import yara_manager as manager
from vigil.yara_catalogue import catalogue_entries

try:
    import yara
except ImportError:
    yara = None


@unittest.skipIf(yara is None, "optional yara-python unavailable")
class BundledYaraTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for attribute, value in (("CUSTOM", self.root / "custom.yar"),
                                 ("_cache_directory", lambda _: self.root / "cache")):
            fixture = patch.object(manager, attribute, value)
            fixture.start()
            self.addCleanup(fixture.stop)

    def test_manifest_rules_compile_with_strict_profile_superset(self):
        manifest = manager.bundled_manifest()
        standard, _ = manager.snapshot("standard")
        deep, _ = manager.snapshot("deep")
        expected = {"Vigil_EICAR_Test_File"}
        for row in manifest:
            license_path = manager.OFFICIAL.parent / row["license_file"]
            self.assertTrue(license_path.is_file())
            if row["profile"] == "standard":
                expected.update(row["ids"])
            path = manager.OFFICIAL.parent / row["path"]
            rules = yara.compile(source=manager._read(path), error_on_warning=True, includes=False)
            self.assertEqual({rule.identifier for rule in rules}, set(row["ids"]))
        self.assertEqual({rule.identifier for rule in standard}, expected)
        self.assertLess(expected, {rule.identifier for rule in deep})
        training = b"Meterpreter, ransomware, IP 192.0.2.1, powershell -EncodedCommand ZgA="
        self.assertEqual(deep.match(data=training, timeout=5), [])
        self.assertEqual(manager.profile_status()["deep"]["state"], "ready")

    def test_atr_mixed_sources_keep_only_reviewed_rules(self):
        from vigil.yara_catalogue import namespace_origin

        standard, _ = manager.snapshot("standard")
        deep, _ = manager.snapshot("deep")
        names = {rule.identifier for rule in deep}
        self.assertIn("HermeticWiper", {rule.identifier for rule in standard})
        self.assertIn("RANSOM_Darkside_DLL_May2021", names)
        self.assertTrue(names.isdisjoint({"Lockbit2_Jul21", "shadowspawn_utility", "RANSOM_Darkside"}))
        namespaces = {namespace for namespace in manager._source_snapshot("deep")[0]
                      if namespace.startswith("atr_")}
        self.assertEqual(len(namespaces), 21)
        self.assertTrue(all(namespace_origin(ns)["collection"] == "atr" for ns in namespaces))

    def test_bart_blaze_crylock_requires_pe_context(self):
        from vigil.yara_catalogue import namespace_origin

        standard, _ = manager.snapshot("standard")
        markers = b"///END COMMANDS LIST\x00///END PROCESSES KILL LIST"
        self.assertFalse(any(match.rule == "CryLock" for match in standard.match(data=markers)))
        header = bytearray(128)
        header[:2] = b"MZ"
        header[60:64] = (64).to_bytes(4, "little")
        header[64:68] = b"PE\0\0"
        match = next(match for match in standard.match(data=bytes(header) + markers)
                     if match.rule == "CryLock")
        self.assertEqual(namespace_origin(match.namespace)["collection"], "bart-blaze")

    def test_jpcert_profiles_and_mandiant_contextual_exclusion(self):
        standard, _ = manager.snapshot("standard")
        deep, _ = manager.snapshot("deep")
        std = {rule.identifier for rule in standard}
        all_names = {rule.identifier for rule in deep}
        self.assertIn("APT10_ANEL_dll", std)
        self.assertNotIn("APT10_ANEL_lnk", std)
        self.assertIn("APT10_ANEL_lnk", all_names)
        self.assertTrue(all_names.isdisjoint({"APT_Backdoor_MacOS_GORAT_1",
                                              "BlackTech_AresPYDoor_str", "malware_SysrvBot"}))

    def test_volexity_profile_split_and_exploit_exclusion(self):
        standard, _ = manager.snapshot("standard")
        deep, _ = manager.snapshot("deep")
        std = {rule.identifier for rule in standard}
        all_names = {rule.identifier for rule in deep}
        self.assertIn("apt_malware_win_uta0560_grimwedge_loader", std)
        self.assertNotIn("apt_malware_golang_brickstorm", std)
        self.assertIn("apt_malware_golang_brickstorm", all_names)
        self.assertTrue(all_names.isdisjoint({"apt_exploit_js_v8_renderer_bug",
                                              "apt_exploit_win_alpc_lpe_sep26"}))

    def test_eset_originals_are_confined_to_deep(self):
        from vigil.yara_catalogue import namespace_origin

        standard, _ = manager.snapshot("standard")
        deep, _ = manager.snapshot("deep")
        eset = {"moose_1", "moose_2", "onimiki"}
        self.assertTrue(eset.isdisjoint(rule.identifier for rule in standard))
        self.assertTrue(eset <= {rule.identifier for rule in deep})
        namespaces = [ns for ns in manager._source_snapshot("deep")[0] if ns.startswith("eset_")]
        self.assertEqual(len(namespaces), 2)
        self.assertTrue(all(namespace_origin(ns)["collection"] == "eset" for ns in namespaces))

    def test_rejects_manifest_digest_mismatch(self):
        rows = manager.bundled_manifest()
        rows[0] = {**rows[0], "sha256": "0" * 64}
        with patch.object(manager, "bundled_manifest", return_value=rows):
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                manager.snapshot("standard")

    def test_deep_import_and_failed_duplicate_preserve_previous_rules(self):
        source = self.root / "analyst.yara"
        source.write_text('rule AnalystMarker { strings: $a = "VIGIL_QA_MARKER_2026" condition: $a }')
        result = manager.import_rules(source, "deep")
        target = Path(result["custom_path"])
        previous = target.read_bytes()
        entries, diagnostic = catalogue_entries()
        self.assertEqual(diagnostic, "")
        self.assertEqual([(row["identifier"], row["profile"]) for row in entries if row["origin"] == "custom"],
                         [("AnalystMarker", "deep")])
        self.assertTrue(any(row["origin"] == "bundled" for row in entries))
        standard, _ = manager.snapshot("standard")
        deep, _ = manager.snapshot("deep")
        self.assertEqual(standard.match(data=b"VIGIL_QA_MARKER_2026"), [])
        self.assertEqual([r.rule for r in deep.match(data=b"VIGIL_QA_MARKER_2026")], ["AnalystMarker"])
        with self.assertRaisesRegex(ValueError, "already imported"):
            manager.import_rules(source, "deep")
        self.assertEqual(target.read_bytes(), previous)

    def test_collection_batch_and_rollback(self):
        source = self.root / "batch.yar"
        source.write_text('rule BatchMarker { strings: $a = "VIGIL_BATCH_MARKER" condition: $a }')
        manager.import_rules(source, "standard")
        record = manager.import_inventory()[0]
        key = record["key"]
        repository = manager.bundled_manifest()[0]["repository"]
        manager.change_imports([("standard", key, "disable")], disabled={repository})
        self.assertFalse(manager.import_inventory()[0]["active"])
        self.assertEqual(manager.disabled_collections(), {repository})
        for profile in ("standard", "deep"):
            rules, _ = manager.snapshot(profile)
            self.assertNotIn("BatchMarker", {r.identifier for r in rules})
        original = manager.prepare_profiles
        with patch.object(manager, "prepare_profiles", side_effect=[RuntimeError("test failure"), {}]):
            with self.assertRaisesRegex(RuntimeError, "test failure"):
                manager.change_imports([("standard", key, "delete")], disabled=set())
        self.assertEqual(manager.disabled_collections(), {repository})
        self.assertEqual(manager.import_inventory()[0]["key"], key)
        manager.change_imports([("standard", key, "enable")], disabled=set())
        for profile in ("standard", "deep"):
            rules, _ = manager.snapshot(profile)
            self.assertIn("BatchMarker", {r.identifier for r in rules})
        manager.change_imports([("standard", key, "delete")])
        self.assertEqual(manager.import_inventory(), [])

    def test_unsafe_state_permissions(self):
        directory = self.root / "unsafe-state"
        directory.mkdir()
        directory.chmod(0o777)
        with self.assertRaisesRegex(ValueError, "writable by other users"):
            manager._check_store_directory(directory)
        directory.chmod(0o700)
        manager._check_store_directory(directory)

    def test_symlink_state_directory_rejected(self):
        directory = self.root / "real-state"
        directory.mkdir()
        alias = self.root / "alias-state"
        alias.symlink_to(directory, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Unsafe YARA state directory"):
            manager._check_store_directory(alias)

    def test_interrupted_transaction_recovers_on_scan(self):
        source = self.root / "recovery.yar"
        source.write_text('rule RecoveryMarker { condition: true }')
        result = manager.import_rules(source, "standard")
        target = Path(result["custom_path"])
        original = target.read_bytes()
        manager._begin_transaction([target, target.with_suffix(".disabled")])
        target.unlink()
        target.with_suffix(".disabled").touch()
        rules, _ = manager.snapshot("standard")
        self.assertIn("RecoveryMarker", {r.identifier for r in rules})
        self.assertEqual(target.read_bytes(), original)
        self.assertFalse(target.with_suffix(".disabled").exists())
        self.assertFalse((manager.CUSTOM.parent / ".pending-transaction.json").exists())

    def test_logical_removal_and_restoration(self):
        entry = manager.bundled_manifest()[0]
        repository = entry["repository"]
        manager.change_imports([], removed={repository})
        rows, diagnostic = catalogue_entries()
        self.assertEqual(diagnostic, "")
        self.assertFalse(any(row.get("repository") == repository for row in rows))
        rules, _ = manager.snapshot("deep")
        self.assertTrue(set(entry["ids"]).isdisjoint(r.identifier for r in rules))
        manager.change_imports([], removed=set(), disabled={repository})
        rows, diagnostic = catalogue_entries()
        self.assertEqual(diagnostic, "")
        restored = [row for row in rows if row.get("repository") == repository]
        self.assertTrue(restored)
        self.assertTrue(all(not row["active"] for row in restored))
        manager.change_imports([], disabled=set())

    def test_disabled_custom_remains_in_catalogue(self):
        source = self.root / "visible.yar"
        source.write_text('rule VisibleMarker { condition: true }')
        manager.import_rules(source, "standard")
        record = manager.import_inventory()[0]
        manager.change_imports([("standard", record["key"], "disable")])
        rows, diagnostic = catalogue_entries()
        self.assertEqual(diagnostic, "")
        row = next(row for row in rows if row["identifier"] == "VisibleMarker")
        self.assertFalse(row["active"])
        self.assertEqual(row["filename"], "visible.yar")

    def test_real_process_exit_recovery(self):
        import os
        source = self.root / "crash.yar"
        source.write_text('rule CrashMarker { condition: true }')
        target = Path(manager.import_rules(source, "standard")["custom_path"])
        pid = os.fork()
        if pid == 0:
            try:
                with manager._store_lock():
                    manager._begin_transaction([target])
                    target.unlink()
                    os._exit(73)
            except BaseException:
                os._exit(74)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 73)
        rules, _ = manager.snapshot("standard")
        self.assertIn("CrashMarker", {r.identifier for r in rules})
        self.assertTrue(target.exists())

    def test_scan_waits_for_collection_lock(self):
        import os
        import fcntl
        with manager._store_lock():
            pid = os.fork()
            if pid == 0:
                try:
                    fd = os.open(manager.CUSTOM.parent / ".lock", os.O_RDWR)
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        os._exit(0)
                    os._exit(1)
                except BaseException:
                    os._exit(2)
            _, status = os.waitpid(pid, 0)
            self.assertEqual(os.waitstatus_to_exitcode(status), 0)
