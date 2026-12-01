from typing import Any

from app.core.logger import setup_logger

logger = setup_logger(__name__)

try:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    TRANSFORMERS_AVAILABLE = True
except ImportError:
    TRANSFORMERS_AVAILABLE = False


class LocalSentimentAnalyzer:
    def __init__(self, model_name: str = "ProsusAI/finbert"):
        self.model_name = model_name
        self.tokenizer: Any = None
        self.model: Any = None
        self._loaded = False

    def _load(self):
        if self._loaded or not TRANSFORMERS_AVAILABLE:
            return
        try:
            self.tokenizer = AutoTokenizer.from_pretrained(self.model_name)
            self.model = AutoModelForSequenceClassification.from_pretrained(
                self.model_name
            )
            self.model.eval()
            self._loaded = True
            logger.info(f"FinBERT loaded: {self.model_name}")
        except Exception as e:
            logger.error(f"Failed to load FinBERT: {e}")

    def analyze(self, text: str) -> dict:
        if not text or not text.strip():
            return {
                "sentiment": "neutral",
                "label": "neutral",
                "score": 0.0,
                "confidence": 0.0,
            }

        self._load()
        if not self._loaded:
            return {
                "sentiment": "neutral",
                "label": "neutral",
                "score": 0.0,
                "confidence": 0.0,
            }

        try:
            inputs = self.tokenizer(
                text, return_tensors="pt", truncation=True, max_length=512, padding=True
            )
            with torch.no_grad():
                outputs = self.model(**inputs)  # type: ignore
                probs = torch.softmax(outputs.logits, dim=-1)[0]

            pos_prob = float(probs[0].item())
            neg_prob = float(probs[1].item())
            neu_prob = float(probs[2].item())

            sentiment_score = pos_prob - neg_prob
            sentiment = (
                "positive"
                if sentiment_score > 0.1
                else ("negative" if sentiment_score < -0.1 else "neutral")
            )
            confidence = max(pos_prob, neg_prob, neu_prob)

            return {
                "sentiment": sentiment,
                "label": sentiment,
                "score": round(sentiment_score, 4),
                "confidence": round(confidence, 4),
            }
        except Exception as e:
            logger.warning(f"FinBERT inference skipped: {e}")
            return {
                "sentiment": "neutral",
                "label": "neutral",
                "score": 0.0,
                "confidence": 0.0,
            }


local_sentiment = LocalSentimentAnalyzer()
local_sentiment_analyzer = local_sentiment
