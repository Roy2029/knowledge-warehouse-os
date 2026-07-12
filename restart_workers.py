import subprocess

pids = [
    23304,   # worker (no id)
    17312,   # worker --id 1
    23740,   # worker --id 1
    21528,   # worker --id 1
    20364,   # worker --id 2
    22072,   # worker --id 3
]

for pid in pids:
    r = subprocess.run(['taskkill', '/F', '/PID', str(pid)], capture_output=True, text=True)
    print(f'{pid}: {r.stdout.strip() or r.stderr.strip() or "OK"}')
