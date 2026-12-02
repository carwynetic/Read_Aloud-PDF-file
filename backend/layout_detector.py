"""AI Document Layout Detection using DocLayout-YOLO-DocStructBench on GPU/CPU."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image


class DocLayoutDetector:
    """Thread-safe wrapper around DocLayout-YOLO (DocStructBench 10-class model)."""

    REPO_ID = "juliozhao/DocLayout-YOLO-DocStructBench"
    FILENAME = "doclayout_yolo_docstructbench_imgsz1024.pt"

    def __init__(self, conf: float = 0.24, imgsz: int = 1024):
        self.conf = conf
        self.imgsz = imgsz
        self._model: Any = None
        self._lock = threading.Lock()
        self.device = self._detect_device()

    @staticmethod
    def _detect_device() -> str:
        if os.environ.get("VIENEU_FORCE_CPU", "0") == "1":
            return "cpu"
        try:
            import torch

            if torch.cuda.is_available():
                return "cuda:0"
        except Exception:
            pass
        return "cpu"

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    @classmethod
    def _has_local_cache(cls) -> bool:
        hf_hub = Path.home() / ".cache" / "huggingface" / "hub"
        return (hf_hub / "models--juliozhao--DocLayout-YOLO-DocStructBench").exists()

    def _get_model(self):
        with self._lock:
            if self._model is None:
                from huggingface_hub import hf_hub_download
                from doclayout_yolo import YOLOv10

                t0 = time.perf_counter()
                prev_offline = os.environ.get("HF_HUB_OFFLINE")
                used_offline = False
                if prev_offline is None and self._has_local_cache():
                    os.environ["HF_HUB_OFFLINE"] = "1"
                    used_offline = True
                try:
                    weights_path = hf_hub_download(
                        repo_id=self.REPO_ID,
                        filename=self.FILENAME,
                        local_files_only=used_offline,
                    )
                except Exception:
                    if used_offline:
                        os.environ.pop("HF_HUB_OFFLINE", None)
                        weights_path = hf_hub_download(repo_id=self.REPO_ID, filename=self.FILENAME)
                    else:
                        raise
                finally:
                    if used_offline:
                        if prev_offline is None:
                            os.environ.pop("HF_HUB_OFFLINE", None)
                        else:
                            os.environ["HF_HUB_OFFLINE"] = prev_offline

                self._model = YOLOv10(weights_path)
                print(
                    f"[DocLayout-YOLO] Loaded DocStructBench on {self.device} in {time.perf_counter() - t0:.2f}s."
                )
            return self._model

    def detect_image(self, image: Image.Image) -> List[Dict[str, Any]]:
        """Detect layout regions on a PIL image and return normalized (0..1) boxes."""
        rgb = image.convert("RGB")
        w, h = rgb.size
        if w <= 0 or h <= 0:
            return []

        model = self._get_model()
        with self._lock:
            results = model.predict(
                rgb,
                imgsz=self.imgsz,
                conf=self.conf,
                device=self.device,
                verbose=False,
            )

        if not results:
            return []

        det = results[0]
        names = getattr(det, "names", None) or getattr(model, "names", {})
        boxes = getattr(det, "boxes", None)
        if boxes is None or len(boxes) == 0:
            return []

        xyxy_list = boxes.xyxy.tolist()
        conf_list = boxes.conf.tolist()
        cls_list = boxes.cls.tolist()

        regions: List[Dict[str, Any]] = []
        for coords, score, cls_id in zip(xyxy_list, conf_list, cls_list):
            x1, y1, x2, y2 = coords
            nx1 = max(0.0, min(1.0, float(x1) / w))
            ny1 = max(0.0, min(1.0, float(y1) / h))
            nx2 = max(0.0, min(1.0, float(x2) / w))
            ny2 = max(0.0, min(1.0, float(y2) / h))
            if nx2 <= nx1 or ny2 <= ny1:
                continue
            label = str(names.get(int(cls_id), f"class_{int(cls_id)}"))
            regions.append(
                {
                    "label": label,
                    "confidence": round(float(score), 4),
                    "x": round(nx1, 5),
                    "y": round(ny1, 5),
                    "width": round(nx2 - nx1, 5),
                    "height": round(ny2 - ny1, 5),
                }
            )
        return regions
