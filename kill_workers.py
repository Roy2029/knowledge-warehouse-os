import subprocess, sys
pids = [23740, 21528, 20364, 22072, 23304]
for pid in pids:
    r = subprocess.run(['taskkill', '/F', '/PID', str(pid)], capture_output=True, text=True)
    print(f'PID {pid}: {r.stdout.strip() or r.stderr.strip()}')
print('Done')
