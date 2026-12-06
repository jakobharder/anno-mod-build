"""Group selection, packaging policy, native discovery and failure propagation."""
from contextlib import chdir
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_action


class BuildActionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='annomod action ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.enterContext(chdir(self.root))
        self.normal = str(self.root / 'normal/modinfo.json')
        self.shared = str(self.root / 'shared/modinfo.json')
        self.env = {'ANNOMOD_ACTION_REF': 'v3.0.1',
                    'ANNOMOD_MODS': 'mods/**/modinfo.json', 'RUNNER_TEMP': str(self.root),
                    'GITHUB_PATH': str(self.root / 'path'), 'GITHUB_OUTPUT': str(self.root / 'outputs')}
        self.matches = {'mods/**/modinfo.json': [self.normal], 'shared/**/modinfo.json': [self.shared]}
        self.discovery_code = self.build_code = self.check_code = 0
        self.install = self.enterContext(patch('build_action.fetch.install', return_value={'version': '3.0.0-alpha.2'}))
        self.run = self.enterContext(patch('build_action.subprocess.run', side_effect=self.fake_run))
        self.log = self.enterContext(patch('build_action.print'))

    def fake_run(self, command, **kwargs):
        if '--list-inputs' in command:
            return Mock(returncode=self.discovery_code,
                        stdout=json.dumps(self.matches.get(command[-1], [])), stderr='Discovery error')
        if command[1] == 'check':
            return Mock(returncode=self.check_code)
        return Mock(returncode=self.build_code)

    def builds(self):
        return [call.args[0] for call in self.run.call_args_list
                if call.args[0][1] == 'build' and '--list-inputs' not in call.args[0]]

    def checks(self):
        return [call.args[0] for call in self.run.call_args_list if call.args[0][1] == 'check']

    def test_release_tag_defaults_and_native_literal_glob_discovery(self):
        self.assertEqual(build_action.run_build(self.env), 0)
        directory = self.root / 'annomod-tools/v3.2.2'
        self.install.assert_called_once_with('v3.2.2', directory)
        self.assertEqual(self.run.call_args_list[0].args[0][1:],
                         ['build', '--allow-empty', '--list-inputs', '--', 'mods/**/modinfo.json'])
        self.assertEqual(self.builds()[0][1:], ['build', '--output', 'out', '--', self.normal])
        self.assertEqual(Path(self.builds()[0][0]).name, 'annomod.exe' if sys.platform == 'win32' else 'annomod')
        self.assertEqual((self.root / 'path').read_text(), str(directory) + '\n')
        self.assertIn('version=3.0.0-alpha.2\n', (self.root / 'outputs').read_text())

    def test_both_groups_use_fixed_templates_and_same_output(self):
        self.env.update(ANNOMOD_SHARED='shared/**/modinfo.json', ANNOMOD_PACKAGE='true', ANNOMOD_OUTPUT='release output')
        self.assertEqual(build_action.run_build(self.env), 0)
        self.assertEqual([command[1:] for command in self.builds()], [
            ['build', '--output', 'release output', '--package', '{name}-{version}.zip', '--', self.normal],
            ['build', '--output', 'release output', '--package', '{id}.zip', '--', self.shared]])
        self.assertEqual([command[1:] for command in self.checks()], [['check', '--', 'release output']])
        self.assertEqual(self.run.call_args.args[0], self.checks()[0])

    def test_check_runs_without_packaging_and_propagates_failure(self):
        self.check_code = 2
        self.assertEqual(build_action.run_build(self.env), 2)
        self.assertEqual([command[1:] for command in self.checks()], [['check', '--', 'out']])
        self.log.assert_any_call('::endgroup::', flush=True)

    def test_false_never_packages_either_group(self):
        self.env.update(ANNOMOD_SHARED='shared/**/modinfo.json', ANNOMOD_PACKAGE='false')
        build_action.run_build(self.env)
        self.assertEqual(len(self.builds()), 2)
        self.assertTrue(all('--package' not in command for command in self.builds()))

    def test_shared_only(self):
        self.env.pop('ANNOMOD_MODS')
        self.env.update(ANNOMOD_SHARED='shared/**/modinfo.json', ANNOMOD_PACKAGE='true')
        self.assertEqual(build_action.run_build(self.env), 0)
        self.assertEqual(self.builds()[0][-4:], ['--package', '{id}.zip', '--', self.shared])

    def test_nested_mods_are_not_selected_as_separate_packages(self):
        child = str(Path(self.normal).parent / 'child/modinfo.json')
        grandchild = str(Path(child).parent / 'grandchild/modinfo.json')
        sibling = str(self.root / 'sibling/modinfo.json')
        self.matches['mods/**/modinfo.json'] = [child, self.normal, grandchild, sibling]
        self.assertEqual(build_action.run_build(self.env), 0)
        self.assertEqual(self.builds()[0][-3:], ['--', self.normal, sibling])

    def test_jsonc_nested_mods_are_not_selected_as_separate_packages(self):
        child = str(Path(self.normal).parent / 'child/modinfo.jsonc')
        self.matches['mods/**/modinfo.json'] = [self.normal, child]
        self.assertEqual(build_action.run_build(self.env), 0)
        self.assertEqual(self.builds()[0][-2:], ['--', self.normal])

    def test_empty_groups_skip_without_building(self):
        self.env['ANNOMOD_SHARED'] = 'shared/**/modinfo.json'
        self.matches = {}
        self.assertEqual(build_action.run_build(self.env), 0)
        self.assertEqual(len(self.run.call_args_list), 2)
        self.assertEqual(self.builds(), [])

    def test_one_empty_group_does_not_skip_the_other(self):
        self.env['ANNOMOD_SHARED'] = 'shared/**/modinfo.json'
        self.matches.pop('mods/**/modinfo.json')
        self.assertEqual(build_action.run_build(self.env), 0)
        self.assertEqual(len(self.builds()), 1)
        self.assertEqual(self.builds()[0][-1], self.shared)

    def test_overlap_rejected_before_any_build(self):
        self.env['ANNOMOD_SHARED'] = 'shared/**/modinfo.json'
        self.matches['shared/**/modinfo.json'] = [self.normal]
        with self.assertRaisesRegex(ValueError, 'both normal and shared'):
            build_action.run_build(self.env)
        self.assertEqual(self.builds(), [])

    def test_same_directory_json_and_jsonc_count_as_overlap(self):
        self.env['ANNOMOD_SHARED'] = 'shared/**/modinfo.json'
        self.matches['shared/**/modinfo.json'] = [str(Path(self.normal).with_suffix('.jsonc'))]
        with self.assertRaisesRegex(ValueError, 'both normal and shared'):
            build_action.run_build(self.env)
        self.assertEqual(self.builds(), [])

    def test_invalid_boolean_or_old_filename_template_fails_before_install(self):
        for value in ('yes', '1', '{name}-{version}.zip'):
            with self.subTest(value=value):
                self.env['ANNOMOD_PACKAGE'] = value
                with self.assertRaisesRegex(ValueError, 'true or false'):
                    build_action.run_build(self.env)
        self.install.assert_not_called()
        self.run.assert_not_called()

    def test_action_refs_do_not_control_the_tools_version(self):
        for ref in ('v1', 'v1.0.0', 'a' * 40, 'main', ''):
            with self.subTest(ref=ref):
                self.env['ANNOMOD_ACTION_REF'] = ref
                self.assertEqual(build_action.run_build(self.env), 0)
                self.assertEqual(self.install.call_args.args[0], 'v3.2.2')

    def test_version_override_when_pinned_to_commit(self):
        self.env.update(ANNOMOD_ACTION_REF='a' * 40, ANNOMOD_VERSION='v3.0.0-alpha.2')
        build_action.run_build(self.env)
        self.assertEqual(self.install.call_args.args[0], 'v3.0.0-alpha.2')

    def test_invalid_explicit_version_does_not_install(self):
        self.env['ANNOMOD_VERSION'] = '../../invalid'
        with self.assertRaisesRegex(ValueError, 'exact release tag'):
            build_action.run_build(self.env)
        self.install.assert_not_called()

    def test_unset_inputs_use_conventional_folders_when_either_exists(self):
        self.env.update(ANNOMOD_MODS=' ', ANNOMOD_SHARED='', ANNOMOD_PACKAGE='true')
        self.matches['**/modinfo.json'] = ['sub/component/modinfo.json']
        for folders in (('mods',), ('shared',), ('mods', 'shared')):
            with self.subTest(folders=folders):
                for folder in folders:
                    (self.root / folder).mkdir()
                self.matches['mods/**/modinfo.json'] = [self.normal] if 'mods' in folders else []
                self.matches['shared/**/modinfo.json'] = [self.shared] if 'shared' in folders else []
                self.run.reset_mock()
                self.assertEqual(build_action.run_build(self.env), 0)
                expected = []
                if 'mods' in folders:
                    expected.append(['build', '--output', 'out', '--package', '{name}-{version}.zip', '--', self.normal])
                if 'shared' in folders:
                    expected.append(['build', '--output', 'out', '--package', '{id}.zip', '--', self.shared])
                self.assertEqual([command[1:] for command in self.builds()], expected)
                self.assertFalse(any(call.args[0][-1] == '**/modinfo.json' for call in self.run.call_args_list))
                for folder in folders:
                    (self.root / folder).rmdir()

    def test_unset_inputs_without_conventional_folders_discover_normal_mods_anywhere(self):
        self.env.pop('ANNOMOD_MODS')
        self.env['ANNOMOD_PACKAGE'] = 'true'
        self.matches['**/modinfo.json'] = [self.normal]
        self.assertEqual(build_action.run_build(self.env), 0)
        self.assertEqual(self.run.call_args_list[0].args[0][-1], '**/modinfo.json')
        self.assertEqual(self.builds()[0][1:],
                         ['build', '--output', 'out', '--package', '{name}-{version}.zip', '--', self.normal])

    def test_empty_conventional_folders_do_not_fall_back_to_other_mods(self):
        self.env.pop('ANNOMOD_MODS')
        (self.root / 'mods').mkdir()
        self.matches = {'**/modinfo.json': [self.normal]}
        self.assertEqual(build_action.run_build(self.env), 0)
        self.assertEqual(self.builds(), [])
        self.assertEqual(self.checks(), [])

    def test_explicit_input_does_not_discover_other_groups(self):
        (self.root / 'shared').mkdir()
        self.matches['**/modinfo.json'] = [self.shared]
        self.assertEqual(build_action.run_build(self.env), 0)
        self.assertEqual(len(self.builds()), 1)
        self.assertEqual(self.builds()[0][-1], self.normal)
        self.assertEqual(len([call for call in self.run.call_args_list if '--list-inputs' in call.args[0]]), 1)

    def test_inputs_cannot_become_shell_commands_or_flags(self):
        self.env['ANNOMOD_MODS'] = '--force; $(touch bad)'
        build_action.run_build(self.env)
        self.assertEqual(self.run.call_args.args[0][-2:], ['--', '--force; $(touch bad)'])
        self.assertNotIn('shell', self.run.call_args.kwargs)

    def test_build_failure_stops_before_shared_build(self):
        self.env['ANNOMOD_SHARED'] = 'shared/**/modinfo.json'
        self.build_code = 1
        self.assertEqual(build_action.run_build(self.env), 1)
        self.assertEqual(len(self.builds()), 1)
        self.assertEqual(self.checks(), [])
        self.log.assert_any_call('::endgroup::', flush=True)

    def test_discovery_failure_does_not_start_a_build(self):
        self.discovery_code = 1
        self.assertEqual(build_action.run_build(self.env), 1)
        self.assertEqual(self.builds(), [])

    def test_install_failure_does_not_start_build(self):
        self.install.side_effect = ValueError('Checksum mismatch')
        with self.assertRaisesRegex(ValueError, 'Checksum mismatch'):
            build_action.run_build(self.env)
        self.run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
