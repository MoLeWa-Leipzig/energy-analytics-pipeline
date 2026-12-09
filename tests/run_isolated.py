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

"""Run unittest in a temporary source copy where tests create invented inputs."""

import sys

from support import labels
from support.isolation import isolated_checkout, run_python


def main() -> int:
    """Forward optional unittest arguments and retain its nonzero failure status."""
    arguments = sys.argv[1:] or ['discover', '-s', 'tests', '-b', '-v']
    with isolated_checkout(include_tests=True) as checkout:
        result = run_python(
            checkout,
            ['-m', 'unittest', *arguments],
            cwd=checkout,
            timeout=180,
            output_language=labels.LANGUAGE,
        )
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)
        return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
