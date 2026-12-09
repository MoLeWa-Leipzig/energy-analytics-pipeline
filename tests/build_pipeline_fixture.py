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

"""Create a separate copy of the pipeline with invented inputs for an example run."""

import argparse
import shutil
import sys
from pathlib import Path

# Direct script execution otherwise exposes tests/ rather than the project package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from support.example_fixtures import EXAMPLE_SOLAR_ENV, write_bronze_example  # noqa: E402
from support.isolation import isolated_checkout  # noqa: E402
from support.pipeline_fixtures import launch_module  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        'destination',
        nargs='?',
        type=Path,
        default=Path('data_example_new'),
        help='New directory (default: %(default)s); existing paths are refused',
    )
    parser.add_argument(
        '--bundled', type=Path, help='Copy the raw inputs, calendar and plant config from this example folder'
    )
    parser.add_argument('--run', action='store_true', help='Also build Silver and Gold tables in the new directory')
    args = parser.parse_args()
    if args.destination.exists() or args.destination.is_symlink():
        parser.error('Destination already exists; choose a new directory')
    destination = args.destination.resolve()
    bundled = args.bundled.resolve() if args.bundled is not None else None
    if bundled is not None:
        if bundled in destination.parents:
            parser.error('Choose a destination outside the bundled example folder')
        if not (
            (bundled / 'bronze').is_dir()
            and (bundled / 'lookup').is_dir()
            and (bundled / 'plant_config.env.example').is_file()
        ):
            parser.error('The bundled folder must contain bronze/, lookup/, and plant_config.env.example')

    with isolated_checkout() as checkout:
        shutil.copytree(checkout, destination)
    if bundled is None:
        write_bronze_example(destination)
        plant_settings = EXAMPLE_SOLAR_ENV
    else:
        for folder in ('bronze', 'lookup'):
            shutil.copytree(bundled / folder, destination / 'data' / folder)
        shutil.copyfile(
            bundled / 'plant_config.env.example',
            destination / 'src/silver_transformations/solar_plants/plant_config.env',
        )
        plant_settings = {}

    print('Created synthetic checkout in the requested destination.')
    if args.run:
        for module in ('src.silver_transformations.main', 'src.gold_transformations.main'):
            result = launch_module(
                destination, module, destination, plant_settings=plant_settings, output_language='english'
            )
            if result.returncode:
                sys.stderr.write(result.stdout + result.stderr)
                raise SystemExit(result.returncode)
        print('Open data/gold/base_tables/gold_consumption_daily.csv inside that destination.')
        return
    if bundled is None:
        print('Set SOLAR_PLANT_* from tests/support/example_fixtures.py:EXAMPLE_SOLAR_ENV before launching Silver.')


if __name__ == '__main__':
    main()
