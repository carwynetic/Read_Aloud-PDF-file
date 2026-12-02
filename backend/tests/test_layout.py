import base64
import io
import unittest

from PIL import Image
from fastapi.testclient import TestClient

from backend.app import create_app


class FakeLayoutDetector:
    device = "cuda:0"
    is_loaded = True

    def detect_image(self, image: Image.Image):
        return [
            {
                "label": "title",
                "confidence": 0.96,
                "x": 0.1,
                "y": 0.05,
                "width": 0.8,
                "height": 0.06,
            },
            {
                "label": "plain text",
                "confidence": 0.94,
                "x": 0.08,
                "y": 0.15,
                "width": 0.4,
                "height": 0.5,
            },
            {
                "label": "figure",
                "confidence": 0.92,
                "x": 0.52,
                "y": 0.15,
                "width": 0.4,
                "height": 0.3,
            },
            {
                "label": "figure_caption",
                "confidence": 0.91,
                "x": 0.52,
                "y": 0.46,
                "width": 0.4,
                "height": 0.08,
            },
        ]


class DummyTTS:
    sample_rate = 48000
    backend_mode = "dummy"

    def list_voices(self):
        return {"presets": [], "cloned": []}


def _make_b64_png(w=100, h=140):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (255, 255, 255)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class TestLayoutAPI(unittest.TestCase):
    def test_detect_batch_returns_normalized_regions_and_caches(self):
        app = create_app(tts_engine=DummyTTS(), layout_detector=FakeLayoutDetector())
        client = TestClient(app)
        img_b64 = _make_b64_png()

        resp = client.post(
            "/api/layout/detect-batch",
            json={"pages": [{"pageNumber": 1, "imageBase64": img_b64}]},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data["pages"]), 1)
        regions = data["pages"][0]["regions"]
        self.assertEqual(len(regions), 4)
        self.assertEqual(regions[0]["label"], "title")
        self.assertEqual(regions[3]["label"], "figure_caption")
        self.assertFalse(data["pages"][0]["cached"])

        # Second call hits cache
        resp2 = client.post(
            "/api/layout/detect-batch",
            json={"pages": [{"pageNumber": 1, "imageBase64": img_b64}]},
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertTrue(resp2.json()["pages"][0]["cached"])


if __name__ == "__main__":
    unittest.main()
