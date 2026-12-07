FROM pytorch/pytorch:2.6.0-cuda12.4-cudnn9-devel
ARG NEMO_SHA=907edfd
ARG TYPHOON_SHA=96d786b3c7414a265e641e968485a81ce3d58188
RUN apt-get update && apt-get install -y --no-install-recommends git build-essential libsndfile1 ffmpeg curl \
    && rm -rf /var/lib/apt/lists/*
RUN git clone https://github.com/NVIDIA/NeMo /opt/NeMo && cd /opt/NeMo && git checkout ${NEMO_SHA} \
    && pip install --no-cache-dir -e ".[asr]"
RUN pip install --no-cache-dir torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
RUN git clone https://github.com/warit-s/typhoon-asr-streaming /opt/typhoon && cd /opt/typhoon && git checkout ${TYPHOON_SHA}
RUN pip install --no-cache-dir "fastapi>=0.115.0" "uvicorn[standard]>=0.30.0" "soundfile>=0.12.1" "librosa>=0.10.0" \
    "omegaconf>=2.3.0" "huggingface_hub>=0.23.0" "pythainlp>=5.1.0" numpy tqdm
WORKDIR /opt/typhoon
ENV NEMO_ROOT=/opt/NeMo MODELS_DIR=/models TRITON_CACHE_DIR=/models/.triton HF_HOME=/models/.hf
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=60s CMD curl -fs http://localhost:8000/health || exit 1
CMD ["uvicorn", "server.realtime_asr_server:app", "--host", "0.0.0.0", "--port", "8000"]
