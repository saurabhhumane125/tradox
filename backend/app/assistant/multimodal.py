import base64
import tempfile
from pathlib import Path

from app.assistant.ollama_client import ollama_client
from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class MultimodalService:
    """
    Image analysis via Qwen 2.5 VL (local Ollama vision model).
    PDF text extraction via pypdf.
    """

    def __init__(self):
        cfg = load_yaml_config("assistant_config.yaml")["assistant"]
        self.vision_model = cfg["vision_model"]
        self.max_pdf_chars = 20000

    # ── Image ──
    def analyze_image(self, image_bytes: bytes, user_prompt: str = "") -> dict:
        try:
            b64 = base64.b64encode(image_bytes).decode("utf-8")
            prompt = user_prompt or (
                "Analyze this image. If it's a stock chart, identify: "
                "symbol/stock name if visible, timeframe, trend direction (up/down/sideways), "
                "key support/resistance levels, chart patterns (head-shoulders, triangle, flag, etc.), "
                "and give a 2-line trading opinion. "
                "If it's news/text screenshot, extract the news headline, affected stocks, "
                "and sentiment (bullish/bearish/neutral). "
                "Be concise, 3-6 lines."
            )
            resp = ollama_client._client.chat(
                model=self.vision_model,
                messages=[{"role": "user", "content": prompt, "images": [b64]}],
                keep_alive=ollama_client.keep_alive,
                options={"temperature": 0.3, "num_predict": 512},
            )
            content = (resp.get("message") or {}).get("content", "")
            return {"analysis": content, "model": self.vision_model}
        except Exception as e:
            logger.error(f"image analysis err: {e}")
            return {"error": str(e)}

    # ── PDF ──
    def extract_pdf(self, pdf_bytes: bytes) -> dict:
        try:
            from pypdf import PdfReader

            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
                f.write(pdf_bytes)
                path = f.name
            try:
                reader = PdfReader(path)
                pages = []
                total_chars = 0
                for i, page in enumerate(reader.pages):
                    txt = page.extract_text() or ""
                    if txt:
                        pages.append({"page": i + 1, "text": txt[:3000]})
                        total_chars += len(txt)
                        if total_chars > self.max_pdf_chars:
                            break
                full = "\n\n".join(f"[Page {p['page']}]\n{p['text']}" for p in pages)
                return {
                    "pages_extracted": len(pages),
                    "total_pages": len(reader.pages),
                    "text": full[: self.max_pdf_chars],
                    "chars": len(full),
                }
            finally:
                try:
                    Path(path).unlink(missing_ok=True)
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"pdf extract err: {e}")
            return {"error": str(e)}

    def summarize_pdf(self, pdf_bytes: bytes, user_prompt: str = "") -> dict:
        extracted = self.extract_pdf(pdf_bytes)
        if "error" in extracted:
            return extracted
        text = extracted.get("text", "")
        if not text.strip():
            return {"error": "no extractable text in PDF"}

        prompt = user_prompt or (
            "You are analyzing a document for an Indian stock trader. "
            "Summarize concisely (5-8 bullets):\n"
            "1. Document type (research report, filing, news, other)\n"
            "2. Company/stocks discussed (NSE symbols if identifiable)\n"
            "3. Key financial numbers / targets / recommendations\n"
            "4. Bullish points\n"
            "5. Bearish/risk points\n"
            "6. Trading implication (bullish/bearish/neutral)\n"
            "Only use info from the document. Do not invent numbers.\n\n"
            "DOCUMENT:\n" + text
        )
        try:
            resp = ollama_client.chat(
                messages=[{"role": "user", "content": prompt}],
                model=ollama_client.default_model,
                stream=False,
            )

            # Robust response parsing (handles dict or ChatResponse object)
            summary = ""
            if isinstance(resp, dict):
                msg = resp.get("message")
                if isinstance(msg, dict):
                    summary = str(msg.get("content") or "")
                elif msg is not None:
                    summary = str(getattr(msg, "content", "") or "")
            elif resp is not None:
                msg_obj = getattr(resp, "message", None)
                if msg_obj is not None:
                    summary = str(getattr(msg_obj, "content", "") or "")
                else:
                    summary = str(getattr(resp, "content", "") or str(resp))

            return {
                "summary": summary,
                "pages": extracted["pages_extracted"],
                "chars": extracted["chars"],
            }
        except Exception as e:
            logger.error(f"pdf summarize err: {e}")
            return {"error": str(e), "raw_text_preview": text[:1000]}


multimodal_service = MultimodalService()
