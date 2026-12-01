import ollama

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class OllamaClient:
    def __init__(self):
        cfg = load_yaml_config("assistant_config.yaml")["assistant"]
        self.host = cfg["ollama_host"]
        self.default_model = cfg["default_model"]
        self.fast_model = cfg["fast_model"]
        self.embed_model = cfg["embed_model"]
        self.temperature = float(cfg["temperature"])
        self.max_tokens = int(cfg["max_tokens"])
        self.timeout = int(cfg["timeout_seconds"])
        self.keep_alive = cfg["keep_alive"]
        self._client = ollama.Client(host=self.host, timeout=self.timeout)

    def chat(
        self,
        messages: list[dict],
        model: str | None = None,
        tools: list[dict] | None = None,
        stream: bool = False,
    ):
        model = str(model or self.default_model)

        try:
            return self._client.chat(
                model=model,
                messages=messages,
                tools=tools,
                stream=stream,
                keep_alive=self.keep_alive,
                options={
                    "temperature": self.temperature,
                    "num_predict": self.max_tokens,
                },
            )
        except Exception as e:
            logger.error(f"Ollama chat failed: {e}")
            raise

    def embed(self, text: str) -> list[float]:
        try:
            r = self._client.embeddings(model=self.embed_model, prompt=text)
            return r.get("embedding") or []
        except Exception as e:
            logger.error(f"Ollama embed failed: {e}")
            return []

    def health(self) -> dict:
        try:
            models = self._client.list()
            return {
                "ok": True,
                "models": [m.get("model") for m in models.get("models", [])],
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}


ollama_client = OllamaClient()
