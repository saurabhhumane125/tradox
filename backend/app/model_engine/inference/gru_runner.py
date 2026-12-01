from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

from app.core.logger import setup_logger

logger = setup_logger(__name__)

try:
    import onnxruntime as ort

    ONNX_OK = True
except Exception:
    ONNX_OK = False


class BiGRUAttention(nn.Module):
    def __init__(
        self, input_dim: int = 102, hidden_dim: int = 128, num_classes: int = 3
    ):
        super().__init__()
        self.gru = nn.GRU(
            input_dim,
            hidden_dim,
            num_layers=2,
            batch_first=True,
            bidirectional=True,
            dropout=0.2,
        )
        self.attention = nn.Linear(hidden_dim * 2, 1)
        self.fc = nn.Sequential(
            nn.Linear(hidden_dim * 2, 64),
            nn.ReLU(),
            nn.Dropout(0.2),
            nn.Linear(64, num_classes),
        )

    def forward(self, x):
        gru_out, _ = self.gru(x)
        weights = torch.softmax(self.attention(gru_out), dim=1)
        context = torch.sum(weights * gru_out, dim=1)
        return self.fc(context)


class GRURunner:
    """
    Dual Inference Engine:
    Attempts ONNX Runtime -> Auto-falls back to Native PyTorch (torch)
    """

    def __init__(self):
        self.models_dir = Path("D:/tradox/models")
        self._onnx_sessions = {}
        self._torch_models = {}

    def _get_onnx_session(self, tf: str):
        if not ONNX_OK or tf in self._onnx_sessions:
            return self._onnx_sessions.get(tf)

        path = self.models_dir / f"{tf}_gru.onnx"
        if not path.exists():
            return None

        try:
            session = ort.InferenceSession(
                str(path), providers=["CPUExecutionProvider"]
            )
            self._onnx_sessions[tf] = session
            logger.info(f"ONNX GRU Session loaded [{tf}]")
            return session
        except Exception as e:
            logger.debug(f"ONNX session init skipped [{tf}]: {e}")
            self._onnx_sessions[tf] = None
            return None

    def _get_torch_model(self, tf: str, input_dim: int = 102):
        if tf in self._torch_models:
            return self._torch_models[tf]

        pt_path = self.models_dir / f"{tf}_gru.pt"
        if not pt_path.exists():
            return None

        try:
            model = BiGRUAttention(input_dim=input_dim)
            state_dict = torch.load(pt_path, map_location="cpu")
            model.load_state_dict(state_dict)
            model.eval()
            self._torch_models[tf] = model
            logger.info(f"Native PyTorch GRU loaded [{tf}]")
            return model
        except Exception as e:
            logger.error(f"Failed to load PyTorch GRU weights [{tf}]: {e}")
            return None

    def predict(self, tf: str, seq_tensor: np.ndarray) -> dict | None:
        # 1. Try ONNX Runtime
        session = self._get_onnx_session(tf)
        if session is not None:
            try:
                inp_name = session.get_inputs()[0].name
                out_name = session.get_outputs()[0].name
                raw_out = np.asarray(
                    session.run([out_name], {inp_name: seq_tensor.astype(np.float32)})[
                        0
                    ]
                )
                exp_out = np.exp(raw_out - np.max(raw_out, axis=1, keepdims=True))
                probs = (exp_out / np.sum(exp_out, axis=1, keepdims=True))[0]
                return {
                    "down": float(probs[0]),
                    "sideways": float(probs[1]),
                    "up": float(probs[2]),
                    "engine": "ONNX",
                }
            except Exception as e:
                logger.debug(f"ONNX execution fallback -> PyTorch: {e}")

        # 2. Native PyTorch Fallback
        pt_model = self._get_torch_model(tf, input_dim=seq_tensor.shape[2])
        if pt_model is not None:
            try:
                with torch.no_grad():
                    t_in = torch.from_numpy(seq_tensor.astype(np.float32))
                    logits = pt_model(t_in)
                    probs = torch.softmax(logits, dim=-1)[0].tolist()
                    return {
                        "down": float(probs[0]),
                        "sideways": float(probs[1]),
                        "up": float(probs[2]),
                        "engine": "PyTorch",
                    }
            except Exception as e:
                logger.error(f"PyTorch prediction failed: {e}")

        return None


gru_runner = GRURunner()
