import os

os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

# CRITICAL: Import onnxruntime FIRST before any other C++ libraries (torch/sklearn)
try:
    import onnxruntime as ort

    ONNX_AVAILABLE = True
except Exception as _import_err:
    import logging

    logging.error(f"onnxruntime import failed: {_import_err}")
    ONNX_AVAILABLE = False

from pathlib import Path

import numpy as np

from app.core.logger import setup_logger

logger = setup_logger(__name__)


class ONNXRunner:
    """
    Executes exported PyTorch GRU/LSTM ONNX models locally.
    Auto-detects available ExecutionProviders (CPU vs CUDA).
    """

    def __init__(self):
        self.models_dir = Path("D:/tradox/models")
        self._sessions = {}

    def _get_session(self, timeframe: str):
        if not ONNX_AVAILABLE:
            logger.warning("ONNXRuntime package is not available.")
            return None

        if timeframe in self._sessions and self._sessions[timeframe] is not None:
            return self._sessions[timeframe]

        model_path = self.models_dir / f"{timeframe}_gru.onnx"
        if not model_path.exists():
            logger.warning(f"ONNX model file not found at: {model_path}")
            return None

        try:
            available = ort.get_available_providers()
            providers = [
                p
                for p in ["CUDAExecutionProvider", "CPUExecutionProvider"]
                if p in available
            ]
            if not providers:
                providers = ["CPUExecutionProvider"]

            session = ort.InferenceSession(str(model_path), providers=providers)
            self._sessions[timeframe] = session
            logger.info(
                f"ONNX GRU Session loaded for {timeframe}: {model_path} (providers={providers})"
            )
            return session
        except Exception as e:
            logger.error(f"Failed to load ONNX model {model_path}: {e}")
            return None

    def predict_sequence(
        self, timeframe: str, sequence_array: np.ndarray
    ) -> dict | None:
        session = self._get_session(timeframe)
        if session is None:
            return None

        try:
            input_name = session.get_inputs()[0].name
            output_name = session.get_outputs()[0].name

            raw_out = np.asarray(
                session.run(
                    [output_name],
                    {input_name: sequence_array.astype(np.float32)},
                )[0]
            )
            exp_out = np.exp(raw_out - np.max(raw_out, axis=1, keepdims=True))
            probs = exp_out / np.sum(exp_out, axis=1, keepdims=True)
            p = probs[0]

            return {
                "down": float(p[0]),
                "sideways": float(p[1]),
                "up": float(p[2]),
                "predicted_class": int(np.argmax(p)),
            }
        except Exception as e:
            logger.error(f"ONNX prediction failed for {timeframe}: {e}")
            return None


onnx_runner = ONNXRunner()
