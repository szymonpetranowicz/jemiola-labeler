#!/usr/bin/env python3
"""Eksport oznaczen z Label Studio do zbioru YOLO (tylko biblioteka standardowa).

Dwa formaty (--task):
  seg  obrysy -> YOLO-seg (klasa x1 y1 x2 y2 ...), ramki zamieniane na 4-katy;
       domyslny, gdy konfiguracja ma <PolygonLabels>
  det  ramki -> YOLO detect (klasa xc yc w h), z obrysow brana ramka otaczajaca
Z jednego oznaczenia obrysami mozna wiec zrobic oba zbiory.

Wbudowany eksport YOLO w Label Studio 1.23 gubi nazwy plikow i nie kopiuje
obrazow, gdy ustawiony jest LABEL_STUDIO_HOST (obrazy z Local Storage maja
wtedy pelne adresy, ktorych konwerter nie rozpoznaje). Ten skrypt czyta
eksport JSON i sam buduje zbior.

Zrodlo danych - jedno z dwoch:
  --url http://localhost:8080 --project 1   (token: --token albo zmienna LS_TOKEN;
                                              Personal Access Token z Account & Settings)
  --json eksport.json                       (Export -> JSON z interfejsu)

Wynik (--out, domyslnie export/<projekt>):
  images/{train,val}/  labels/{train,val}/  classes.txt  data.yaml

Podzial train/val wg GRUP, nie pojedynczych obrazow: grupa to pierwszy katalog
sciezki w files/ (np. files/aoi3/... -> aoi3). Sasiednie kafelki/zdjecia jednego
obszaru sa do siebie podobne, wiec losowy podzial zawyzylby wynik walidacji.
  --val aoi3,aoi7

Zasady:
  - bierzemy najnowsze nieanulowane oznaczenie zadania; zadania bez oznaczen
    i pominiete (skip) nie trafiaja do zbioru,
  - oznaczenie bez obiektow = obraz tla (pusty plik etykiet), YOLO go potrzebuje,
  - kolejnosc klas = kolejnosc <Label> w <PolygonLabels>/<RectangleLabels>,
  - narzedzia z smart="true" (punkty i ramki dla SAM) sa pomijane,
  - wybor "niepewne" przy obiekcie i "do konsultacji" przy zdjeciu sa liczone
    w raporcie; --skip-flagged pomija zdjecia "do konsultacji".
"""
import argparse
import json
import os
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))


def die(msg):
    print(f"BLAD: {msg}", file=sys.stderr)
    sys.exit(1)


class Api:
    def __init__(self, url, token):
        self.url = url.rstrip("/")
        self.access = self._access_token(token)

    def _request(self, path, data=None, auth=True):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = f"Bearer {self.access}"
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(self.url + path, data=body, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            die(f"{path}: HTTP {e.code} {e.read()[:300]!r}")

    def _access_token(self, token):
        raw = self._request("/api/token/refresh/", {"refresh": token}, auth=False)
        return json.loads(raw)["access"]

    def json(self, path):
        return json.loads(self._request(path))

    def download(self, path, dest):
        with open(dest, "wb") as f:
            f.write(self._request(path))


SHAPE_TAGS = ("PolygonLabels", "RectangleLabels")
FLAG_REGION = "niepewne"
FLAG_IMAGE = "do konsultacji"


def label_schema(label_config):
    """(klasy, nazwy narzedzi ksztaltu, czy sa obrysy) z konfiguracji projektu.

    Klasy w kolejnosci pierwszego wystapienia w <PolygonLabels>/<RectangleLabels>.
    Narzedzia smart="true" (podpowiedzi dla SAM) nie sa oznaczeniami.
    """
    root = ET.fromstring(label_config)
    names, tags, has_poly = [], set(), False
    for el in root.iter():
        if el.tag not in SHAPE_TAGS or el.get("smart", "").lower() == "true":
            continue
        tags.add(el.get("name"))
        has_poly |= el.tag == "PolygonLabels"
        for lab in el.iter("Label"):
            v = lab.get("value")
            if v and v not in names:
                names.append(v)
    if not names:
        die("konfiguracja projektu nie ma <PolygonLabels> ani <RectangleLabels> z etykietami")
    return names, tags, has_poly


def pick_annotation(task):
    anns = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
    if not anns:
        return None
    return max(anns, key=lambda a: a.get("updated_at") or a.get("created_at") or "")


def image_ref(task):
    """(rodzaj, sciezka) obrazu zadania: ('local', 'aoi1/img.jpg') albo ('upload', '/data/upload/...')."""
    data = task.get("data") or {}
    url = data.get("image")
    if not url:
        die(f"zadanie {task.get('id')} nie ma pola data.image")
    parsed = urllib.parse.urlparse(url)
    if parsed.path.endswith("/data/local-files/") or parsed.path == "/data/local-files":
        d = urllib.parse.parse_qs(parsed.query).get("d", [""])[0]
        return "local", d
    if "/data/upload/" in parsed.path:
        return "upload", parsed.path[parsed.path.index("/data/upload/"):]
    die(f"zadanie {task.get('id')}: nieobslugiwany adres obrazu {url}")


def safe_rel(rel):
    """Sciezka wzgledna bez wychodzenia poza katalog (.., absolutne)."""
    norm = os.path.normpath(rel.replace("\\", "/"))
    if norm.startswith("..") or os.path.isabs(norm):
        die(f"niebezpieczna sciezka obrazu: {rel}")
    return norm


def _clip01(v):
    return max(0.0, min(1.0, v / 100.0))


def _shape_points(r, task_id):
    """Wierzcholki ksztaltu w ulamkach obrazu (0..1) albo None, gdy zdegenerowany."""
    v = r["value"]
    if r["type"] == "rectanglelabels":
        if abs(v.get("rotation") or 0) > 0.01:
            die(f"zadanie {task_id}: obrocona ramka - YOLO tego nie obsluguje (canRotate=false w konfiguracji)")
        x0, y0 = _clip01(v["x"]), _clip01(v["y"])
        x1, y1 = _clip01(v["x"] + v["width"]), _clip01(v["y"] + v["height"])
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    else:
        pts = [(_clip01(p[0]), _clip01(p[1])) for p in v.get("points") or []]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    if len(pts) < 3 or max(xs) - min(xs) <= 0 or max(ys) - min(ys) <= 0:
        return None
    return pts


def to_yolo(result, classes, shape_tags, task, task_id):
    """Linie pliku etykiet YOLO i liczba pominietych zdegenerowanych ksztaltow."""
    lines, degenerate = [], 0
    for r in result:
        kind = r.get("type")
        if kind not in ("rectanglelabels", "polygonlabels") or r.get("from_name") not in shape_tags:
            continue
        for name in r["value"].get(kind, []):
            if name not in classes:
                die(f"zadanie {task_id}: etykieta '{name}' nie ma jej w konfiguracji projektu")
            pts = _shape_points(r, task_id)
            if pts is None:
                degenerate += 1
                continue
            c = classes.index(name)
            if task == "seg":
                lines.append(f"{c} " + " ".join(f"{x:.6f} {y:.6f}" for x, y in pts))
            else:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                w, h = max(xs) - min(xs), max(ys) - min(ys)
                lines.append(f"{c} {min(xs) + w / 2:.6f} {min(ys) + h / 2:.6f} {w:.6f} {h:.6f}")
    return lines, degenerate


def flags(result):
    """(liczba obiektow 'niepewne', czy zdjecie 'do konsultacji')."""
    uncertain, consult = 0, False
    for r in result:
        if r.get("type") != "choices":
            continue
        choices = r.get("value", {}).get("choices", [])
        uncertain += FLAG_REGION in choices
        consult |= FLAG_IMAGE in choices
    return uncertain, consult


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--project", type=int, help="ID projektu (z adresu /projects/<ID>)")
    src.add_argument("--json", help="plik eksportu JSON z Label Studio")
    ap.add_argument("--url", default="http://localhost:8080")
    ap.add_argument("--token", default=os.environ.get("LS_TOKEN"), help="Personal Access Token (lub zmienna LS_TOKEN)")
    ap.add_argument("--config", default=os.path.join(ROOT, "config", "labeling", "jemiola-polygon.xml"),
                    help="konfiguracja etykiet (tylko z --json)")
    ap.add_argument("--task", choices=("seg", "det"),
                    help="seg = obrysy (YOLO-seg), det = ramki; domyslnie seg, gdy konfiguracja ma obrysy")
    ap.add_argument("--skip-flagged", action="store_true", help="pomin zdjecia oznaczone 'do konsultacji'")
    ap.add_argument("--files", default=os.path.join(ROOT, "files"), help="katalog z obrazami (Local Storage)")
    ap.add_argument("--val", default="", help="grupy do walidacji, po przecinku (pierwszy katalog w files/)")
    ap.add_argument("--out", help="katalog wyniku (domyslnie export/<projekt>)")
    args = ap.parse_args()

    api = None
    if args.project is not None:
        if not args.token:
            die("podaj --token albo ustaw LS_TOKEN (Account & Settings -> Personal Access Token)")
        api = Api(args.url, args.token)
        project = api.json(f"/api/projects/{args.project}")
        classes, shape_tags, has_poly = label_schema(project["label_config"])
        tasks = api.json(f"/api/projects/{args.project}/export?exportType=JSON&download_all_tasks=false")
        name = f"projekt-{args.project}"
    else:
        with open(args.config, encoding="utf-8") as f:
            classes, shape_tags, has_poly = label_schema(f.read())
        with open(args.json, encoding="utf-8") as f:
            tasks = json.load(f)
        name = os.path.splitext(os.path.basename(args.json))[0]

    task_kind = args.task or ("seg" if has_poly else "det")
    out = os.path.abspath(args.out or os.path.join(ROOT, "export", f"{name}-{task_kind}"))
    if os.path.exists(out):
        die(f"{out} juz istnieje - podaj inny --out albo usun katalog")
    val_groups = {g.strip() for g in args.val.split(",") if g.strip()}
    for split in ("train", "val"):
        os.makedirs(os.path.join(out, "images", split))
        os.makedirs(os.path.join(out, "labels", split))

    stats = {"train": [0, 0, 0], "val": [0, 0, 0]}  # obrazy, tlo, obiekty
    groups_seen = set()
    skipped = flagged_skipped = uncertain_total = degenerate_total = 0
    consult_tasks = []
    for task in tasks:
        ann = pick_annotation(task)
        if ann is None:
            skipped += 1
            continue
        result = ann.get("result") or []
        uncertain, consult = flags(result)
        if consult:
            consult_tasks.append(task["id"])
            if args.skip_flagged:
                flagged_skipped += 1
                continue
        uncertain_total += uncertain
        kind, ref = image_ref(task)
        rel = safe_rel(ref if kind == "local" else ref.split("/data/upload/", 1)[1])
        group = rel.split(os.sep)[0] if os.sep in rel else ""
        groups_seen.add(group)
        split = "val" if group in val_groups else "train"
        base = rel.replace(os.sep, "__")  # files/aoi1/img.jpg -> aoi1__img.jpg (bez kolizji nazw)
        img_dest = os.path.join(out, "images", split, base)
        if kind == "local":
            src_path = os.path.join(args.files, rel)
            if not os.path.isfile(src_path):
                die(f"brak pliku {src_path} (zadanie {task['id']}) - zly --files?")
            shutil.copy2(src_path, img_dest)
        else:
            if api is None:
                die(f"zadanie {task['id']}: obraz wgrany przez przegladarke - uzyj --project zamiast --json")
            api.download(ref, img_dest)
        lines, degenerate = to_yolo(result, classes, shape_tags, task_kind, task["id"])
        degenerate_total += degenerate
        with open(os.path.join(out, "labels", split, os.path.splitext(base)[0] + ".txt"), "w") as f:
            f.write("\n".join(lines) + ("\n" if lines else ""))
        s = stats[split]
        s[0] += 1
        s[1] += 0 if lines else 1
        s[2] += len(lines)

    with open(os.path.join(out, "classes.txt"), "w") as f:
        f.write("\n".join(classes) + "\n")
    with open(os.path.join(out, "data.yaml"), "w") as f:
        f.write(f"path: {out}\ntrain: images/train\nval: images/val\nnames:\n")
        f.writelines(f"  {i}: {c}\n" for i, c in enumerate(classes))

    missing = val_groups - groups_seen
    print(f"Wynik: {out}  (format: {'YOLO-seg, obrysy' if task_kind == 'seg' else 'YOLO detect, ramki'})")
    print(f"Klasy: {', '.join(f'{i}={c}' for i, c in enumerate(classes))}")
    for split, (n, bg, objs) in stats.items():
        print(f"  {split:5s}: {n} obrazow (w tym tla: {bg}), obiektow: {objs}")
    print(f"  bez oznaczen / pominiete: {skipped}")
    print(f"  obiekty '{FLAG_REGION}': {uncertain_total}")
    if consult_tasks:
        ids = ", ".join(map(str, consult_tasks[:20])) + (" ..." if len(consult_tasks) > 20 else "")
        what = "pominiete (--skip-flagged)" if args.skip_flagged else "w zbiorze"
        print(f"  zdjecia '{FLAG_IMAGE}': {len(consult_tasks)}, {what}; zadania: {ids}")
    if degenerate_total:
        print(f"UWAGA: pominieto {degenerate_total} zdegenerowanych ksztaltow (<3 punkty albo zerowy rozmiar)", file=sys.stderr)
    print(f"  grupy: {', '.join(sorted(g or '(katalog glowny)' for g in groups_seen))}")
    if missing:
        print(f"UWAGA: grup z --val nie ma w danych: {', '.join(sorted(missing))}", file=sys.stderr)
    if not val_groups:
        print("UWAGA: brak --val - wszystko trafilo do train", file=sys.stderr)


if __name__ == "__main__":
    main()
