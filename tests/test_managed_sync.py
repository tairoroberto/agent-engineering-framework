import importlib.machinery
import importlib.util
import argparse
import contextlib
import io
import json
import tempfile
import unittest
import hashlib
import subprocess
import sys
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
LOADER = importlib.machinery.SourceFileLoader("agent_kit", str(ROOT / "bin" / "agent-kit"))
SPEC = importlib.util.spec_from_loader("agent_kit", LOADER)
agent_kit = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(agent_kit)


class ManagedSyncTests(unittest.TestCase):
    def test_project_codex_config_remains_unmanaged(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            config = root / ".codex/config.toml"
            config.parent.mkdir()
            original = b'[mcp_servers.local]\ncommand = "local"\n'
            config.write_bytes(original)
            data = {"profile": "laravel", "harnesses": ["codex"]}
            for replace in (False, True):
                agent_kit.sync_harness_adapters(root, data, replace_managed=replace)
                self.assertEqual(config.read_bytes(), original)
                self.assertNotIn(".codex/config.toml", json.loads((root / agent_kit.HARNESS_RECORD).read_text()))
            agent_kit.prune_obsolete_managed_adapters(root, dict(data, harnesses=[]))
            self.assertEqual(config.read_bytes(), original)

            config.unlink()
            config.symlink_to("local.toml")
            agent_kit.sync_harness_adapters(root, data)
            self.assertTrue(config.is_symlink())

    def test_sync_removes_retired_owned_runtime_preserving_local_extension(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            agent_kit.copy_assets(root, "generic")
            tree = root / agent_kit.MANAGED_REL
            retired = tree / "state/decision_jev.py"
            retired.write_text("# retired experimental adapter\n")
            local = tree / "state/project_extension.py"
            local.write_text("# local extension\n")
            metadata = tree / "metadata.toml"
            inventory = agent_kit.metadata_inventory(agent_kit.load_toml(metadata))
            inventory["state/decision_jev.py"] = hashlib.sha256(retired.read_bytes()).hexdigest()
            text = metadata.read_text()
            lines = [line for line in text.splitlines() if not line.startswith("framework_inventory = ")]
            metadata.write_text("\n".join(lines) + "\nframework_inventory = " +
                                json.dumps(json.dumps(inventory, sort_keys=True)) + "\n")
            agent_kit.copy_assets(root, "generic")
            self.assertFalse(retired.exists())
            self.assertEqual("# local extension\n", local.read_text())

    def test_manifest_edit_after_merge_is_preserved(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            manifest = root / '.agent-framework.toml'
            manifest.write_text('profile = "generic"\nframework_version = "1"\nharnesses = ["opencode"]\n')
            original = agent_kit.rebuild_manifest
            manifest.write_text(manifest.read_text() + '[decision]\nenabled = false\n')
            def edit(text):
                result = original(text)
                manifest.write_text(text + '# editor\n')
                return result
            with mock.patch.object(agent_kit, 'rebuild_manifest', side_effect=edit):
                with self.assertRaisesRegex(ValueError, 'manifest changed'):
                    agent_kit.update_manifest(root)
            self.assertTrue(manifest.read_text().endswith('# editor\n'))

    def test_external_delete_and_failed_publication_are_not_rolled_back(self):
        for case in ('delete', 'failed', 'replace', 'permissions', 'hardlink'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                (root / '.agent-framework.toml').write_text(
                    'profile = "generic"\nframework_version = "1"\nharnesses = ["opencode"]\n')
                leaf = root / 'AGENTS.md'
                replace = agent_kit.os.replace
                def collide(source, target):
                    if Path(target) == leaf:
                        leaf.write_bytes(b'new')
                        raise OSError('publication failed')
                    replace(source, target)
                def perform(_args):
                    if case == 'failed':
                        with mock.patch.object(agent_kit.os, 'replace', side_effect=collide):
                            agent_kit.write_bytes_atomic(leaf, b'new')
                    leaf.write_bytes(b'old')
                    leaf.chmod(0o644)
                    agent_kit.write_bytes_atomic(leaf, b'new')
                    if case == 'delete':
                        leaf.unlink()
                    elif case == 'permissions':
                        leaf.chmod(0o600)
                    elif case == 'hardlink':
                        agent_kit.os.link(leaf, root / 'external')
                    else:
                        other = root / 'external'
                        other.write_bytes(b'new')
                        other.replace(leaf)
                    raise OSError('later failure')
                with mock.patch.object(agent_kit, '_perform_sync', side_effect=perform):
                    with self.assertRaises((ValueError, OSError)):
                        agent_kit.command_sync(self.sync_args(root))
                if case == 'permissions':
                    self.assertEqual(leaf.stat().st_mode & 0o777, 0o600)
                if case == 'hardlink':
                    self.assertEqual((root / 'external').read_bytes(), b'new')
                if case == 'delete':
                    self.assertFalse(leaf.exists())
                else:
                    self.assertEqual(leaf.read_bytes(), b'new')
                self.assertTrue(list((root / '.agent-managed').glob('.agent-engineering-framework.previous*')))

    def test_matching_unowned_existing_asset_remains_local_on_sync_attempt(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            agent_kit.copy_assets(root, 'generic')
            tree = root / agent_kit.MANAGED_REL
            meta = tree / 'metadata.toml'; values = agent_kit.metadata_inventory(agent_kit.load_toml(meta))
            values.pop('core/delegation.md')
            text = '\n'.join(line for line in meta.read_text().splitlines() if not line.startswith('framework_inventory = '))
            meta.write_text(text + '\nframework_inventory = ' + json.dumps(json.dumps(values)) + '\n')
            leaf = tree / 'core/delegation.md'; leaf.chmod(0o640)
            original = leaf.read_bytes()
            with self.assertRaises(SystemExit): agent_kit.copy_assets(root, 'generic')
            self.assertEqual(leaf.read_bytes(), original)
            self.assertEqual(leaf.stat().st_mode & 0o777, 0o640)
            self.assertNotIn('core/delegation.md', agent_kit.metadata_inventory(agent_kit.load_toml(meta)))

    def test_divergent_written_configuration_is_preserved_with_recovery_snapshot(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / '.agent-framework.toml').write_text(f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
            leaf = root / 'AGENTS.md'; leaf.write_text('before')
            def perform(_args):
                agent_kit.write_bytes_atomic(leaf, b'framework publication')
                leaf.write_text('external editor after publication')
                raise OSError('later failure')
            with mock.patch.object(agent_kit, '_perform_sync', side_effect=perform):
                with self.assertRaisesRegex(ValueError, 'externally modified'):
                    agent_kit.command_sync(self.sync_args(root))
            self.assertEqual(leaf.read_text(), 'external editor after publication')
            self.assertTrue(list((root / '.agent-managed').glob('.agent-engineering-framework.previous*')))

    def test_actual_sync_preserves_unwritten_configuration_editor_update(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            (root / '.agent-framework.toml').write_text(f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
            memory = root / '.ai-memory.toml'; memory.write_text('before editor')
            agent_kit.copy_assets(root, 'generic')
            tree = root / agent_kit.MANAGED_REL; meta = tree / 'metadata.toml'
            meta.write_text(meta.read_text().replace(f'framework_version = "{agent_kit.VERSION}"', 'framework_version = "0.9.0"'))
            replace, publish = agent_kit.os.replace, agent_kit.write_bytes_atomic
            def rotate(source, target):
                if Path(source) == tree: memory.write_text('latest editor bytes')
                return replace(source, target)
            def fail_adapter(path, payload):
                if '.opencode' in path.relative_to(root).parts: raise OSError('adapter failure')
                return publish(path, payload)
            with mock.patch.object(agent_kit.os, 'replace', side_effect=rotate), mock.patch.object(agent_kit, 'write_bytes_atomic', side_effect=fail_adapter):
                with self.assertRaises(OSError): agent_kit.command_sync(self.sync_args(root))
            self.assertEqual(memory.read_text(), 'latest editor bytes')

    def test_rotated_open_handle_edit_retains_latest_backup_on_commit_and_rollback(self):
        for fail_later in (False, True):
            with self.subTest(fail_later=fail_later), tempfile.TemporaryDirectory() as raw:
                root = Path(raw).resolve()
                (root / '.agent-framework.toml').write_text(f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
                agent_kit.copy_assets(root, 'generic')
                tree = root / agent_kit.MANAGED_REL; meta = tree / 'metadata.toml'
                meta.write_text(meta.read_text().replace(f'framework_version = "{agent_kit.VERSION}"', 'framework_version = "0.9.0"'))
                ext = tree / 'local.txt'; ext.write_text('old')
                with ext.open('r+') as handle:
                    replace = agent_kit.os.replace
                    def publish(source, target):
                        result = replace(source, target)
                        if Path(target) == tree and Path(source) != tree:
                            handle.seek(0); handle.write('latest through open handle'); handle.truncate(); handle.flush()
                        return result
                    def perform(_args):
                        agent_kit.copy_assets(root, 'generic')
                        if fail_later: raise OSError('later failure')
                    with mock.patch.object(agent_kit, '_perform_sync', side_effect=perform), mock.patch.object(agent_kit.os, 'replace', side_effect=publish):
                        with self.assertRaises(ValueError): agent_kit.command_sync(self.sync_args(root))
                backup = tree.parent / '.agent-engineering-framework.previous'
                self.assertEqual((backup / 'local.txt').read_text(), 'latest through open handle')

    def test_rollback_uses_first_write_image_for_late_local_harness_leaf(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / '.agent-framework.toml').write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
            leaf = root / '.opencode/agents/late.md'
            def perform(_args):
                leaf.parent.mkdir(parents=True); leaf.write_text('late local content')
                with mock.patch.object(agent_kit, 'harness_templates', return_value={'agents/late.md': 'framework content'}):
                    agent_kit.sync_harness_adapters(root, agent_kit.parse_manifest(root))
                raise OSError('after adapter publication')
            with mock.patch.object(agent_kit, '_perform_sync', side_effect=perform):
                with self.assertRaisesRegex(OSError, 'after adapter publication'):
                    agent_kit.command_sync(self.sync_args(root))
            self.assertEqual(leaf.read_text(), 'late local content')

    def test_actual_sync_rejects_late_matching_extension_without_claiming_it(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            (root / '.agent-framework.toml').write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
            agent_kit.copy_assets(root, 'generic')
            tree = root / agent_kit.MANAGED_REL
            metadata = tree / 'metadata.toml'
            inventory = agent_kit.metadata_inventory(agent_kit.load_toml(metadata))
            relative = 'core/delegation.md'; inventory.pop(relative)
            text = '\n'.join(line for line in metadata.read_text().splitlines() if not line.startswith('framework_inventory = '))
            metadata.write_text(text + '\nframework_inventory = ' + json.dumps(json.dumps(inventory)) + '\n')
            leaf = tree / relative; leaf.unlink()
            incoming = (agent_kit.FRAMEWORK / relative).read_bytes()
            replace, publish = agent_kit.os.replace, agent_kit.write_bytes_atomic
            events = []
            def rotate(source, target):
                if Path(source) == tree and Path(target).name == '.agent-engineering-framework.previous':
                    events.append('late unowned extension'); leaf.write_bytes(incoming)
                return replace(source, target)
            def fail_adapter(path, payload):
                if '.opencode' in path.relative_to(root).parts:
                    events.append('adapter publication failure'); raise OSError('injected adapter failure')
                return publish(path, payload)
            with mock.patch.object(agent_kit.os, 'replace', side_effect=rotate), mock.patch.object(agent_kit, 'write_bytes_atomic', side_effect=fail_adapter):
                with self.assertRaisesRegex(ValueError, 'late unmanaged managed-tree collision'):
                    agent_kit.command_sync(self.sync_args(root))
            self.assertEqual(events, ['late unowned extension'])
            self.assertTrue(leaf.exists(), 'rollback lost a local file despite identical incoming bytes')
            self.assertEqual(leaf.read_bytes(), incoming)
            self.assertNotIn(relative, agent_kit.metadata_inventory(agent_kit.load_toml(metadata)))

    def test_actual_sync_restores_manifest_after_successful_asset_copyback(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            manifest = root / '.agent-framework.toml'
            manifest.write_text(f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n[decision]\nenabled = false\n')
            before = manifest.read_bytes()
            agent_kit.copy_assets(root, 'generic')
            tree = root / agent_kit.MANAGED_REL
            metadata = tree / 'metadata.toml'
            metadata.write_text(metadata.read_text().replace(f'framework_version = "{agent_kit.VERSION}"', 'framework_version = "0.9.0"'))
            before_metadata = metadata.read_bytes()
            previous = tree.parent / '.agent-engineering-framework.previous'
            replace, copytree, publish = agent_kit.os.replace, agent_kit.shutil.copytree, agent_kit.write_bytes_atomic
            events = []
            def observe_manifest(path, payload, **kwargs):
                result = publish(path, payload, **kwargs)
                if path == manifest: events.append('manifest published')
                return result
            def fail_install(source, target):
                if Path(target) == tree and Path(source) != tree:
                    events.append('asset publication failure'); raise OSError('injected asset failure')
                return replace(source, target)
            def observe_copyback(source, target, *args, **kwargs):
                result = copytree(source, target, *args, **kwargs)
                if Path(source) == previous and Path(target) == tree:
                    events.append('asset copyback succeeded')
                return result
            args = self.sync_args(root)
            with mock.patch.object(agent_kit.os, 'replace', side_effect=fail_install), mock.patch.object(agent_kit.shutil, 'copytree', side_effect=observe_copyback), mock.patch.object(agent_kit, 'write_bytes_atomic', side_effect=observe_manifest):
                with self.assertRaises((OSError, ValueError)):
                    agent_kit.command_sync(args)
            self.assertEqual(events, ['manifest published', 'asset publication failure', 'asset copyback succeeded'])
            self.assertEqual(metadata.read_bytes(), before_metadata)
            self.assertEqual(manifest.read_bytes(), before, 'manifest and restored asset generation diverged')

    def test_atomic_publication_preserves_existing_group_readable_mode(self):
        with tempfile.TemporaryDirectory() as raw:
            leaf = Path(raw) / 'adapter.md'
            leaf.write_text('old'); leaf.chmod(0o640)
            agent_kit.write_bytes_atomic(leaf, b'new')
            self.assertEqual(leaf.read_bytes(), b'new')
            self.assertEqual(leaf.stat().st_mode & 0o777, 0o640)

    def test_late_collision_at_newly_managed_path_preserves_local_content(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / '.agent-framework.toml').write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
            agent_kit.copy_assets(root, 'generic')
            tree = root / agent_kit.MANAGED_REL
            metadata = tree / 'metadata.toml'
            inventory = agent_kit.metadata_inventory(agent_kit.load_toml(metadata))
            relative = 'core/delegation.md'
            inventory.pop(relative)
            text = metadata.read_text()
            text = '\n'.join(line for line in text.splitlines() if not line.startswith('framework_inventory = '))
            metadata.write_text(text + '\nframework_inventory = ' + json.dumps(json.dumps(inventory)) + '\n')
            leaf = tree / relative; leaf.unlink()
            replace = agent_kit.os.replace
            injected = []
            def rotate(source, target):
                if Path(source) == tree and Path(target).name == '.agent-engineering-framework.previous':
                    injected.append(True); leaf.write_text('late project extension')
                return replace(source, target)
            def perform(_args):
                with mock.patch.object(agent_kit.os, 'replace', side_effect=rotate):
                    agent_kit.copy_assets(root, 'generic')
            with mock.patch.object(agent_kit, '_perform_sync', side_effect=perform):
                with self.assertRaises((ValueError, SystemExit)):
                    agent_kit.command_sync(self.sync_args(root))
            self.assertEqual(injected, [True])
            self.assertEqual(leaf.read_text(), 'late project extension')
            retained = tree.parent / '.agent-engineering-framework.previous'
            self.assertFalse(retained.exists(), 'verified whole-transaction recovery releases the redundant backup')

    def test_outer_double_fault_never_discards_latest_rotated_extension_backup(self):
        for partial in (False, True):
            with self.subTest(partial=partial), tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                (root / '.agent-framework.toml').write_text(
                    f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
                agent_kit.copy_assets(root, 'generic')
                tree = root / agent_kit.MANAGED_REL
                metadata = tree / 'metadata.toml'
                metadata.write_text(metadata.read_text().replace(f'framework_version = "{agent_kit.VERSION}"', 'framework_version = "0.9.0"'))
                extension = tree / 'local.txt'; extension.write_text('before snapshot')
                replace, copytree = agent_kit.os.replace, agent_kit.shutil.copytree
                faults = []
                def fail_install(source, target):
                    if Path(source) == tree:
                        extension.write_text('latest after snapshot')
                    if Path(target) == tree and Path(source) != tree:
                        faults.append('install'); raise OSError('install failure')
                    return replace(source, target)
                def fail_restore(source, target, *args, **kwargs):
                    if Path(source).name == '.agent-engineering-framework.previous':
                        faults.append('restore')
                        if partial:
                            Path(target).mkdir(parents=True, exist_ok=True)
                            (Path(target) / 'partial.txt').write_text('partial restore')
                        raise OSError('restore failure')
                    return copytree(source, target, *args, **kwargs)
                def perform(_args):
                    agent_kit.copy_assets(root, 'generic')
                with mock.patch.object(agent_kit, '_perform_sync', side_effect=perform), mock.patch.object(agent_kit.os, 'replace', side_effect=fail_install), mock.patch.object(agent_kit.shutil, 'copytree', side_effect=fail_restore):
                    with self.assertRaises((ValueError, OSError)):
                        agent_kit.command_sync(self.sync_args(root))
                self.assertEqual(faults, ['install', 'restore'])
                backup = tree.parent / '.agent-engineering-framework.previous'
                self.assertEqual((backup / 'local.txt').read_text(), 'latest after snapshot')
                with mock.patch.object(agent_kit, '_perform_sync') as run:
                    with self.assertRaises(SystemExit):
                        agent_kit.command_sync(self.sync_args(root))
                    run.assert_not_called()

    def test_partial_leaf_write_failure_keeps_previous_installation_usable(self):
        for writer in ('adapter', 'command'):
            with self.subTest(writer=writer), tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                (root / '.agent-framework.toml').write_text(
                    f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
                leaf = root / ('.opencode/agents/existing.md' if writer == 'adapter' else '.opencode/commands/continue.md')
                leaf.parent.mkdir(parents=True); leaf.write_text('previous usable bytes')
                record = root / agent_kit.HARNESS_RECORD
                record.parent.mkdir(parents=True)
                record.write_text(json.dumps({leaf.relative_to(root).as_posix(): hashlib.sha256(leaf.read_bytes()).hexdigest()}))
                original_bytes, original_text = Path.write_bytes, Path.write_text
                original_fdopen = agent_kit.os.fdopen
                def broken_bytes(path, payload):
                    original_bytes(path, payload[:3]); raise OSError('partial leaf failure')
                def broken_text(path, payload, *args, **kwargs):
                    if path == leaf:
                        original_text(path, payload[:3]); raise OSError('partial leaf failure')
                    return original_text(path, payload, *args, **kwargs)
                @contextlib.contextmanager
                def broken_fdopen(fd, mode):
                    with original_fdopen(fd, mode) as stream:
                        class PartialWriter:
                            def write(self, payload):
                                stream.write(payload[:3]); raise OSError('partial leaf failure')
                        yield PartialWriter()
                def perform(_args):
                    data = agent_kit.parse_manifest(root)
                    with mock.patch.object(Path, 'write_bytes', broken_bytes), mock.patch.object(Path, 'write_text', broken_text), mock.patch.object(agent_kit.os, 'fdopen', broken_fdopen):
                        if writer == 'adapter':
                            with mock.patch.object(agent_kit, 'harness_templates', return_value={'agents/existing.md': 'updated'}):
                                agent_kit.sync_harness_adapters(root, data)
                        else:
                            agent_kit.sync_opencode_commands(root, data, backup=True)
                with mock.patch.object(agent_kit, '_perform_sync', side_effect=perform):
                    with self.assertRaisesRegex(OSError, 'partial leaf failure'):
                        agent_kit.command_sync(self.sync_args(root))
                self.assertEqual(leaf.read_text(), 'previous usable bytes')
                self.assertFalse(list((root / '.agent-managed').glob('.agent-engineering-framework.previous*')))

    def test_extensions_changed_immediately_before_rotation_survive_sync_and_rollback(self):
        for fail_later in (False, True):
            with self.subTest(fail_later=fail_later), tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                (root / '.agent-framework.toml').write_text(
                    f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
                agent_kit.copy_assets(root, 'generic')
                tree = root / agent_kit.MANAGED_REL
                meta = tree / 'metadata.toml'
                meta.write_text(meta.read_text().replace(f'framework_version = "{agent_kit.VERSION}"', 'framework_version = "0.9.0"'))
                ext = tree / 'project/local.txt'; ext.parent.mkdir(); ext.write_text('old')
                deleted = ext.with_name('deleted.txt'); deleted.write_text('old')
                created = ext.with_name('created.txt')
                replace = agent_kit.os.replace
                rotations = []
                def rotate(source, target):
                    if Path(source) == tree and Path(target) == tree.parent / '.agent-engineering-framework.previous':
                        rotations.append(True)
                        ext.write_text('latest before rotation'); deleted.unlink(); created.write_text('created before rotation')
                    return replace(source, target)
                def perform(_args):
                    with mock.patch.object(agent_kit.os, 'replace', side_effect=rotate):
                        agent_kit.copy_assets(root, 'generic')
                    if fail_later:
                        raise OSError('later sync failure')
                with mock.patch.object(agent_kit, '_perform_sync', side_effect=perform):
                    if fail_later:
                        with self.assertRaisesRegex(OSError, 'later sync failure'):
                            agent_kit.command_sync(self.sync_args(root))
                    else:
                        agent_kit.command_sync(self.sync_args(root))
                self.assertEqual(rotations, [True])
                self.assertEqual(ext.read_text(), 'latest before rotation')
                self.assertEqual(created.read_text(), 'created before rotation')
                self.assertFalse(deleted.exists())

    def test_owned_leaf_changed_externally_retains_current_bytes_and_recovery_snapshot(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / '.agent-framework.toml').write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
            leaf = root / '.opencode/agents/owned.md'
            leaf.parent.mkdir(parents=True)
            leaf.write_text('original')
            def perform(_args):
                agent_kit.journal_sync_write(root, leaf, b'framework update')
                leaf.write_bytes(b'framework update')
                leaf.write_text('concurrent editor update')
                raise OSError('late failure')
            with mock.patch.object(agent_kit, '_perform_sync', side_effect=perform):
                with self.assertRaisesRegex(ValueError, 'externally modified'):
                    agent_kit.command_sync(self.sync_args(root))
            self.assertEqual(leaf.read_text(), 'concurrent editor update')
            backups = list((root / '.agent-managed').glob('.agent-engineering-framework.previous*'))
            self.assertEqual(len(backups), 1)
            self.assertEqual((backups[0] / '.opencode/agents/owned.md').read_text(), 'original')
            self.assertTrue((backups[0] / '.sync-write-intents.json').is_file())

    def test_leaf_write_failure_before_ledger_publication_restores_new_and_updated_paths(self):
        for writer in ('adapter', 'command'):
            with self.subTest(writer=writer), tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                (root / '.agent-framework.toml').write_text(
                    f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
                old = root / ('.opencode/agents/existing.md' if writer == 'adapter' else '.opencode/commands/continue.md')
                new = root / ('.opencode/agents/new.md' if writer == 'adapter' else '.opencode/commands/status.md')
                old.parent.mkdir(parents=True)
                old.write_text('old owned bytes')
                record = root / agent_kit.HARNESS_RECORD
                record.parent.mkdir(parents=True, exist_ok=True)
                record.write_text(json.dumps({old.relative_to(root).as_posix(): hashlib.sha256(old.read_bytes()).hexdigest()}))
                before_record = record.read_bytes()
                original_write = agent_kit.write_bytes_atomic
                def fail_publication(path, *args, **kwargs):
                    if path == record:
                        raise OSError('ledger publication failure')
                    return original_write(path, *args, **kwargs)
                def perform(_args):
                    data = agent_kit.parse_manifest(root)
                    with mock.patch.object(agent_kit, 'write_bytes_atomic', fail_publication):
                        if writer == 'adapter':
                            with mock.patch.object(agent_kit, 'harness_templates', return_value={'agents/existing.md': 'updated', 'agents/new.md': 'new'}):
                                agent_kit.sync_harness_adapters(root, data)
                        else:
                            agent_kit.sync_opencode_commands(root, data, backup=True)
                with mock.patch.object(agent_kit, '_perform_sync', side_effect=perform):
                    with self.assertRaisesRegex(OSError, 'ledger publication failure'):
                        agent_kit.command_sync(self.sync_args(root))
                self.assertEqual(old.read_text(), 'old owned bytes')
                self.assertFalse(new.exists())
                self.assertEqual(record.read_bytes(), before_record)
                self.assertFalse(list((root / '.agent-managed').glob('.agent-engineering-framework.previous*')))

    def test_failed_sync_preserves_ledger_owned_disabled_harness(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / '.agent-framework.toml').write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
            disabled = root / '.codex/agents/retained.toml'
            disabled.parent.mkdir(parents=True)
            disabled.write_text('disabled harness adapter')
            record = root / agent_kit.HARNESS_RECORD
            record.parent.mkdir(parents=True)
            record.write_text(json.dumps({disabled.relative_to(root).as_posix(): hashlib.sha256(disabled.read_bytes()).hexdigest()}))
            with mock.patch.object(agent_kit, '_perform_sync', side_effect=OSError('late failure')):
                with self.assertRaisesRegex(OSError, 'late failure'):
                    agent_kit.command_sync(self.sync_args(root))
            self.assertEqual(disabled.read_text(), 'disabled harness adapter')

    def test_managed_tree_rollback_preserves_concurrent_extension_changes(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / '.agent-framework.toml').write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
            agent_kit.copy_assets(root, 'generic')
            tree = root / agent_kit.MANAGED_REL
            metadata = tree / 'metadata.toml'
            metadata.write_text(metadata.read_text().replace(f'framework_version = "{agent_kit.VERSION}"', 'framework_version = "1.9.0"'))
            owned = tree / 'core/delegation.md'
            owned.write_text('old framework bytes')
            extension = tree / 'project/local.txt'
            extension.parent.mkdir()
            extension.write_text('before')
            deleted = extension.with_name('deleted.txt'); deleted.write_text('before delete')
            created = extension.with_name('created.txt')
            def perform(_args):
                agent_kit.copy_assets(root, 'generic')
                extension.write_text('concurrent update')
                deleted.unlink()
                created.write_text('concurrent create')
                raise OSError('after rotation')
            with mock.patch.object(agent_kit, '_perform_sync', side_effect=perform):
                with self.assertRaisesRegex(OSError, 'after rotation'):
                    agent_kit.command_sync(self.sync_args(root))
            self.assertEqual(owned.read_text(), 'old framework bytes')
            self.assertEqual(extension.read_text(), 'concurrent update')
            self.assertEqual(created.read_text(), 'concurrent create')
            self.assertFalse(deleted.exists())

    @staticmethod
    def sync_args(root):
        return argparse.Namespace(root=str(root), update_manifest=False, replace_managed=False,
                                  refresh_models=False, discover_models=False, orchestrator_model=None,
                                  reuse_model_lock=False, memory_workspace=None, memory_project=None)

    def test_interrupted_transaction_blocks_next_sync_without_discarding_snapshot(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / '.agent-framework.toml').write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
            partial = root / 'partial-installation.txt'
            partial.write_text('before')
            code = '''
import argparse, importlib.machinery, os, pathlib, sys
from unittest.mock import patch
module = importlib.machinery.SourceFileLoader('interrupted_agent_kit', sys.argv[1]).load_module()
root = pathlib.Path(sys.argv[2])
def interrupt(_args):
    (root / 'partial-installation.txt').write_text('partial')
    os._exit(87)
args = argparse.Namespace(root=str(root), update_manifest=False, replace_managed=False,
    refresh_models=False, discover_models=False, orchestrator_model=None,
    reuse_model_lock=False, memory_workspace=None, memory_project=None)
with patch.object(module, '_perform_sync', side_effect=interrupt):
    module.command_sync(args)
'''
            result = subprocess.run([sys.executable, '-c', code, str(ROOT / 'bin/agent-kit'), str(root)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 87, result.stderr)
            snapshots = list((root / '.agent-managed').glob('.aef-transaction-*'))
            self.assertEqual(len(snapshots), 1)
            with mock.patch.object(agent_kit, '_perform_sync') as run:
                error = io.StringIO()
                with contextlib.redirect_stderr(error), self.assertRaises(SystemExit):
                    agent_kit.command_sync(self.sync_args(root))
                self.assertIn('INTERRUPTED_SYNC', error.getvalue())
            run.assert_not_called()
            self.assertTrue(snapshots[0].is_dir())
            self.assertEqual(partial.read_text(), 'partial')

    def test_rollback_preserves_extensions_created_updated_and_deleted_after_snapshot(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / '.agent-framework.toml').write_text(
                f'profile = "generic"\nharnesses = ["opencode"]\nframework_version = "{agent_kit.MAJOR}"\n')
            extension = root / '.opencode/plugins/local.js'
            extension.parent.mkdir(parents=True)
            extension.write_text('before')
            deleted = extension.with_name('deleted.js')
            deleted.write_text('user deletes this')
            created = extension.with_name('new.js')
            def fail(_args):
                extension.write_text('latest editor bytes')
                created.write_text('new local extension')
                deleted.unlink()
                raise OSError('late failure')
            with mock.patch.object(agent_kit, '_perform_sync', side_effect=fail):
                with self.assertRaisesRegex(OSError, 'late failure'):
                    agent_kit.command_sync(self.sync_args(root))
            self.assertEqual(extension.read_text(), 'latest editor bytes')
            self.assertEqual(created.read_text(), 'new local extension')
            self.assertFalse(deleted.exists())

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
            def ownership(paths):
                return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
            record.write_text(json.dumps(ownership([command, adapter])))
            before_record = record.read_bytes()

            def late_failure(_args):
                for path, contents in [(command, b"changed command\n"), (adapter, b"changed adapter\n"),
                                       (managed, b"changed managed\n"), (invented, b"created by failed sync\n")]:
                    agent_kit.journal_sync_write(root, path, contents)
                agent_kit.write_bytes_atomic(manifest, b"changed manifest\n")
                agent_kit.write_bytes_atomic(agents, b"changed agents\n")
                agent_kit.write_bytes_atomic(memory, b"changed memory\n")
                agent_kit.write_bytes_atomic(record, b'{"changed": true}\n')
                agent_kit.write_bytes_atomic(catalog, b'{"changed": "catalog"}\n')
                agent_kit.write_bytes_atomic(command, b"changed command\n")
                agent_kit.write_bytes_atomic(adapter, b"changed adapter\n")
                agent_kit.write_bytes_atomic(managed, b"changed managed\n")
                agent_kit.write_bytes_atomic(invented, b"created by failed sync\n")
                agent_kit.write_bytes_atomic(record, json.dumps(ownership([command, adapter, invented])).encode())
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
            self.assertEqual(before_record, record.read_bytes())
            self.assertEqual('{"before": "catalog"}\n', catalog.read_text(encoding="utf-8"))
            self.assertEqual("before command\n", command.read_text(encoding="utf-8"))
            self.assertEqual("before adapter\n", adapter.read_text(encoding="utf-8"))
            self.assertEqual("before managed\n", managed.read_text(encoding="utf-8"))
            self.assertFalse(invented.exists())

if __name__ == "__main__":
    unittest.main()
