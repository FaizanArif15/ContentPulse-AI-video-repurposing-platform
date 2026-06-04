FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# System deps:
#   ffmpeg        — media rendering (FFmpeg clips)
#   libsndfile1   — audio file I/O required by whisperx/soundfile
#   libgomp1      — OpenMP threading required by whisperx/ctranslate2
#   git           — whisperx pulls pyannote models via git at install time
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg \
        libsndfile1 \
        libgomp1 \
        git \
    && rm -rf /var/lib/apt/lists/*

RUN python -m pip install --no-cache-dir uv==0.11.16

# Install CPU-only PyTorch before uv sync so whisperx resolves the right wheels.
# Using the official PyTorch CPU index avoids pulling the large CUDA bundles.
RUN python -m pip install --no-cache-dir \
        torch==2.6.0 \
        torchaudio==2.6.0 \
        --index-url https://download.pytorch.org/whl/cpu

COPY pyproject.toml uv.lock ./
# --no-build-isolation lets uv reuse the torch already installed above.
RUN uv sync --frozen --no-cache --no-build-isolation

COPY . .

ENV PATH="/app/.venv/bin:$PATH"

# Pre-download the wav2vec2 English alignment model used by whisperx on first
# transcription so the container is ready without a cold network fetch.
RUN python - <<'EOF'
import whisperx, torch
whisperx.load_align_model(language_code="en", device="cpu")
EOF

EXPOSE 8000

CMD ["bash", "-lc", "uv run alembic upgrade head && uv run uvicorn app.main:app --host 0.0.0.0 --port 8000"]
