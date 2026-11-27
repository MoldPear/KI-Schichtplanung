"""The shared Git policy must protect local data without hiding source files."""
import subprocess

from restaurant_planning.pipeline import ROOT


def test_gitignore_protects_local_artifacts_and_keeps_project_files_visible():
    repo=ROOT.parent
    prefix=ROOT.name+'/'
    ignored={'.idea/workspace.xml'}
    ignored.update(prefix+p for p in [
        '.venv/probe.txt','src/restaurant_planning/__pycache__/probe.pyc',
        '.pytest_cache/probe','src/restaurant_planning.egg-info/probe',
        'data/raw/new_orders.xlsx','data/raw/nested/personnel.csv',
        'data/interim/probe','data/processed/planning.sqlite',
        'data/processed/pytest.xml','data/backups/probe/old.py',
        'data/demo/unreviewed.sqlite',
        'data/demo/reference_plans/unreviewed.json',
        'models/arbitrary.bin',
        'reports/phase2/unreviewed.csv','reports/phase3_2/cp_sat/plan.xlsx',
        'reports/maintenance_tests.xml','reports/phase3_3/qa/node_modules/probe',
        '.streamlit/secrets.toml','.env','.env.production','private.key','run.log'])
    visible={'.gitignore','README.md'}
    visible.update(prefix+p for p in [
        '.gitignore','README.md','pyproject.toml','requirements-lock.txt','app.py',
        'src/restaurant_planning/__init__.py','src/restaurant_planning/ui/planning.py',
        'src/restaurant_planning/ui/styles.css','src/restaurant_planning/ui/theme.py','docs/ui_design.md',
        'config/planning.json','config/reference_phase33.json','tests/test_git_hygiene.py',
        'models/demand_production.joblib','models/demand_evaluation.joblib',
        'data/demo/planning.sqlite','data/demo/c10.sqlite','data/demo/manifest.json',
        'data/demo/reference_plans/manifest.json','data/demo/reference_plans/original173.json.gz',
        'data/demo/reference_plans/c10_173.json.gz','data/demo/reference_plans/demo199.json.gz',
        'data/demo/README.md','reports/phase2/metadata.json',
        'scripts/start_app.ps1','docs/test_maintenance.md',
        'reports/README.md','reports/test_results.md','.streamlit/config.toml','.env.example'])
    # --no-index checks the rules even for the raw files historically tracked
    # before this policy. No files or temporary repository need to be created.
    # NUL-delimited bytes avoid Windows newline conversion and Git path quoting.
    result=subprocess.run(['git','--no-optional-locks','check-ignore','--no-index','-z','--stdin'],
        cwd=repo,input=('\0'.join(sorted(ignored|visible))+'\0').encode('utf-8'),
        capture_output=True)
    assert result.returncode in (0,1),result.stderr
    assert set(result.stdout.decode('utf-8').split('\0')[:-1])==ignored
