# Serwer SAM do wspomaganego obrysowywania w Label Studio (ML backend).
#
# TORCH_INDEX wybiera wariant PyTorcha:
#   https://download.pytorch.org/whl/cpu    (domyslnie, dziala wszedzie)
#   https://download.pytorch.org/whl/cu132  (karta NVIDIA, sterownik z CUDA >= 13.2)
FROM python:3.12-slim

ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
ENV PIP_NO_CACHE_DIR=1 \
    PYTHONUNBUFFERED=1 \
    YOLO_CONFIG_DIR=/weights/.ultralytics

# OpenCV (zaleznosc ultralytics) potrzebuje tych bibliotek systemowych.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*

RUN pip install torch==2.15.0 torchvision==0.29.2 --index-url "${TORCH_INDEX}"
COPY requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt

COPY server.py /app/server.py

# Wagi modelu pobieraja sie przy pierwszym starcie do /weights (wolumen).
RUN useradd --uid 1000 --create-home app && mkdir -p /weights && chown app /weights
USER app
WORKDIR /weights

EXPOSE 9090
HEALTHCHECK --interval=10s --timeout=3s --start-period=300s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9090/health', timeout=2)"

# Jeden proces (jeden model w pamieci), kilka watkow: /health odpowiada,
# gdy trwa obliczanie maski. Samo obliczanie jest serializowane blokada.
# Bez --preload: model z CUDA musi sie zaladowac w procesie roboczym, nie przed fork().
CMD ["gunicorn", "--pythonpath", "/app", "--bind", "0.0.0.0:9090", "--workers", "1", "--threads", "4", \
     "--timeout", "300", "server:app"]
