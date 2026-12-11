import importlib.machinery
import importlib.util
import argparse
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
LOADER = importlib.machinery.SourceFileLoader("agent_kit", str(ROOT / "bin" / "agent-kit"))
SPEC = importlib.util.spec_from_loader("agent_kit", LOADER)
agent_kit = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(agent_kit)


class ManagedSyncTests(unittest.TestCase):
    def test_diff_and_doctor_detect_missing_owned_file_despite_metadata(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            agent_kit.copy_assets(root, "generic")
            (root / ".agent-framework.toml").write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n',
                encoding="utf-8",
            )
            critical = root / agent_kit.MANAGED_REL / "core" / "delegation.md"
            critical.unlink()

            diff_output = io.StringIO()
            with contextlib.redirect_stdout(diff_output):
                agent_kit.command_diff(argparse.Namespace(root=str(root)))
            self.assertIn("MANAGED_ASSETS: change", diff_output.getvalue())

            doctor_output = io.StringIO()
            with contextlib.redirect_stdout(doctor_output):
                with self.assertRaises(SystemExit):
                    agent_kit.command_doctor(argparse.Namespace(root=str(root)))
            self.assertIn("managed assets stale or modified", doctor_output.getvalue())

            agent_kit.copy_assets(root, "generic")
            self.assertTrue(critical.is_file())

    def test_unknown_collision_fails_closed_and_retains_data(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            agent_kit.copy_assets(root, "generic")
            destination = root / agent_kit.MANAGED_REL
            collision = destination / "core" / "delegation.md"
            collision.write_text("consumer extension\n", encoding="utf-8")
            metadata_path = destination / "metadata.toml"
            metadata = metadata_path.read_text(encoding="utf-8")
            inventory = json.loads(agent_kit.load_toml(metadata_path)["framework_inventory"])
            inventory.pop("core/delegation.md")
            metadata_path.write_text(
                metadata.replace(
                    json.dumps(json.dumps(agent_kit.metadata_inventory(agent_kit.load_toml(metadata_path)), sort_keys=True)),
                    json.dumps(json.dumps(inventory, sort_keys=True)),
                ),
                encoding="utf-8",
            )

            with self.assertRaises(SystemExit):
                agent_kit.copy_assets(root, "generic")
            self.assertEqual("consumer extension\n", collision.read_text(encoding="utf-8"))

    def test_generated_runtime_files_are_not_staged_or_carried_as_extensions(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            agent_kit.copy_assets(root, "generic")
            destination = root / agent_kit.MANAGED_REL
            cache = destination / "state" / "__pycache__" / "local.pyc"
            runtime = root / ".agent-managed" / "runtime" / "generated.json"
            cache.parent.mkdir(parents=True)
            runtime.parent.mkdir(parents=True)
            cache.write_bytes(b"local cache")
            runtime.write_text("local runtime", encoding="utf-8")
            metadata = destination / "metadata.toml"
            metadata.write_text(
                "\n".join(
                    'framework_sha256 = "stale"' if line.startswith("framework_sha256 = ") else line
                    for line in metadata.read_text(encoding="utf-8").splitlines()
                ) + "\n",
                encoding="utf-8",
            )

            agent_kit.copy_assets(root, "generic")

            self.assertFalse(cache.exists())
            self.assertEqual("local runtime", runtime.read_text(encoding="utf-8"))

    def test_sync_failure_after_asset_replacement_restores_previous_installation(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / ".agent-framework.toml").write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n',
                encoding="utf-8",
            )
            agent_kit.copy_assets(root, "generic")
            marker = root / agent_kit.MANAGED_REL / "core" / "delegation.md"
            marker.write_text("previous installation\n", encoding="utf-8")
            args = argparse.Namespace(
                root=str(root), update_manifest=False, replace_managed=False,
                refresh_models=False, discover_models=False, orchestrator_model=None,
                reuse_model_lock=False, memory_workspace=None, memory_project=None,
            )
            with mock.patch.object(agent_kit, "sync_agents", side_effect=OSError("later sync failure")):
                with self.assertRaises(OSError):
                    agent_kit.command_sync(args)
            self.assertEqual("previous installation\n", marker.read_text(encoding="utf-8"))

    def test_sync_double_fault_reports_and_retains_recovery_backup(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / ".agent-framework.toml").write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n',
                encoding="utf-8",
            )
            agent_kit.copy_assets(root, "generic")
            args = argparse.Namespace(
                root=str(root), update_manifest=False, replace_managed=False,
                refresh_models=False, discover_models=False, orchestrator_model=None,
                reuse_model_lock=False, memory_workspace=None, memory_project=None,
            )
            stderr = io.StringIO()
            with mock.patch.object(agent_kit, "sync_agents", side_effect=OSError("later sync failure")):
                with mock.patch.object(
                    agent_kit, "restore_sync_snapshot",
                    side_effect=OSError("restore failure"),
                ):
                    with contextlib.redirect_stderr(stderr):
                        with self.assertRaises(OSError):
                            agent_kit.command_sync(args)
            self.assertIn("SYNC_ROLLBACK: restore failed; backup", stderr.getvalue())
            self.assertTrue((root / ".agent-managed" / ".agent-engineering-framework.previous").is_dir())

    def test_sync_preserves_extensions_and_noop_creates_no_backup(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            agent_kit.copy_assets(root, "generic")
            extension = root / agent_kit.MANAGED_REL / "plugins" / "local.py"
            extension.parent.mkdir()
            extension.write_text("local extension\n", encoding="utf-8")
            manifest = root / ".agent-framework.toml"
            memory = root / ".ai-memory.toml"
            manifest.write_text("manifest\n", encoding="utf-8")
            memory.write_text("memory\n", encoding="utf-8")

            agent_kit.copy_assets(root, "generic")

            self.assertEqual(extension.read_text(encoding="utf-8"), "local extension\n")
            self.assertEqual(manifest.read_text(encoding="utf-8"), "manifest\n")
            self.assertEqual(memory.read_text(encoding="utf-8"), "memory\n")
            self.assertFalse((root / ".agent-managed" / ".agent-engineering-framework.previous").exists())

    def test_failed_rotation_restores_destination_and_keeps_previous(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            agent_kit.copy_assets(root, "generic")
            destination = root / agent_kit.MANAGED_REL
            marker = destination / "core" / "marker.txt"
            marker.write_text("old\n", encoding="utf-8")
            metadata = destination / "metadata.toml"
            metadata.write_text(
                metadata.read_text(encoding="utf-8")
                .replace("framework_sha256", "stale_framework_sha256")
                .replace("content_sha256", "stale_sha256"),
                encoding="utf-8",
            )

            original_replace = agent_kit.os.replace
            calls = 0

            def fail_on_install(source, target):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("injected install failure")
                return original_replace(source, target)

            with mock.patch.object(agent_kit.os, "replace", side_effect=fail_on_install):
                with self.assertRaises(OSError):
                    agent_kit.copy_assets(root, "generic")

            self.assertEqual(marker.read_text(encoding="utf-8"), "old\n")
            self.assertTrue((root / ".agent-managed" / ".agent-engineering-framework.previous").is_dir())

    def test_failed_rotation_reports_backup_when_asset_restore_also_fails(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            agent_kit.copy_assets(root, "generic")
            destination = root / agent_kit.MANAGED_REL
            metadata = destination / "metadata.toml"
            metadata.write_text(
                metadata.read_text(encoding="utf-8").replace(
                    f'framework_sha256 = "{agent_kit.expected_digest("generic")}"',
                    'framework_sha256 = "stale"',
                ),
                encoding="utf-8",
            )
            original_replace = agent_kit.os.replace
            original_copytree = agent_kit.shutil.copytree
            calls = 0

            def fail_install(source, target):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("injected install failure")
                return original_replace(source, target)

            def fail_restore(source, target, *args, **kwargs):
                if Path(source).name == ".agent-engineering-framework.previous":
                    raise OSError("injected restore failure")
                return original_copytree(source, target, *args, **kwargs)

            stderr = io.StringIO()
            with mock.patch.object(agent_kit.os, "replace", side_effect=fail_install):
                with mock.patch.object(agent_kit.shutil, "copytree", side_effect=fail_restore):
                    with contextlib.redirect_stderr(stderr):
                        with self.assertRaises(OSError):
                            agent_kit.copy_assets(root, "generic")
            self.assertIn("SYNC_ASSET_ROLLBACK: restore failed; retained backup", stderr.getvalue())
            self.assertTrue((root / ".agent-managed" / ".agent-engineering-framework.previous").is_dir())

    def test_legacy_layout_without_inventory_upgrades_with_backup_and_keeps_extensions(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            agent_kit.copy_assets(root, "generic")
            destination = root / agent_kit.MANAGED_REL
            metadata = destination / "metadata.toml"
            lines = [
                line
                for line in metadata.read_text(encoding="utf-8").splitlines()
                if not line.startswith(("framework_inventory = ", "framework_sha256 = "))
            ]
            lines = [
                'framework_version = "1.9.0"' if line.startswith("framework_version = ") else line
                for line in lines
            ]
            metadata.write_text("\n".join(lines) + "\n", encoding="utf-8")
            legacy_file = destination / "core" / "delegation.md"
            legacy_file.write_text("legacy managed content\n", encoding="utf-8")
            extension = destination / "plugins" / "legacy-extension.py"
            extension.parent.mkdir(parents=True, exist_ok=True)
            extension.write_text("local extension\n", encoding="utf-8")

            agent_kit.copy_assets(root, "generic")

            self.assertNotEqual("legacy managed content\n", legacy_file.read_text(encoding="utf-8"))
            self.assertEqual("local extension\n", extension.read_text(encoding="utf-8"))
            upgraded = agent_kit.load_toml(metadata)
            self.assertTrue(agent_kit.metadata_inventory(upgraded))
            self.assertEqual(agent_kit.VERSION, upgraded["framework_version"])
            backups = list((root / ".agent-managed" / "backups").glob("legacy-*-migration"))
            self.assertEqual(1, len(backups))

    def test_retained_recovery_backup_blocks_next_sync_without_removal(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / ".agent-framework.toml").write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n',
                encoding="utf-8",
            )
            agent_kit.copy_assets(root, "generic")
            args = argparse.Namespace(
                root=str(root), update_manifest=False, replace_managed=False,
                refresh_models=False, discover_models=False, orchestrator_model=None,
                reuse_model_lock=False, memory_workspace=None, memory_project=None,
            )
            with mock.patch.object(agent_kit, "sync_agents", side_effect=OSError("later sync failure")):
                with mock.patch.object(
                    agent_kit, "restore_sync_snapshot",
                    side_effect=OSError("restore failure"),
                ):
                    with contextlib.redirect_stderr(io.StringIO()):
                        with self.assertRaises(OSError):
                            agent_kit.command_sync(args)
            retained = root / ".agent-managed" / ".agent-engineering-framework.previous"
            self.assertTrue(retained.is_dir())

            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                with self.assertRaises(SystemExit):
                    agent_kit.command_sync(args)
            self.assertIn("UNRESOLVED_RECOVERY_BACKUP", stderr.getvalue())
            self.assertTrue(retained.is_dir())

    def test_sync_fails_closed_on_consumer_lock_contention(self):
        import fcntl

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / ".agent-framework.toml").write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n',
                encoding="utf-8",
            )
            agent_kit.copy_assets(root, "generic")
            args = argparse.Namespace(
                root=str(root), update_manifest=False, replace_managed=False,
                refresh_models=False, discover_models=False, orchestrator_model=None,
                reuse_model_lock=False, memory_workspace=None, memory_project=None,
            )
            lock_path = root / agent_kit.SYNC_LOCK
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            with lock_path.open("a+") as held:
                fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    with self.assertRaises(SystemExit):
                        agent_kit.command_sync(args)
            self.assertIn("SYNC_BUSY", stderr.getvalue())

    def test_sync_rollback_restores_all_owned_paths_after_late_failure(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            manifest = root / ".agent-framework.toml"
            manifest.write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n',
                encoding="utf-8",
            )
            agent_kit.copy_assets(root, "generic")
            agents = root / "AGENTS.md"
            agents.write_text("before agents\n", encoding="utf-8")
            memory = root / ".ai-memory.toml"
            memory.write_text("before memory\n", encoding="utf-8")
            record = root / agent_kit.HARNESS_RECORD
            record.parent.mkdir(parents=True, exist_ok=True)
            record.write_text("{}\n", encoding="utf-8")
            catalog = root / agent_kit.model_catalog.LOCK_PATH
            catalog.parent.mkdir(parents=True, exist_ok=True)
            catalog.write_text('{"before": "catalog"}\n', encoding="utf-8")
            command = root / ".opencode" / "commands" / "latest.md"
            command.parent.mkdir(parents=True, exist_ok=True)
            command.write_text("before command\n", encoding="utf-8")
            adapter = root / ".opencode" / "agents" / "developer.md"
            adapter.parent.mkdir(parents=True, exist_ok=True)
            adapter.write_text("before adapter\n", encoding="utf-8")
            managed = root / agent_kit.MANAGED_REL / "core" / "delegation.md"
            managed.write_text("before managed\n", encoding="utf-8")
            before_manifest = manifest.read_bytes()
            invented = root / ".opencode" / "agents" / "invented.md"

            def late_failure(_args):
                manifest.write_text("changed manifest\n", encoding="utf-8")
                agents.write_text("changed agents\n", encoding="utf-8")
                memory.write_text("changed memory\n", encoding="utf-8")
                record.write_text('{"changed": true}\n', encoding="utf-8")
                catalog.write_text('{"changed": "catalog"}\n', encoding="utf-8")
                command.write_text("changed command\n", encoding="utf-8")
                adapter.write_text("changed adapter\n", encoding="utf-8")
                managed.write_text("changed managed\n", encoding="utf-8")
                invented.write_text("created by failed sync\n", encoding="utf-8")
                raise OSError("late write failure")

            args = argparse.Namespace(
                root=str(root), update_manifest=False, replace_managed=False,
                refresh_models=False, discover_models=False, orchestrator_model=None,
                reuse_model_lock=False, memory_workspace=None, memory_project=None,
            )
            with mock.patch.object(agent_kit, "_perform_sync", side_effect=late_failure):
                with self.assertRaises(OSError):
                    agent_kit.command_sync(args)

            self.assertEqual(before_manifest, manifest.read_bytes())
            self.assertEqual("before agents\n", agents.read_text(encoding="utf-8"))
            self.assertEqual("before memory\n", memory.read_text(encoding="utf-8"))
            self.assertEqual("{}\n", record.read_text(encoding="utf-8"))
            self.assertEqual('{"before": "catalog"}\n', catalog.read_text(encoding="utf-8"))
            self.assertEqual("before command\n", command.read_text(encoding="utf-8"))
            self.assertEqual("before adapter\n", adapter.read_text(encoding="utf-8"))
            self.assertEqual("before managed\n", managed.read_text(encoding="utf-8"))
            self.assertFalse(invented.exists())

if __name__ == "__main__":
    unittest.main()
