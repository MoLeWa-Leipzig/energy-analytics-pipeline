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

"""Create temporary source copies that tests populate with invented, non-sensitive inputs."""

import hashlib
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Optional

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
# A small example calendar for tests that read a holiday lookup.
HOLIDAY_CSV = 'holidays\n01/01/2025\n12/25/2025\n'


def write_holiday_lookup(lookup_root: Path) -> Path:
    """Write the example holiday calendar as a CSV."""
    lookup_root.mkdir(parents=True, exist_ok=True)
    path = lookup_root / 'calendar_german_holidays.csv'
    path.write_text(HOLIDAY_CSV, encoding='utf-8')
    return path


def tree_snapshot(root: Path) -> dict[str, str]:
    """Record directories and file contents, detecting creation/deletion as well as edits."""
    return {
        path.relative_to(root).as_posix(): (
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else '<directory>'
        )
        for path in sorted(root.rglob('*'))
    }


def isolated_environment(checkout: Path) -> dict[str, str]:
    """Remove inherited plant, language, logging and Python settings for tests."""
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(('SOLAR_PLANT_', 'PYTHON'))
        and key not in {'PIPELINE_LOG_LEVEL', 'PIPELINE_OUTPUT_LANGUAGE'}
    }
    environment['PYTHONPATH'] = str(checkout)
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    environment['PYTHONHASHSEED'] = '0'
    return environment


@contextmanager
def isolated_checkout(include_tests: bool = False) -> Iterator[Path]:
    """Copy Python files into a temporary directory for tests to populate with example inputs."""
    with TemporaryDirectory(prefix='energy-pipeline-regression-') as temporary:
        checkout = (Path(temporary) / 'checkout').resolve()
        folders = ('src', 'tests') if include_tests else ('src',)
        for folder in folders:
            for source in sorted((REPOSITORY_ROOT / folder).rglob('*.py')):
                if source.is_symlink():
                    raise ValueError('Source-copy inputs must not be symbolic links.')
                target = checkout / source.relative_to(REPOSITORY_ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
        yield checkout


def run_python(
    checkout: Path,
    arguments: list[str],
    cwd: Path,
    *,
    timeout: int = 60,
    output_language: Optional[str] = None,
) -> subprocess.CompletedProcess:
    """Run the current interpreter with isolated imports and a bounded execution time."""
    environment = isolated_environment(checkout)
    if output_language is not None:
        environment['PIPELINE_OUTPUT_LANGUAGE'] = output_language
    return subprocess.run(
        [sys.executable, '-B', *arguments],
        cwd=cwd,
        env=environment,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
