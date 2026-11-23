"""Attach full-suite and integrity evidence to an already completed Phase-5 run."""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from restaurant_planning.analysis.evaluation import ROOT, check_hashes, sha, write


def verify(output, tests):
    output, tests = output.resolve(), tests.resolve()
    if not output.is_relative_to((ROOT/'reports/phase5').resolve()):
        raise ValueError('Phase-5-Ausgabe erforderlich')
    if (output/'quality_assurance.json').exists():
        raise FileExistsError('QA-Nachweis existiert bereits')
    manifest = json.loads((output/'manifest.json').read_text(encoding='utf-8'))
    if not manifest['complete']:
        raise RuntimeError('Evaluationslauf unvollständig')
    process = json.loads((tests/'run.json').read_text(encoding='utf-8'))
    conditions = json.loads((tests/'conditions.json').read_text(encoding='utf-8'))
    if (process['kind'] != 'full' or process['exit_code'] != 0 or process['timed_out']
            or process['interruption_suspected'] or not process['input_files_unchanged']):
        raise RuntimeError('Vollständiger, erfolgreicher Testlauf erforderlich')
    xml = ET.parse(tests/'tests.xml')
    cases = xml.findall('.//testcase')
    failures, errors, skipped = [len(xml.findall('.//'+name)) for name in ['failure', 'error', 'skipped']]
    if failures or errors or skipped:
        raise RuntimeError(f'Tests: {failures} failures, {errors} errors, {skipped} skipped')
    before = json.loads((output/'protected_inputs.json').read_text(encoding='utf-8'))
    integrity = check_hashes(ROOT, before)
    source_check = check_hashes(ROOT, manifest['source_sha256'])
    # The full test process must have used the currently evaluated source code.
    check_hashes(ROOT, conditions['source_sha256'])
    check_hashes(ROOT, conditions['test_sha256'])
    branch_manifest = json.loads((output/'branch_timing_manifest.json').read_text(encoding='utf-8'))
    if not branch_manifest['complete']:
        raise RuntimeError('Filial-Einzelmessung unvollständig')
    check_hashes(ROOT, branch_manifest['source_sha256'])
    result = dict(tests=dict(passed=len(cases), failed=failures, errors=errors, skipped=skipped,
        seconds=sum(float(s.attrib['time']) for s in xml.findall('.//testsuite')),
        junit=(tests/'tests.xml').relative_to(ROOT).as_posix(), junit_sha256=sha(tests/'tests.xml')),
        process=process, integrity=integrity, benchmark_sources_unchanged=source_check,
        test_sources_unchanged=True, branch_benchmark_sources_unchanged=True,
        original_tests_unchanged=all(sha(ROOT/name) == value for name, value in manifest['source_sha256'].items()
                                     if name.startswith('tests/')))
    write(output/'quality_assurance.json', result)
    text = (f'\n## Abschließende Qualitätssicherung\n\n'
            f'Vollständige Testsuite: **{len(cases)} bestanden, 0 fehlgeschlagen, 0 Fehler, 0 übersprungen**; '
            f'{result["tests"]["seconds"]:.2f} Sekunden. Überwachter Prozess: Exitcode 0, kein Timeout, keine erkannte Unterbrechung. '
            f'Alle {integrity["checked_files"]} vor Phase 5 vorhandenen geschützten Dateien sind hashgleich. '
            f'Die bei den Messungen verwendeten Python-Dateien sowie die im Testprozess erfassten Quellen und Tests sind unverändert. '
            f'Nachweise: [quality_assurance.json](quality_assurance.json), '
            f'[JUnit](../../../{result["tests"]["junit"]}).\n')
    with (output/'report.md').open('a', encoding='utf-8') as report:
        report.write(text)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tests', type=Path, required=True)
    args = parser.parse_args()
    verify(args.output, args.tests)
