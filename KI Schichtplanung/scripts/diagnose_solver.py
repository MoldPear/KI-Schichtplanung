"""Repeat the unchanged scheduling tests in fresh, monitored Python processes.

Output stays outside reports/ so reference33's report-integrity audit cannot
mistake a live diagnostic log for a changed input. No source data is written.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic,process_time

import psutil

ROOT=Path(__file__).resolve().parents[1]
ES_CONTINUOUS=0x80000000
ES_SYSTEM_REQUIRED=0x00000001


@contextmanager
def keep_awake(request=None):
    """Prevent automatic idle sleep only for this controller thread's lifetime.

    No power plan is edited and display sleep stays allowed. Manual suspend
    remains possible. Always release our request, including on exceptions.
    """
    if request is None and sys.platform=='win32':
        import ctypes
        request=ctypes.windll.kernel32.SetThreadExecutionState
        request.argtypes=[ctypes.c_uint32]
        request.restype=ctypes.c_uint32
    if request is None:
        yield dict(requested=False,reason='non-Windows host')
        return
    previous=request(ES_CONTINUOUS|ES_SYSTEM_REQUIRED)
    if not previous:
        raise OSError('Windows rejected the temporary automatic-sleep guard')
    try:
        yield dict(requested=True,display_sleep_blocked=False,power_plan_changed=False)
    finally:
        if not request(previous|ES_CONTINUOUS):
            raise OSError('Windows could not release the temporary sleep guard')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs():
    paths=[p for p in (ROOT/'data/raw').rglob('*') if p.is_file()]
    paths+=list((ROOT/'config').glob('*.json'))+list((ROOT/'models').glob('*.joblib'))
    paths+=[ROOT/'data/processed/planning.sqlite']
    return {p.relative_to(ROOT).as_posix():sha(p) for p in paths}


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=True,indent=2),encoding='utf-8')


def stop_test_tree(proc):
    """Windows venv launchers can have the actual interpreter as a child."""
    try:
        parent=psutil.Process(proc.pid)
        owned=list(reversed(parent.children(recursive=True)))+[parent]
    except psutil.NoSuchProcess:
        return
    for process in owned:
        try:
            process.terminate()
        except psutil.NoSuchProcess:
            pass
    _,alive=psutil.wait_procs(owned,timeout=10)
    for process in alive:
        try:
            process.kill()
        except psutil.NoSuchProcess:
            pass


def run(args):
    base=args.output.resolve()
    if not base.is_relative_to((ROOT/'data/processed').resolve()):
        raise ValueError('Diagnostic output must stay under data/processed')
    out=base/args.label
    out.mkdir(parents=True,exist_ok=False)
    before=inputs()
    env=os.environ.copy()
    env.update(PYTHONHASHSEED=str(args.hash_seed),PYTHONDONTWRITEBYTECODE='1',
        RESTAURANT_DIAG_OUTPUT=str(out),RESTAURANT_DIAG_REVERSE='1' if args.reverse else '0',
        PYTEST_ADDOPTS='')
    for name in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:
        env[name]=str(args.native_threads)
    env['PYTHONPATH']=os.pathsep.join([str(ROOT/'src'),str(ROOT/'scripts'),env.get('PYTHONPATH','')])
    command=[sys.executable,'-m','pytest','-q','-p','solver_probe',
             '--junitxml='+str(out/'tests.xml')]
    if args.kind=='isolated':
        command+=['tests/test_phase33.py::test_end_to_end_four_restaurants_full_week']
    started=datetime.now(timezone.utc).isoformat(); begin=monotonic(); cpu=process_time()
    peak_rss=0; max_gap=0; last=begin; timed_out=False
    git=subprocess.check_output(['git','--no-optional-locks','status','--porcelain=v1'],cwd=ROOT)
    write(out/'conditions.json',dict(kind=args.kind,hash_seed=args.hash_seed,
        native_thread_limit=args.native_threads,reverse=args.reverse,command=command,
        cwd=str(ROOT),python=sys.version,git_status_before=git.decode('utf-8'),
        diagnostic_script_sha256={n:sha(ROOT/'scripts'/n) for n in ['diagnose_solver.py','solver_probe.py']},
        input_sha256=before,source_sha256={p.relative_to(ROOT).as_posix():sha(p)
            for p in (ROOT/'src/restaurant_planning').rglob('*.py')},
        test_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in (ROOT/'tests').glob('*.py')},
        started_at_utc=started,controller_pid=os.getpid(),timeout_seconds=args.timeout))
    with keep_awake() as guard:
        write(out/'awake_guard.json',dict(**guard,released=False))
        with (out/'pytest.log').open('w',encoding='utf-8') as logfile, (out/'monitor.jsonl').open('w',encoding='utf-8') as monitor:
            proc=subprocess.Popen(command,cwd=ROOT,env=env,stdout=logfile,stderr=subprocess.STDOUT)
            child=psutil.Process(proc.pid)
            psutil.cpu_percent(interval=None)
            try:
                while proc.poll() is None:
                    now=monotonic(); gap=now-last; max_gap=max(max_gap,gap); last=now
                    record=dict(utc=datetime.now(timezone.utc).isoformat(),elapsed_seconds=now-begin,
                        controller_gap_seconds=gap,system_cpu_percent=psutil.cpu_percent(interval=None),
                        available_memory_bytes=psutil.virtual_memory().available)
                    try:
                        processes=[child]+child.children(recursive=True)
                        samples=[]
                        for process in processes:
                            try:
                                times=process.cpu_times()
                                samples.append(dict(pid=process.pid,cpu_seconds=times.user+times.system,
                                    threads=process.num_threads(),rss_bytes=process.memory_info().rss))
                            except psutil.NoSuchProcess:
                                pass
                        rss=sum(s['rss_bytes'] for s in samples); peak_rss=max(peak_rss,rss)
                        record.update(child_cpu_seconds=sum(s['cpu_seconds'] for s in samples),
                            child_threads=sum(s['threads'] for s in samples),rss_bytes=rss,process_tree=samples)
                    except psutil.NoSuchProcess:
                        pass
                    monitor.write(json.dumps(record)+'\n'); monitor.flush()
                    if now-begin>args.timeout:
                        timed_out=True; stop_test_tree(proc); break
                    try:
                        proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if proc.poll() is None:
                    stop_test_tree(proc)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill(); proc.wait()
    write(out/'awake_guard.json',dict(**guard,released=True))
    unchanged=inputs()==before
    result=dict(label=args.label,kind=args.kind,exit_code=proc.returncode,timed_out=timed_out,
        started_at_utc=started,ended_at_utc=datetime.now(timezone.utc).isoformat(),
        elapsed_seconds=monotonic()-begin,controller_cpu_seconds=process_time()-cpu,
        peak_child_rss_bytes=peak_rss,max_controller_gap_seconds=max_gap,
        interruption_suspected=max_gap>15,input_files_unchanged=unchanged)
    write(out/'run.json',result)
    print(json.dumps(result),flush=True)
    return proc.returncode if unchanged else 3


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--label',required=True)
    parser.add_argument('--kind',choices=['isolated','full'],required=True)
    parser.add_argument('--hash-seed',type=int,default=0)
    parser.add_argument('--native-threads',type=int,default=1)
    parser.add_argument('--reverse',action='store_true')
    parser.add_argument('--timeout',type=int,default=1200)
    args=parser.parse_args()
    if Path(args.label).name!=args.label or args.label in ('.','..'):
        parser.error('label must be a single directory name')
    raise SystemExit(run(args))


if __name__=='__main__':
    main()
