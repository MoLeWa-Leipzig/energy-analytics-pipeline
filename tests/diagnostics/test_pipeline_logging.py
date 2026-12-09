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

"""Console diagnostics, verbosity and caller-owned logging."""

import unittest
from subprocess import CompletedProcess

from support.isolation import isolated_checkout, run_python, tree_snapshot


class PipelineLoggingTests(unittest.TestCase):
    def _run_setup_script(self, script: str) -> CompletedProcess:
        """Exercise real logging in a fresh interpreter and check source isolation."""
        with isolated_checkout() as checkout:
            before = tree_snapshot(checkout.parent)
            result = run_python(checkout, ['-c', script], checkout.parent)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(tree_snapshot(checkout.parent), before)
            return result

    def test_repeated_setup_and_later_root_handler_do_not_duplicate_records(self) -> None:
        result = self._run_setup_script("""
import logging
from io import StringIO
from src.pipeline_logging import configure_console_logging

configure_console_logging()
configure_console_logging()
caller_output = StringIO()
logging.getLogger().addHandler(logging.StreamHandler(caller_output))
logging.getLogger('energy_pipeline.devices.fill').info('One visible record')
assert caller_output.getvalue() == '', 'Application record leaked into a second root handler'
""")
        self.assertEqual(result.stdout, '')
        self.assertEqual(result.stderr, 'INFO    [energy_pipeline.devices.fill] One visible record\n')


if __name__ == '__main__':
    unittest.main()
