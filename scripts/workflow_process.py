"""Keep explicitly authorized runners inside the lifetime of their work directory."""
from contextlib import contextmanager
import os
import signal
import subprocess


@contextmanager
def windows_job(proc):
    """Bind only this invocation to a private, unnamed Windows job before sending input."""
    import ctypes
    from ctypes.wintypes import HANDLE
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = HANDLE
    job = HANDLE(kernel.CreateJobObjectW(None, None))
    try:
        # Popen retains the native process handle on Windows until it closes.
        if not job or not kernel.AssignProcessToJobObject(job, HANDLE(proc._handle)):
            error = ctypes.WinError(ctypes.get_last_error())
            proc.kill()
            raise error

        def terminate():
            if not kernel.TerminateJobObject(job, 1):
                raise ctypes.WinError(ctypes.get_last_error())

        yield terminate
    finally:
        if job:
            kernel.CloseHandle(job)


@contextmanager
def session(proc):
    if os.name == "nt":
        with windows_job(proc) as terminate:
            yield terminate
    else:
        def terminate():
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        yield terminate


def run(argv, cwd, timeout, data=None):
    # A runner can start build processes and nested regression runners. Reap the tree
    # before releasing the work directory, including on a keyboard interrupt.
    with subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=os.name != "nt") as proc, session(proc) as stop:
        try:
            stdout, stderr = proc.communicate(data, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            stop()
            exc.output, exc.stderr = proc.communicate()
            raise
        except BaseException:
            stop()
            proc.communicate()
            raise
        return subprocess.CompletedProcess(argv, proc.returncode, stdout, stderr)
