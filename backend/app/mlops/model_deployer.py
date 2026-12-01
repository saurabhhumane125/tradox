import json
import shutil
from datetime import datetime
from pathlib import Path

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.model_engine.inference.model_loader import model_loader
from app.model_engine.registry.model_registry import model_registry
from app.monitoring.alert_manager import alert_manager

logger = setup_logger(__name__)


class ModelDeployer:
    """
    Atomic promotion of candidate model → active.
    Backs up current model. Only promotes if candidate beats current
    on directional_accuracy by min_improvement_pct.
    """

    def __init__(self):
        cfg = load_yaml_config("monitoring_config.yaml")["retrain"]
        self.require_improvement = bool(cfg["require_improvement"])
        self.min_improvement_pct = float(cfg["min_improvement_pct"])
        self.keep = int(cfg["keep_previous_versions"])
        self.models_dir = Path("D:/tradox/models")
        self.archive_dir = self.models_dir / "archive"
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self.registry_path = self.models_dir / "registry.json"

    def _archive_current(self, tf: str) -> None:
        entry = model_registry.get_timeframe_entry(tf)
        if not entry:
            return
        stamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        for key in ("classifier", "regressor", "features_file"):
            src = Path(entry.get(key, ""))
            if src.exists():
                dst = self.archive_dir / f"{tf}_{key}_{stamp}{src.suffix}"
                try:
                    shutil.copy2(src, dst)
                except Exception as e:
                    logger.warning(f"archive copy failed {src}: {e}")

    def _prune_archive(self, tf: str) -> None:
        files = sorted(self.archive_dir.glob(f"{tf}_classifier_*"), reverse=True)
        for old in files[self.keep :]:
            try:
                stamp = old.stem.split("_")[-1]
                for f in self.archive_dir.glob(f"{tf}_*{stamp}*"):
                    f.unlink(missing_ok=True)
            except Exception:
                pass

    def _is_better(self, new: dict, current: dict) -> tuple[bool, str]:
        if not self.require_improvement or not current:
            return True, "no_baseline"
        new_da = float(new.get("reg_metrics", {}).get("directional_accuracy", 0))
        measured = new.get("validation", {}).get("incumbent_directional_accuracy")
        if measured is None:
            return False, "incumbent_same_holdout_comparison_required"
        cur_da = float(measured)
        if cur_da <= 0:
            return True, "no_current_metric"
        improvement_pct = (new_da - cur_da) / cur_da * 100.0
        ok = improvement_pct >= self.min_improvement_pct
        return ok, f"new_da={new_da:.4f} cur_da={cur_da:.4f} imp={improvement_pct:.2f}%"

    def promote(self, tf: str, candidate: dict) -> dict:
        if not candidate.get("ok"):
            return {
                "tf": tf,
                "promoted": False,
                "reason": candidate.get("reason", "candidate_not_ok"),
            }

        current_entry = model_registry.get_timeframe_entry(tf) or {}
        validation = candidate.get("validation", {})
        if validation.get("method") != "purged_chronological_holdout_v1" or not validation.get("beats_baselines"):
            return {"tf": tf, "promoted": False, "reason": "purged_validation_baselines_not_passed"}
        ok, reason = self._is_better(candidate, current_entry)
        if not ok:
            return {"tf": tf, "promoted": False, "reason": reason}

        self._archive_current(tf)

        # Atomic swap: copy candidate to canonical paths
        c = candidate["candidate"]
        target_clf = self.models_dir / f"{tf}_classifier.pkl"
        target_reg = self.models_dir / f"{tf}_regressor.pkl"
        target_feats = self.models_dir / f"{tf}_features.json"

        try:
            shutil.copy2(c["classifier"], target_clf)
            shutil.copy2(c["regressor"], target_reg)
            shutil.copy2(c["features_file"], target_feats)
        except Exception as e:
            return {"tf": tf, "promoted": False, "reason": f"copy_failed:{e}"}

        # Update registry
        reg = {}
        if self.registry_path.exists():
            try:
                reg = json.loads(self.registry_path.read_text())
            except Exception:
                reg = {}
        reg.setdefault("timeframes", {})
        reg["timeframes"][tf] = {
            "classifier": str(target_clf),
            "regressor": str(target_reg),
            "features_file": str(target_feats),
            "clf_metrics": candidate["clf_metrics"],
            "reg_metrics": candidate["reg_metrics"],
            "trained_at": datetime.utcnow().isoformat(),
            "rows_trained_on": candidate["rows_trained_on"],
            "n_features": candidate["n_features"],
            "version": candidate["version"],
            "validation": validation,
        }
        reg["updated_at"] = datetime.utcnow().isoformat()
        self.registry_path.write_text(json.dumps(reg, indent=2))

        model_registry.reload()
        model_loader.clear_cache()
        model_loader.preload_all()

        self._prune_archive(tf)

        alert_manager.emit(
            "info",
            "retrain",
            f"Model promoted ({tf})",
            reason,
            dedupe_key=f"deploy:{tf}:{candidate['version']}",
            meta=candidate["reg_metrics"],
        )
        return {
            "tf": tf,
            "promoted": True,
            "reason": reason,
            "version": candidate["version"],
        }

    def rollback(self, tf: str) -> dict:
        files = sorted(self.archive_dir.glob(f"{tf}_classifier_*"), reverse=True)
        if not files:
            return {"tf": tf, "rolled_back": False, "reason": "no_archive"}
        stamp = files[0].stem.split("_")[-1]
        try:
            clf = next(self.archive_dir.glob(f"{tf}_classifier_{stamp}*"))
            reg = next(self.archive_dir.glob(f"{tf}_regressor_{stamp}*"))
            fts = next(self.archive_dir.glob(f"{tf}_features_file_{stamp}*"))
        except StopIteration:
            return {"tf": tf, "rolled_back": False, "reason": "incomplete_archive"}
        shutil.copy2(clf, self.models_dir / f"{tf}_classifier.pkl")
        shutil.copy2(reg, self.models_dir / f"{tf}_regressor.pkl")
        shutil.copy2(fts, self.models_dir / f"{tf}_features.json")
        model_registry.reload()
        model_loader.clear_cache()
        model_loader.preload_all()
        return {"tf": tf, "rolled_back": True, "stamp": stamp}


model_deployer = ModelDeployer()
