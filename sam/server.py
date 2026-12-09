"""ML backend Label Studio: SAM (ultralytics) zamienia klikniecie albo ramke w obrys.

Protokol (Label Studio 1.23, label_studio/ml/api_connector.py):
  GET  /health  -> {"status": "UP"}
  POST /setup   -> {"model_version": ...}
  POST /predict -> {"results": [{"result": [...], "score": ..., "model_version": ...}]}

/predict odpowiada tylko na zapytania interaktywne (params.context z punktami
lub ramka narysowana narzedziem smart). Bez kontekstu zwraca pusta liste, wiec
Label Studio nie tworzy pustych predykcji dla zadan.

Wynik to <PolygonLabels> z konfiguracji projektu (pierwszy bez smart="true"),
z etykieta wybrana w narzedziu SAM. Obrazy czytane wprost z wolumenow:
  /data/local-files/?d=<sciezka>  -> FILES_ROOT/<sciezka>
  /data/upload/<...>              -> MEDIA_ROOT/upload/<...>
"""
import logging
import os
import threading
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET

import cv2
import numpy as np
from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

SAM_MODEL = os.environ.get("SAM_MODEL", "sam2.1_t.pt")
SAM_DEVICE = os.environ.get("SAM_DEVICE", "cpu")
SIMPLIFY_PX = float(os.environ.get("SAM_SIMPLIFY_PX", "1.5"))
FILES_ROOT = os.environ.get("FILES_ROOT", "/data/files")
MEDIA_ROOT = os.environ.get("MEDIA_ROOT", "/data/ls/media")
MODEL_VERSION = f"sam:{os.path.splitext(SAM_MODEL)[0]}"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("sam")
app = Flask(__name__)


class Sam:
    """Model z pamiecia cech ostatniego obrazu (kolejne klikniecia na tym samym
    zdjeciu nie licza enkodera od nowa)."""

    def __init__(self):
        from ultralytics.models.sam import Predictor, SAM2Predictor

        cls = SAM2Predictor if "sam2" in SAM_MODEL.lower() else Predictor
        overrides = dict(task="segment", mode="predict", model=SAM_MODEL, device=SAM_DEVICE,
                         imgsz=1024, conf=0.0, save=False, verbose=False)
        self.predictor = cls(overrides=overrides)
        self.lock = threading.Lock()
        self.image_key = None
        # Rozgrzewka: laduje wagi (pobiera je przy pierwszym starcie) i sprawdza urzadzenie.
        t = time.time()
        self.segment(np.zeros((64, 64, 3), np.uint8), "warmup", points=[(32, 32, 1)], box=None)
        log.info("model %s na %s gotowy w %.1fs", SAM_MODEL, SAM_DEVICE, time.time() - t)

    def segment(self, image, key, points, box):
        """Maska (H, W) bool albo None. points: [(x, y, 1|0)] w pikselach, box: (x1, y1, x2, y2)."""
        kwargs = {}
        if box is not None:
            kwargs["bboxes"] = [list(box)]
        if points:
            kwargs["points"] = [[[x, y] for x, y, _ in points]]
            kwargs["labels"] = [[lab for _, _, lab in points]]
        with self.lock:
            if key != self.image_key:
                self.predictor.reset_image()
                self.predictor.set_image(image)
                self.image_key = key
            res = self.predictor(**kwargs)
        if not res or res[0].masks is None or len(res[0].masks.data) == 0:
            return None
        return res[0].masks.data[0].cpu().numpy() > 0.5


sam = None


def polygon_tag(label_config):
    """(nazwa, toName, etykiety) pierwszego <PolygonLabels> bez smart="true"."""
    root = ET.fromstring(label_config)
    for el in root.iter("PolygonLabels"):
        if el.get("smart", "").lower() != "true":
            return el.get("name"), el.get("toName"), [l.get("value") for l in el.iter("Label")]
    return None


def image_path(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.path.rstrip("/").endswith("/data/local-files"):
        rel, root = urllib.parse.parse_qs(parsed.query).get("d", [""])[0], FILES_ROOT
    elif "/data/upload/" in parsed.path:
        rel, root = parsed.path.split("/data/upload/", 1)[1], os.path.join(MEDIA_ROOT, "upload")
    else:
        raise ValueError(f"nieobslugiwany adres obrazu: {url}")
    path = os.path.realpath(os.path.join(root, urllib.parse.unquote(rel)))
    if not path.startswith(os.path.realpath(root) + os.sep):
        raise ValueError(f"sciezka poza katalogiem danych: {url}")
    return path


def mask_to_polygon(mask):
    """Najwiekszy kontur maski, uproszczony, w pikselach."""
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    c = max(contours, key=cv2.contourArea)
    if SIMPLIFY_PX > 0:
        c = cv2.approxPolyDP(c, SIMPLIFY_PX, True)
    pts = c.reshape(-1, 2)
    return pts if len(pts) >= 3 else None


def prompts(context, width, height):
    """Punkty (piksele, 1/0), ramka (piksele) i etykieta z kontekstu Label Studio."""
    points, box, label = [], None, None
    for r in context.get("result") or []:
        v, kind = r.get("value") or {}, r.get("type")
        if kind == "keypointlabels":
            points.append((v["x"] * width / 100, v["y"] * height / 100, 1 if r.get("is_positive", True) else 0))
        elif kind == "rectanglelabels":
            box = (v["x"] * width / 100, v["y"] * height / 100,
                   (v["x"] + v["width"]) * width / 100, (v["y"] + v["height"]) * height / 100)
        else:
            continue
        label = label or (v.get(kind) or [None])[0]
    return points, box, label


@app.get("/health")
def health():
    return jsonify(status="UP", model_class="SAM", model=SAM_MODEL, device=SAM_DEVICE)


@app.post("/setup")
def setup():
    return jsonify(model_version=MODEL_VERSION)


@app.post("/predict")
def predict():
    body = request.get_json(force=True)
    context = (body.get("params") or {}).get("context") or {}
    tasks = body.get("tasks") or []
    if not context.get("result") or not tasks:
        return jsonify(results=[])
    tag = polygon_tag(body.get("label_config") or "")
    if tag is None:
        log.warning("konfiguracja projektu nie ma <PolygonLabels> - nie ma gdzie zapisac obrysu")
        return jsonify(results=[])
    from_name, to_name, labels = tag

    task = tasks[0]
    path = image_path((task.get("data") or {}).get("image", ""))
    image = cv2.imread(path, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"nie da sie odczytac obrazu {path}")
    height, width = image.shape[:2]
    points, box, label = prompts(context, width, height)
    if not points and box is None:
        return jsonify(results=[])
    if label not in labels:
        label = labels[0]

    t = time.time()
    key = (path, os.path.getmtime(path))
    mask = sam.segment(image, key, points, box)  # ultralytics bierze numpy w BGR, jak cv2
    poly = mask_to_polygon(mask) if mask is not None else None
    log.info("zadanie %s: %d pkt, ramka=%s -> %s wierzcholkow w %.2fs", task.get("id"), len(points),
             box is not None, 0 if poly is None else len(poly), time.time() - t)
    if poly is None:
        return jsonify(results=[{"result": [], "score": 0.0, "model_version": MODEL_VERSION}])

    region = {
        "id": uuid.uuid4().hex[:10],
        "from_name": from_name,
        "to_name": to_name,
        "type": "polygonlabels",
        "original_width": width,
        "original_height": height,
        "image_rotation": 0,
        "value": {
            "points": [[float(x) * 100 / width, float(y) * 100 / height] for x, y in poly],
            "closed": True,
            "polygonlabels": [label],
        },
    }
    return jsonify(results=[{"result": [region], "score": 1.0, "model_version": MODEL_VERSION}])


@app.errorhandler(Exception)
def error(e):
    if isinstance(e, HTTPException):
        return e
    log.exception("blad zapytania")
    return jsonify(error=str(e)), 500


sam = Sam()
