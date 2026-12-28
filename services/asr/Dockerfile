FROM pytorch/pytorch:2.6.0-cuda12.4-cudnn9-devel
ARG NEMO_SHA=907edfd
# Unused. Removing it changes the cache key of every layer below, which re-downloads NeMo and
# torchaudio (several GB). Drop it the next time NEMO_SHA or the base image changes.
ARG TYPHOON_SHA=96d786b3c7414a265e641e968485a81ce3d58188
RUN apt-get update && apt-get install -y --no-install-recommends git build-essential libsndfile1 ffmpeg curl \
    && rm -rf /var/lib/apt/lists/*
RUN git clone https://github.com/NVIDIA/NeMo /opt/NeMo && cd /opt/NeMo && git checkout ${NEMO_SHA} \
    && pip install --no-cache-dir -e ".[asr]"
RUN pip install --no-cache-dir torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
RUN pip install --no-cache-dir "fastapi>=0.115.0" "uvicorn[standard]>=0.30.0"
RUN pip install --no-cache-dir "paxa-poopeyasr==0.3.0"
WORKDIR /opt/asr
ENV TRITON_CACHE_DIR=/models/.triton HF_HOME=/models/.hf
# NeMo's imports start one compiler process per CPU (about 330 MB together); nothing here compiles
ENV TORCHINDUCTOR_COMPILE_THREADS=1
COPY serve.py /opt/asr/serve.py
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=180s CMD curl -fs http://localhost:8000/health || exit 1
CMD ["python", "serve.py"]
