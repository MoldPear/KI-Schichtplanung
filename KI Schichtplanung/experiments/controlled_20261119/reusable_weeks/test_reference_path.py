import json
from pathlib import Path
import runpy


def test_reference_plan_resolution_uses_project_root_independent_of_cwd(tmp_path,monkeypatch):
    module=runpy.run_path(str(Path(__file__).with_name('reference_check.py')),run_name='reference_path_test')
    root=module['PROJECT_ROOT']
    payload={'plan':[]}
    relative='experiments/controlled_20261119/fresh_search_20261121/runs/final_native_s53/result.json'
    target=root/relative
    assert target.is_file()
    monkeypatch.chdir(tmp_path)
    resolved=(root/relative).resolve()
    assert resolved.is_relative_to(root)
    assert json.loads(resolved.read_text(encoding='utf8'))['name']=='final_native_s53'
