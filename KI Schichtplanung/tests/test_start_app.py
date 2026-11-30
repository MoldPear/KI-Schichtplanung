"""Startup guarantees without creating models or downloading packages in tests."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('start_app', ROOT / 'scripts/start_app.py')
starter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(starter)


def test_real_lock_with_bom_is_accepted():
    requirements = dict(starter.locked_requirements())
    assert requirements['scikit-learn'] == '1.9.1'
    assert requirements['streamlit'] and requirements['ortools']


def test_satisfied_environment_never_runs_pip_install(monkeypatch):
    expected = dict(starter.locked_requirements())
    calls = []
    monkeypatch.setattr(starter.metadata, 'version', expected.__getitem__)
    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout='', stderr='')
    monkeypatch.setattr(starter.subprocess, 'run', run)
    starter.ensure_dependencies()
    assert calls and all('install' not in command for command in calls)


def test_missing_dependency_triggers_lock_install_and_is_rechecked(monkeypatch):
    expected = dict(starter.locked_requirements())
    installed = dict(expected)
    del installed['streamlit']
    calls = []
    def version(name):
        if name not in installed:
            raise starter.metadata.PackageNotFoundError(name)
        return installed[name]
    def run(command, **kwargs):
        calls.append(command)
        if 'install' in command:
            installed.update(expected)
        return SimpleNamespace(returncode=0, stdout='', stderr='')
    monkeypatch.setattr(starter.metadata, 'version', version)
    monkeypatch.setattr(starter.subprocess, 'run', run)
    starter.ensure_dependencies()
    assert sum('install' in command for command in calls) == 1
    assert str(starter.LOCK) in next(command for command in calls if 'install' in command)


def test_missing_project_files_fail_before_environment_creation(tmp_path, monkeypatch):
    monkeypatch.setattr(starter, 'ROOT', tmp_path)
    with pytest.raises(starter.StartError, match='demand_production.joblib'):
        starter.main(['--check'])
    assert not (tmp_path / '.venv').exists()


def test_modified_model_is_detected(tmp_path, monkeypatch):
    names = ['models/demand_production.joblib', 'models/demand_evaluation.joblib',
             'data/demo/planning.sqlite', 'data/demo/c10.sqlite']
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'fixture')
    digest = starter.hashlib.sha256(b'fixture').hexdigest()
    (tmp_path / 'data/demo/manifest.json').write_text(json.dumps({'sha256': dict.fromkeys(names, digest)}))
    for folder in ['data/demo/reference_plans','data/processed/saved_plans']:
        directory=tmp_path/folder
        directory.mkdir(parents=True,exist_ok=True)
        (directory/'manifest.json').write_text(json.dumps({'sha256':{}}))
    monkeypatch.setattr(starter, 'ROOT', tmp_path)
    monkeypatch.setattr(starter, 'required_files', lambda: names)
    starter.check_files()
    (tmp_path / names[0]).write_bytes(b'modified')
    with pytest.raises(starter.StartError, match='Pruefsumme'):
        starter.check_files()


def test_incompatible_python_is_rejected_before_install(monkeypatch):
    monkeypatch.setattr(starter.sys, 'version_info', (3, 11, 0))
    with pytest.raises(starter.StartError, match='Python 3.12'):
        starter.main(['--check'])


def test_broken_environment_is_preserved_with_actionable_error(tmp_path, monkeypatch):
    folder = tmp_path / '.venv'
    folder.mkdir()
    marker = folder / 'keep.txt'
    marker.write_text('existing')
    monkeypatch.setattr(starter, 'ENVIRONMENT', folder)
    with pytest.raises(starter.StartError, match='umbenennen'):
        starter.environment_python()
    assert marker.read_text() == 'existing'


def test_occupied_explicit_port_is_reported():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        sock.listen()
        with pytest.raises(starter.StartError, match='Port'):
            starter.available_port(sock.getsockname()[1])


def run_bat(bat, cwd, env=None):
    command = f'"{os.environ.get("COMSPEC", "cmd.exe")}" /d /s /c ""{bat}" --check"'
    return subprocess.run(command, cwd=cwd, env=env, input='\n', text=True,
                          capture_output=True, timeout=120)


@pytest.mark.skipif(os.name != 'nt', reason='Windows batch entry point')
def test_bat_works_from_other_working_directory_with_spaces(tmp_path):
    if not (ROOT / '.venv/Scripts/python.exe').is_file():
        pytest.skip('Requires the installed project environment')
    result = run_bat(ROOT / 'Start.bat', tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'keine Paketinstallation' in result.stdout
    assert 'Original173=173, C10=173, Demo199=199' in result.stdout


@pytest.mark.skipif(os.name != 'nt', reason='Windows batch entry point')
def test_bat_missing_python_shows_error_without_creating_venv(tmp_path):
    folder = tmp_path / 'Abgabe mit Leerzeichen'
    (folder / 'scripts').mkdir(parents=True)
    shutil.copy2(ROOT / 'Start.bat', folder / 'Start.bat')
    shutil.copy2(ROOT / 'scripts/start_app.py', folder / 'scripts/start_app.py')
    env = dict(os.environ, PATH=str(tmp_path), LOCALAPPDATA=str(tmp_path))
    env.pop('KI_PLAN_PYTHON', None)
    result = run_bat(folder / 'Start.bat', tmp_path, env)
    assert result.returncode == 1
    assert 'Python 3.12 mit 64 Bit wurde nicht gefunden' in result.stdout
    assert not (folder / '.venv').exists()


@pytest.mark.skipif(os.name != 'nt', reason='Windows batch entry point')
def test_bat_reports_incomplete_project_before_python_lookup(tmp_path):
    shutil.copy2(ROOT / 'Start.bat', tmp_path / 'Start.bat')
    result = run_bat(tmp_path / 'Start.bat', tmp_path)
    assert result.returncode == 1
    assert 'scripts\\start_app.py fehlt' in result.stdout
