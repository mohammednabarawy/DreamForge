import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize('module', ['dreamforge_cli_direct', 'dreamforge_mcp_server'])
def test_standalone_entrypoint_loads_external_models_config(tmp_path, module):
    data = tmp_path / 'data'
    models = tmp_path / 'external-models'
    models.mkdir()
    runtime = data / 'dreamforge'
    runtime.mkdir(parents=True)
    (runtime / 'runtime.json').write_text(json.dumps({
        'data_root': str(data),
        'models_root': str(models),
        'models_source': 'external',
    }))
    env = dict(os.environ, DREAMFORGE_DATA_ROOT=str(data))
    env.pop('DREAMFORGE_MODELS_ROOT', None)
    env.pop('DREAMFORGE_SKIP_RUNTIME_PATHS', None)
    code = (
        f'import {module}; '
        'import _paths; '
        'from dreamforge_cli_inventory import MODELS_ROOT; '
        'print(_paths.MODELS_ROOT); print(MODELS_ROOT)'
    )
    result = subprocess.run(
        [sys.executable, '-s', '-c', code],
        cwd=Path(__file__).resolve().parents[1],
        env=env, capture_output=True, text=True, check=True, timeout=60,
    )
    assert result.stdout.splitlines()[-2:] == [str(models.resolve())] * 2
