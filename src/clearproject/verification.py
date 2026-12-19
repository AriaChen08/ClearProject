"""Run only reviewed commands, retaining bounded output and exact content identity."""
import os
import signal
import subprocess
import sys
from pathlib import Path
import tempfile
import time

OUTPUT_LIMIT = 2 * 1024 * 1024


def stop_process(proc):
    if os.name == 'nt':
        system_root = Path(os.environ.get('SystemRoot', r'C:\Windows'))
        try:
            subprocess.run([str(system_root / 'System32/taskkill.exe'), '/PID', str(proc.pid), '/T', '/F'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if proc.poll() is None:
            proc.kill()
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass



def execute(commands, root, timeout=120):
    results = []
    for command in commands:
        with tempfile.TemporaryFile() as output:
            start = time.monotonic()
            try:
                argv = [sys.executable, *command[1:]] if command[0] == '{python}' else command
                proc = subprocess.Popen(argv, cwd=root, stdout=output, stderr=subprocess.STDOUT,
                                        shell=False, start_new_session=os.name != 'nt')
            except OSError as exc:
                results.append({'command': command, 'returncode': None, 'output': '', 'error': str(exc),
                                'seconds': round(time.monotonic() - start, 2), 'passed': False})
                break
            stopped = None
            while proc.poll() is None:
                if time.monotonic() - start > timeout:
                    stopped = '验证超时'
                elif os.fstat(output.fileno()).st_size > OUTPUT_LIMIT:
                    stopped = '验证输出超过 2 MB'
                if stopped:
                    stop_process(proc)
                    break
                time.sleep(.05)
            proc.wait()
            if stopped is None and os.fstat(output.fileno()).st_size > OUTPUT_LIMIT:
                stopped = '验证输出超过 2 MB'
            output.seek(0)
            text = output.read(OUTPUT_LIMIT).decode('utf-8', errors='replace')
            results.append({'command': command, 'returncode': proc.returncode, 'output': text,
                            'error': stopped, 'seconds': round(time.monotonic() - start, 2),
                            'passed': proc.returncode == 0 and stopped is None})
            if not results[-1]['passed']:
                break
    return {'passed': bool(results) and all(r['passed'] for r in results), 'results': results}
