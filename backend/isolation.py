import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from .config import DATA_DIR, JOB_TIMEOUT_SECONDS, RESULT_DIR
from .storage import STORAGE_LOCK, TOTAL_STORAGE_BYTES

ROOT = Path(__file__).resolve().parent.parent
WORK_DIR = DATA_DIR / 'work'
WORK_DIR.mkdir(parents=True, exist_ok=True)
MEMORY_BYTES = int(os.environ.get('KAKAROT_WORKER_MEMORY_MB', '1024')) * 1024 * 1024
STORAGE_BYTES = int(os.environ.get('KAKAROT_WORKER_STORAGE_MB', '512')) * 1024 * 1024
ENGINE_LIMIT = int(os.environ.get('KAKAROT_ENGINE_CONCURRENCY', '1'))
SLOTS = {}
LOCK = threading.Lock()


class WorkerError(Exception):
    pass


def _kill(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def _tree_usage(pid):
    pending=[pid]
    visited=set()
    rss=0
    cpu_ticks=0
    while pending:
        current=pending.pop()
        if current in visited: continue
        visited.add(current)
        try:
            stat=Path(f'/proc/{current}/stat').read_text().rsplit(')',1)[1].split()
            cpu_ticks+=int(stat[11])+int(stat[12])
            rss+=int(stat[21])*os.sysconf('SC_PAGE_SIZE')
            children=Path(f'/proc/{current}/task/{current}/children')
            if children.is_file(): pending.extend(map(int,children.read_text().split()))
        except (OSError,ValueError,IndexError): pass
    return rss,cpu_ticks/os.sysconf('SC_CLK_TCK')


def _run(payload, engine, cancelled=None):
    with LOCK:
        slot = SLOTS.setdefault(engine, threading.BoundedSemaphore(max(1, ENGINE_LIMIT)))
    deadline = time.monotonic() + JOB_TIMEOUT_SECONDS
    while not slot.acquire(timeout=.1):
        if cancelled and cancelled():
            raise WorkerError('Cancelled by user')
        if time.monotonic() > deadline:
            raise WorkerError('Timed out waiting for the conversion engine')
    try:
        with tempfile.TemporaryDirectory(prefix='job-', dir=WORK_DIR) as folder:
            work = Path(folder)
            payload['files'] = [str(Path(path).resolve()) for path in payload['files']]
            payload['limits'] = {'cpu': JOB_TIMEOUT_SECONDS, 'memory': MEMORY_BYTES, 'storage': STORAGE_BYTES}
            task = work / 'task.json'
            reply = work / 'reply.json'
            task.write_text(json.dumps(payload), encoding='utf-8')
            environment = dict(os.environ, KAKAROT_DATA_DIR=str(work), TMPDIR=str(work), PYTHONPATH=str(ROOT), OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1', PYTHONDONTWRITEBYTECODE='1')
            process = subprocess.Popen([sys.executable, '-m', 'backend.worker', str(task), str(reply)], cwd=work, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            try:
                while process.poll() is None:
                    if cancelled and cancelled():
                        raise WorkerError('Cancelled by user')
                    if time.monotonic() > deadline:
                        raise WorkerError('Conversion exceeded the processing timeout')
                    rss,cpu = _tree_usage(process.pid)
                    if rss > MEMORY_BYTES: raise WorkerError('Conversion exceeded its process-tree memory limit')
                    if cpu > JOB_TIMEOUT_SECONDS: raise WorkerError('Conversion exceeded its process-tree CPU limit')
                    size = sum(path.stat().st_size for path in work.rglob('*') if path.is_file() and not path.is_symlink())
                    if size > STORAGE_BYTES:
                        raise WorkerError('Conversion exceeded its temporary storage quota')
                    time.sleep(.025)
                if process.returncode or not reply.is_file():
                    raise WorkerError('Conversion worker stopped or exceeded a resource limit')
                answer = json.loads(reply.read_text(encoding='utf-8'))
                if answer.get('error'):
                    raise WorkerError(answer['error'])
                if 'output' in answer:
                    source = Path(answer['output']).resolve()
                    if not source.is_relative_to(work.resolve()) or source.is_symlink():
                        raise WorkerError('Invalid worker output')
                    destination = RESULT_DIR / source.name
                    from .config import UPLOAD_DIR
                    with STORAGE_LOCK:
                        occupied=0
                        for store in (UPLOAD_DIR,RESULT_DIR):
                            for item in store.iterdir():
                                try:
                                    if item.is_file(): occupied+=item.stat().st_size
                                except FileNotFoundError: pass
                        if occupied+source.stat().st_size>TOTAL_STORAGE_BYTES:
                            raise WorkerError('Aggregate upload/result storage quota is full')
                        shutil.copyfile(source, destination)
                    return destination
                return answer['result']
            finally:
                if process.poll() is None:
                    _kill(process)
    finally:
        slot.release()


def inspect_isolated(path, name, metadata=True):
    return _run({'action': 'inspect', 'files': [str(path)], 'names': [name], 'metadata': metadata}, 'inspection')


def compare_isolated(before, after):
    return _run({'action': 'compare', 'files': [str(before), str(after)]}, 'image-preview')


def convert_isolated(files, operation, output_format, options, job_id, names, formats, cancelled=None):
    from converters.extended import BY_ID
    item = BY_ID.get(operation.removeprefix('extended:'), {})
    engine = item.get('engine', operation.split('_', 1)[0])
    return _run({'action': 'convert', 'files': list(map(str, files)), 'operation': operation, 'output_format': output_format, 'options': options, 'job_id': job_id, 'names': names, 'formats': formats}, engine, cancelled)
