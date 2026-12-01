# backend/app/model_engine/inference/lstm_runner.py

from pathlib import Path
from typing import Optional

import numpy as np
import torch
import torch.nn as nn

from app.core.logger import setup_logger

logger = setup_logger(__name__)


class PyTorchBiLSTM(nn.Module):
    def __init__(
        self,
        input_dim: int = 102,
        hidden_dim: int = 64,
        num_layers: int = 2,
        num_classes: int = 3,
    ):
        super().__init__()
        self.lstm = nn.LSTM(
            input_dim,
            hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=0.2,
            bidirectional=True,
        )
        self.fc = nn.Linear(hidden_dim * 2, num_classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.lstm(x)
        return self.fc(out[:, -1, :])


class LSTMRunner:
    def __init__(self):
        self.model_path = Path("D:/tradox/models/day_lstm.pt")
        self.model: Optional[PyTorchBiLSTM] = None
        self._load_model()

    def _load_model(self):
        if not self.model_path.exists():
            logger.debug(
                f"LSTM weights not found at {self.model_path} (Controlled fallback active)"
            )
            return
        try:
            m = PyTorchBiLSTM()
            m.load_state_dict(
                torch.load(self.model_path, map_location=torch.device("cpu"))
            )
            m.eval()
            self.model = m
            logger.info("PyTorch BiLSTM model loaded successfully")
        except Exception as e:
            logger.error(f"Failed to load PyTorch BiLSTM: {e}")
            self.model = None

    def predict(self, timeframe: str, seq_tensor: np.ndarray) -> Optional[dict]:
        if timeframe != "day" or self.model is None:
            return None
        try:
            with torch.no_grad():
                x = torch.tensor(seq_tensor, dtype=torch.float32)
                logits = self.model(x)
                probs = torch.softmax(logits, dim=-1)[0].numpy()
                return {
                    "down": float(probs[0]),
                    "sideways": float(probs[1]),
                    "up": float(probs[2]),
                    "engine": "PyTorch_LSTM",
                }
        except Exception as e:
            logger.error(f"LSTM inference failed: {e}")
            return None


lstm_runner = LSTMRunner()
