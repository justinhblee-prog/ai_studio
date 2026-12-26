# Engine server for this PC (E-0b): API + Python 3.11 + Blender (bpy) + MakeHuman CC0 data. See docs/BLENDER_RENDER.md.
# For a host without a GPU or Blender (Render / Railway / Fly.io) use Dockerfile.api instead: same app, no bpy (docs/EXTERNAL_DEPLOYMENT_GUIDE.md).
FROM python:3.11-slim-bookworm
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends ffmpeg git libxi6 libxxf86vm1 libxfixes3 libxkbcommon0 libsm6 libgl1 libgomp1 libxrender1 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt bpy==5.0.1 numpy pydantic Pillow
# CC0 assets only (the MakeHuman code is GPL and is not used)
RUN git clone -q --depth 1 --filter=blob:none --sparse https://github.com/makehumancommunity/makehuman.git /opt/mh \
 && git -C /opt/mh sparse-checkout set makehuman/data/3dobjs makehuman/data/targets/macrodetails makehuman/data/rigs \
 && rm -rf /opt/mh/.git
COPY app app
COPY scripts scripts
ENV RENDER3D_ENABLED=true BLENDER_PYTHON=/usr/local/bin/python MH_DATA=/opt/mh/makehuman/data \
    OUTPUT_DIR=/data/outputs ASSET_STORAGE_DIR=/data/private_assets ASSET_DATABASE_PATH=/data/assets.sqlite3 LIBRARY_STORAGE_DIR=/data/library_assets
VOLUME /data
EXPOSE 8000
# The host decides the port when it passes PORT (Render, Railway); 8000 is the local default.
CMD ["sh", "-c", "python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
