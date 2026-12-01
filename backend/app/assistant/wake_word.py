import time

import numpy as np

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class WakeWordDetector:
    """
    Uses openWakeWord (pretrained "hey jarvis" model as proxy for "hey tradox").
    Receives raw PCM audio chunks from browser WebSocket, returns detection events.
    """

    def __init__(self):
        cfg = load_yaml_config("assistant_config.yaml")["wake_word"]
        self.enabled = bool(cfg["enabled"])
        self.model_name = cfg["model"]
        self.threshold = float(cfg["threshold"])
        self.cooldown = float(cfg["cooldown_seconds"])
        self.sample_rate = int(cfg["sample_rate"])
        self._model = None
        self._last_trigger = 0.0

    def _load(self):
        if self._model is not None:
            return self._model
        try:
            from openwakeword.model import Model

            self._model = Model(
                wakeword_models=[self.model_name], inference_framework="onnx"
            )
            logger.info(f"WakeWord loaded: {self.model_name}")
        except Exception as e:
            logger.error(f"WakeWord load failed: {e}")
            self._model = None
        return self._model

    def process_frame(self, pcm_int16: np.ndarray) -> dict:
        """
        pcm_int16: 16-bit PCM mono @ 16kHz, ~80ms frames (1280 samples).
        Returns {triggered: bool, score: float}.
        """
        if not self.enabled:
            return {"triggered": False, "score": 0.0}
        m = self._load()
        if m is None:
            return {"triggered": False, "score": 0.0, "error": "model not loaded"}
        try:
            preds = m.predict(pcm_int16)
            # Handle tuple (predictions, features) or direct dict return
            pred_dict = preds[0] if isinstance(preds, tuple) else preds
            score = 0.0
            if isinstance(pred_dict, dict):
                score = float(pred_dict.get(self.model_name, 0.0))

            now = time.time()
            if score >= self.threshold and (now - self._last_trigger) >= self.cooldown:
                self._last_trigger = now
                return {"triggered": True, "score": round(score, 3)}
            return {"triggered": False, "score": round(score, 3)}
        except Exception as e:
            logger.debug(f"wake process err: {e}")
            return {"triggered": False, "score": 0.0}

    def reset(self):
        self._last_trigger = 0.0


wake_word_detector = WakeWordDetector()
