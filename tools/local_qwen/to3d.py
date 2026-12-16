import requests, time, sys, os
B = 'http://127.0.0.1:8901'
for i in range(60):
    try:
        if requests.get(B + '/health', timeout=3).json().get('ok'): break
    except Exception: pass
    time.sleep(5)
print('health', requests.get(B + '/health').text, flush=True)
D = r'C:\dev\ais_local\comfy'
names = sys.argv[1:]
for n in names:
    t = time.time()
    with open(rf'{D}\{n}.png', 'rb') as f:
        r = requests.post(B + '/convert', files={'image': (n + '.png', f, 'image/png')}, timeout=900)
    print(n, r.status_code, len(r.content), round(time.time() - t), 's', flush=True)
    if r.status_code == 200:
        open(rf'{D}\{n}.glb', 'wb').write(r.content)
