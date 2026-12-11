import pathlib, subprocess, sys, time
exe=pathlib.Path(sys.argv[1]).resolve()
# Process survival only; no claim of visible GUI, audio or clean shutdown.
p=subprocess.Popen([str(exe)],cwd='/tmp')
try:
    for _ in range(20):
        time.sleep(1)
        if p.poll() is not None: raise SystemExit(f'STARTUP FAILED: exit {p.returncode}')
    print('STARTUP SURVIVAL: PASS (20 seconds)')
finally:
    if p.poll() is None:
        p.terminate()
        try: p.wait(timeout=10)
        except subprocess.TimeoutExpired: p.kill(); p.wait()
