"""OS-released, per-user lock: serialize headless browser jobs across processes."""
from contextlib import contextmanager
from pathlib import Path
import os
import tempfile
import time


@contextmanager
def browser_lock(timeout=90):
    path=Path(tempfile.gettempdir())/'group_digest_browser.lock'
    with path.open('a+b') as f:
        if path.stat().st_size==0:
            f.write(b'0');f.flush()
        start=time.monotonic()
        while True:
            try:
                f.seek(0)
                if os.name=='nt':
                    import msvcrt
                    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic()-start>=timeout:
                    raise TimeoutError('另一个海报浏览器任务仍在运行，请稍后重试')
                time.sleep(.05)
        try:
            yield
        finally:
            f.seek(0)
            if os.name=='nt':
                msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(f.fileno(),fcntl.LOCK_UN)
