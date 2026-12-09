# Copyright 2026 Universität Leipzig
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Imports, entry points and file writes in temporary source copies."""

import json
import unittest
from unittest.mock import patch

from support.isolation import REPOSITORY_ROOT, isolated_checkout, run_python, tree_snapshot


class SetupIsolationTests(unittest.TestCase):
    def test_all_modules_import_without_data_config_or_side_effects(self) -> None:
        with isolated_checkout() as checkout:
            before = tree_snapshot(checkout.parent)
            names = []
            for path in sorted((REPOSITORY_ROOT / 'src').rglob('*.py')):
                parts = list(path.relative_to(REPOSITORY_ROOT).with_suffix('').parts)
                if parts[-1] == '__init__':
                    parts.pop()
                names.append('.'.join(parts))
            script = """
import importlib
import json
import sys
from pathlib import Path

external_operations = []

def guard(event, args):
    if event in ('socket.connect', 'socket.bind', 'subprocess.Popen', 'os.system'):
        external_operations.append(event)
        raise RuntimeError('External operation during import: ' + event)

sys.addaudithook(guard)
names = json.loads(sys.argv[1])
for name in names:
    module = importlib.import_module(name)
    assert Path(module.__file__).resolve().is_relative_to(Path(sys.argv[2]))
assert not external_operations, external_operations
print(json.dumps(names))
"""
            result = run_python(checkout, ['-c', script, json.dumps(names), str(checkout)], cwd=checkout.parent)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(json.loads(result.stdout), names)
            self.assertEqual(tree_snapshot(checkout.parent), before, 'Import changed the disposable filesystem')

    def test_subprocess_environment_removes_inherited_plant_configuration(self) -> None:
        with isolated_checkout() as checkout:
            self.assertFalse((checkout / 'data').exists())
            self.assertEqual(list(checkout.rglob('*.env')), [])
            inherited = {
                'SOLAR_PLANT_IDS': 'private',
                'SOLAR_PLANT_PV1_SOURCE_NAME': 'private',
                'PIPELINE_LOG_LEVEL': 'DEBUG',
                'PIPELINE_OUTPUT_LANGUAGE': 'english',
                'PYTHONHOME': '/missing-python-home',
                'PYTHONPATH': '/private-project-path',
                'PYTHONOPTIMIZE': '1',
            }
            with patch.dict('os.environ', inherited):
                script = """
import os
import sys
from src.silver_transformations.solar_plants.plant_config import get_plant_configs

assert not any(k.startswith('SOLAR_PLANT_') for k in os.environ)
assert 'PIPELINE_LOG_LEVEL' not in os.environ
assert 'PIPELINE_OUTPUT_LANGUAGE' not in os.environ
assert not sys.flags.optimize
try:
    get_plant_configs()
except ValueError as error:
    assert 'SOLAR_PLANT_IDS' in str(error)
else:
    raise AssertionError('Unexpected plant configuration in isolated process')
"""
                result = run_python(
                    checkout,
                    ['-c', script],
                    cwd=checkout.parent,
                )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
