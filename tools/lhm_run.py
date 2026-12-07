import shutil, sys, time, os
from gradio_client import Client, handle_file
IMG = sys.argv[1]; MOTION = sys.argv[2]; OUT = sys.argv[3]
c = Client('http://127.0.0.1:7860/', verbose=False)
t = time.time()
try:
    c.predict(api_name='/prepare_working_dir')
except Exception as e:
    print('prep', e)
r = c.predict(image=[{'image': handle_file(IMG), 'caption': None}],
              video=None, ref_view=1,
              video_params={'video': handle_file(MOTION), 'subtitles': None},
              visualized_center=False, motion_size=90, render_fps=30,
              api_name='/core_fn')
print(r)
v = r[1]
if isinstance(v, dict):
    v = v.get('video')
shutil.copy(v, OUT)
print('saved', OUT, 'sec', round(time.time() - t))
