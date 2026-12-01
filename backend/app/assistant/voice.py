import tempfile
from pathlib import Path

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class VoiceService:
    def __init__(self):
        cfg = load_yaml_config("assistant_config.yaml")["voice"]
        self.enabled = bool(cfg["enabled"])
        self.whisper_model_name = cfg["whisper_model"]
        self.whisper_device = cfg["whisper_device"]
        self.whisper_compute = cfg["whisper_compute"]
        self.lang = cfg.get("language")
        self.piper_dir = Path(cfg["piper_model_dir"])
        self.piper_voice = cfg["piper_voice"]
        self.sr = int(cfg["audio_sample_rate"])
        self._whisper = None
        self._piper_ready = False

    def _load_whisper(self):
        if self._whisper is not None:
            return self._whisper
        from faster_whisper import WhisperModel

        device = self.whisper_device
        if device == "auto":
            try:
                import torch

                device = "cuda" if torch.cuda.is_available() else "cpu"
            except Exception:
                device = "cpu"
        compute = self.whisper_compute if device == "cuda" else "int8"
        logger.info(f"Loading Whisper {self.whisper_model_name} on {device}/{compute}")
        self._whisper = WhisperModel(
            self.whisper_model_name, device=device, compute_type=compute
        )
        return self._whisper

    def transcribe(self, audio_bytes: bytes) -> dict:
        if not self.enabled:
            return {"error": "voice disabled"}
        model = self._load_whisper()
        cfg = load_yaml_config("assistant_config.yaml")["voice"]
        hint = cfg.get("vocabulary_hint", "")
        with tempfile.NamedTemporaryFile(suffix=".webm", delete=False) as f:
            f.write(audio_bytes)
            path = f.name
        try:
            segments, info = model.transcribe(
                path,
                language=self.lang,
                vad_filter=True,
                vad_parameters={"threshold": 0.5, "min_silence_duration_ms": 500},
                initial_prompt=hint or None,
                beam_size=5,
                condition_on_previous_text=False,  # prevents prompt bleed
                no_speech_threshold=0.6,  # skip silent segments
                compression_ratio_threshold=2.4,  # reject hallucinations
                log_prob_threshold=-1.0,
            )
            texts = []
            for s in segments:
                t = s.text.strip()
                if not t:
                    continue
                # Reject segments with high no_speech probability
                if getattr(s, "no_speech_prob", 0) > 0.7:
                    continue
                texts.append(t)
            text = " ".join(texts).strip()
            # Extra guard: if only vocab-hint words returned, drop it
            if text:
                hint_words = set(hint.lower().split())
                text_words = [w.strip(".,!?").lower() for w in text.split()]
                if text_words and all(w in hint_words for w in text_words):
                    text = ""  # pure hallucination
            return {
                "text": text,
                "language": info.language,
                "duration": round(info.duration, 2),
            }
        except Exception as e:
            logger.error(f"transcribe err: {e}")
            return {"error": str(e)}
        finally:
            try:
                Path(path).unlink(missing_ok=True)
            except Exception:
                pass

    def _ensure_piper_voice(self) -> Path:
        self.piper_dir.mkdir(parents=True, exist_ok=True)
        onnx = self.piper_dir / f"{self.piper_voice}.onnx"
        cfg = self.piper_dir / f"{self.piper_voice}.onnx.json"
        if onnx.exists() and cfg.exists():
            self._piper_ready = True
            return onnx
        # download from HF
        import httpx

        base = f"https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/{self.piper_voice}.onnx"
        cfg_url = base + ".json"
        try:
            logger.info(f"Downloading Piper voice {self.piper_voice}...")
            with httpx.Client(timeout=120, follow_redirects=True) as c:
                onnx.write_bytes(c.get(base).content)
                cfg.write_bytes(c.get(cfg_url).content)
            self._piper_ready = True
            logger.info("Piper voice downloaded")
        except Exception as e:
            logger.error(f"piper download err: {e}")
        return onnx

    def synthesize(self, text: str) -> bytes:
        if not self.enabled:
            return b""
        onnx = self._ensure_piper_voice()
        if not onnx.exists():
            return b""
        try:
            import io
            import wave

            from piper import PiperVoice

            voice = PiperVoice.load(str(onnx))
            buf = io.BytesIO()

            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(voice.config.sample_rate)
                # Dynamic dispatch avoids stub signature mismatch
                synth_fn = getattr(voice, "synthesize", None)
                if callable(synth_fn):
                    synth_fn(text, wf)
            return buf.getvalue()
        except Exception as e:
            logger.error(f"synthesize err: {e}")
            return b""


voice_service = VoiceService()
