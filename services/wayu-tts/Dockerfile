# Same base image as services/asr, so its layers are shared
FROM pytorch/pytorch:2.6.0-cuda12.4-cudnn9-devel
RUN apt-get update && apt-get install -y --no-install-recommends git curl \
    && rm -rf /var/lib/apt/lists/*
# Versions tried on this model. The base image's torch already satisfies kokoro.
RUN pip install --no-cache-dir "torch==2.6.0" "kokoro==0.9.4" "misaki[en]==0.9.4" "transformers==4.57.3" \
    "tltk==1.16" "pythainlp==5.4.1" soundfile "fastapi>=0.115.0" "uvicorn[standard]>=0.30.0" \
    "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl" \
    "git+https://github.com/wayu-research/wayu-tts-inference@07ab898d516649313926f0b843b809a962f993ad"
WORKDIR /opt/wayu-tts
ENV HF_HOME=/models/.hf WAYU_HOST=0.0.0.0
COPY serve.py /opt/wayu-tts/serve.py
EXPOSE 8002
HEALTHCHECK --interval=15s --timeout=3s --start-period=180s CMD curl -fs http://localhost:8002/health || exit 1
CMD ["python", "serve.py"]
