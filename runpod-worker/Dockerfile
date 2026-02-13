# InfiniteTalk RunPod Worker
# Generates unlimited-length lip-synced video from image + audio
# Based on MeiGen-AI/InfiniteTalk

FROM runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04

SHELL ["/bin/bash", "-c"]

# Install system dependencies
RUN apt-get update && apt-get install -y \
    git \
    git-lfs \
    ffmpeg \
    libsm6 \
    libxext6 \
    libgl1-mesa-glx \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Clone InfiniteTalk
RUN git clone https://github.com/MeiGen-AI/InfiniteTalk.git /app/InfiniteTalk

WORKDIR /app/InfiniteTalk

# Install Python dependencies (base image already has PyTorch/CUDA)
# Skip torch install - already in base image
RUN pip install --no-cache-dir xformers --index-url https://download.pytorch.org/whl/cu124 || \
    pip install --no-cache-dir xformers
RUN pip install --no-cache-dir ninja psutil packaging wheel
RUN pip install --no-cache-dir flash-attn --no-build-isolation || echo "flash-attn install failed, continuing"
RUN pip install --no-cache-dir -r requirements.txt
RUN pip install --no-cache-dir runpod boto3 httpx

# Install librosa without conda
RUN pip install --no-cache-dir librosa soundfile

# Create weights directory (models downloaded at runtime or baked in)
RUN mkdir -p weights

# Copy handler
COPY handler.py /app/handler.py
COPY download_models.py /app/download_models.py

# Download models at build time (optional - can be done at runtime)
# Uncomment to bake models into image (larger image, faster cold start)
# RUN python /app/download_models.py

WORKDIR /app

# Set environment
ENV PYTHONUNBUFFERED=1
ENV HF_HOME=/app/hf_cache

CMD ["python", "-u", "handler.py"]
