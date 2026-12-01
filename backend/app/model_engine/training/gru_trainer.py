import os
import sys
from pathlib import Path

# Add backend directory to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, TensorDataset

from app.core.logger import setup_logger
from app.model_engine.utils.purged_validation import purged_holdout_indices

logger = setup_logger(__name__)


class BiGRUAttention(nn.Module):
    def __init__(self, input_dim: int, hidden_dim: int = 128, num_classes: int = 3):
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


def train_and_export_gru(tf: str = "day", epochs: int = 10) -> str | None:
    npz_path = f"D:/tradox/models/datasets/sequences/{tf}_sequence.npz"
    if not os.path.exists(npz_path):
        logger.error(f"Sequence dataset not found: {npz_path}")
        return None

    data = np.load(npz_path)
    X, y_cls = data["X"], data["y_cls"]
    n_samples, seq_len, n_features = X.shape

    if "timestamps" not in data or "label_end_timestamps" not in data:
        raise ValueError("Rebuild sequence dataset: chronological label maturity metadata missing")
    train_idx, val_idx = purged_holdout_indices(data["timestamps"], data["label_end_timestamps"])
    X_train, X_val = (
        torch.tensor(X[train_idx], dtype=torch.float32),
        torch.tensor(X[val_idx], dtype=torch.float32),
    )
    y_train, y_val = (
        torch.tensor(y_cls[train_idx], dtype=torch.long),
        torch.tensor(y_cls[val_idx], dtype=torch.long),
    )

    train_loader = DataLoader(
        TensorDataset(X_train, y_train), batch_size=128, shuffle=True
    )
    val_loader = DataLoader(TensorDataset(X_val, y_val), batch_size=128, shuffle=False)

    model = BiGRUAttention(input_dim=n_features)
    criterion = nn.CrossEntropyLoss()
    optimizer = optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)

    logger.info(
        f"Training GRU [{tf}] on {n_samples} samples ({n_features} features)..."
    )

    for ep in range(epochs):
        model.train()
        for bx, by in train_loader:
            optimizer.zero_grad()
            out = model(bx)
            loss = criterion(out, by)
            loss.backward()
            optimizer.step()

        model.eval()
        correct, total = 0, 0
        with torch.no_grad():
            for bx, by in val_loader:
                preds = torch.argmax(model(bx), dim=1)
                correct += (preds == by).sum().item()
                total += by.size(0)

        acc = correct / total if total > 0 else 0
        logger.info(f"Epoch {ep + 1:02d}/{epochs} | Val Acc: {acc:.4f}")

    # Export ONNX
    model.eval()
    dummy_input = torch.randn(1, seq_len, n_features, dtype=torch.float32)
    onnx_path = f"D:/tradox/models/{tf}_gru.onnx"

    torch.onnx.export(
        model,
        dummy_input,
        onnx_path,
        input_names=["input"],
        output_names=["output"],
        dynamic_axes={"input": {0: "batch_size"}, "output": {0: "batch_size"}},
        opset_version=14,
    )

    logger.info(f"Exported GRU ONNX model -> {onnx_path}")
    return onnx_path


if __name__ == "__main__":
    train_and_export_gru("day")
