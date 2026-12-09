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

"""Shared console setup and display paths for pipeline logs."""

import logging
import os
from pathlib import Path
from typing import Optional, Union

from src.project_paths import PROJECT_ROOT

CONSOLE_FORMAT = '%(levelname)-7s [%(name)s] %(message)s'


def configure_console_logging(level: Optional[str] = None) -> None:
    """Configure named application logs once, unless the caller already handles them.

    Explicit ``level`` takes precedence over ``PIPELINE_LOG_LEVEL`` (default INFO).
    Existing handlers on ``energy_pipeline`` or its propagation path remain caller-owned.
    Configuration is explicit: importing this module never installs a handler.
    """
    logger = logging.getLogger('energy_pipeline')
    if logger.hasHandlers():
        return

    selected_level = level if level is not None else os.environ.get('PIPELINE_LOG_LEVEL', 'INFO')
    logger.setLevel(selected_level.upper())
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(CONSOLE_FORMAT))
    logger.addHandler(handler)
    logger.propagate = False


def display_log_path(path: Union[str, Path]) -> str:
    """Show a project-relative path, or only the name for an external location."""
    path = Path(path)
    try:
        return path.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return path.name
