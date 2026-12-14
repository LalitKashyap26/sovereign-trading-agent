import os
import pickle
from datetime import datetime
from typing import Dict, List, Tuple
import numpy as np
from sklearn.linear_model import SGDClassifier
from app.core.config import settings
from app.core.database import signals_col, learning_col, model_state_col

MODEL_PATH = os.path.join(settings.MODEL_DIR, "sovereign_sgd.pkl")
FEATURE_DIM = 6
BASELINE_VERSION = "sovereign-v4"
STALE_VERSIONS = {"sovereign-v1", "sovereign-v2", "sovereign-v3", "sovereign-v3054", "sovereign-v2440"}


class SovereignLearner:
    """Self-learning local classifier aligned with technical signs, regimes & strict WAIT filters."""

    def __init__(self) -> None:
        os.makedirs(settings.MODEL_DIR, exist_ok=True)
        self.version = BASELINE_VERSION
        self.model = self._load_or_init_local()
        self._mongo_synced = False

    def _default_classifier(self) -> SGDClassifier:
        clf = SGDClassifier(loss="log_loss", random_state=42)
        X_init = np.array([
            [1.2, 0.6, 0.5, 0.35, 0.8, 0.5],
            [0.8, 0.4, 0.3, 0.20, 0.5, 0.3],
            [0.5, 0.2, 0.15, 0.10, 0.3, 0.15],
            [-0.5, -0.2, -0.15, -0.10, -0.3, -0.15],
            [-0.8, -0.4, -0.3, -0.20, -0.5, -0.3],
            [-1.2, -0.6, -0.5, -0.35, -0.8, -0.5],
        ])
        y_init = np.array([1, 1, 1, 0, 0, 0])
        clf.partial_fit(X_init, y_init, classes=np.array([0, 1]))
        return clf

    def _reset_to_clean_baseline(self) -> SGDClassifier:
        clf = self._default_classifier()
        self.version = BASELINE_VERSION
        self._save_local(clf)
        return clf

    def _is_stale_version(self, ver: str) -> bool:
        if not ver or ver in STALE_VERSIONS:
            return True
        if ver.startswith("sovereign-v"):
            suffix = ver.replace("sovereign-v", "", 1)
            # Reset older timestamp-style v1000-v4999 states once so fresh v4 baseline runs cleanly
            if suffix.isdigit() and int(suffix) < 5000:
                return True
        return False

    def _load_or_init_local(self) -> SGDClassifier:
        if os.path.exists(MODEL_PATH):
            try:
                with open(MODEL_PATH, "rb") as f:
                    data = pickle.load(f)
                    clf = data.get("model")
                    ver = str(data.get("version", ""))
                    if (
                        clf is not None
                        and getattr(clf, "n_features_in_", FEATURE_DIM) == FEATURE_DIM
                        and not self._is_stale_version(ver)
                    ):
                        self.version = ver
                        return clf
            except Exception:
                pass

        return self._reset_to_clean_baseline()

    def _save_local(self, clf: SGDClassifier) -> None:
        with open(MODEL_PATH, "wb") as f:
            pickle.dump({"model": clf, "version": self.version}, f)

    async def sync_from_mongo_if_needed(self) -> None:
        """Restores clean/learned weights & version from MongoDB after cold starts/redeploys."""
        if self._mongo_synced:
            return
        self._mongo_synced = True
        try:
            doc = await model_state_col.find_one({"_id": "active_model"})
            if not doc:
                await self._save_mongo()
                return

            ver = str(doc.get("version", ""))
            if self._is_stale_version(ver):
                self.model = self._reset_to_clean_baseline()
                await self._save_mongo()
                return

            coef = doc.get("coef")
            intercept = doc.get("intercept")
            classes = doc.get("classes", [0, 1])
            if coef and intercept is not None and len(coef[0]) == FEATURE_DIM:
                clf = self._default_classifier()
                clf.classes_ = np.array(classes, dtype=int)
                clf.coef_ = np.array(coef, dtype=float)
                clf.intercept_ = np.array(intercept, dtype=float)
                self.model = clf
                self.version = ver
                self._save_local(self.model)
        except Exception:
            pass

    async def _save_mongo(self) -> None:
        try:
            await model_state_col.update_one(
                {"_id": "active_model"},
                {
                    "$set": {
                        "version": self.version,
                        "coef": self.model.coef_.tolist(),
                        "intercept": self.model.intercept_.tolist(),
                        "classes": self.model.classes_.tolist(),
                        "updated_at": datetime.utcnow().isoformat(),
                    }
                },
                upsert=True,
            )
        except Exception:
            pass

    def predict_signal_decision(
        self,
        features: List[float],
        confluence: float,
        has_full_candles: bool = True,
    ) -> Tuple[str, int]:
        """Returns ('BULLISH' | 'BEARISH' | 'NEUTRAL', confidence_pct) with strict WAIT filtering."""
        # Without full candle indicators (EMA/RSI/VWAP/Liquidity/DS), require stronger confluence
        min_req_confluence = 0.65 if has_full_candles else 0.90
        if abs(confluence) < min_req_confluence:
            return "NEUTRAL", int(max(50, min(64, round(52 + abs(confluence) * 10))))

        x = np.array([features[:FEATURE_DIM]], dtype=float)
        try:
            probs = self.model.predict_proba(x)[0]
            bull_prob = float(probs[1])
        except Exception:
            bull_prob = 0.5 + max(-0.35, min(0.35, confluence * 0.1))

        if confluence >= min_req_confluence:
            direction = "BULLISH"
            base_conf = max(bull_prob, 0.56)
            conf = int(max(60, min(95, round((base_conf + min(0.24, confluence * 0.05)) * 100))))
            return direction, conf

        direction = "BEARISH"
        bear_prob = max(1.0 - bull_prob, 0.56)
        conf = int(max(60, min(95, round((bear_prob + min(0.24, abs(confluence) * 0.05)) * 100))))
        return direction, conf

    def build_sovereign_reason(
        self,
        strategy: str,
        symbol: str,
        action: str,
        strike: str | None,
        direction: str,
        confidence: int,
        regime: str,
        confluence: float,
        immediate_sign: str,
        forward_sign: str,
        signs: List[str],
        headlines: List[str],
    ) -> str:
        target_label = strike if strike else symbol
        top_news = headlines[0] if headlines else "Net market feed monitored"

        if action == "WAIT":
            return (
                f"Agent ne {target_label} ({strategy}) par abhi WAIT ka decision liya hai kyunki "
                f"{regime} regime mein strong clear sign nahi bana (confluence {confluence:+.2f}). "
                f"Immediate sign: {immediate_sign} | Forward view: {forward_sign}. Net cue: {top_news}."
            )

        return (
            f"Agent ne {target_label} ({strategy}) par {action} ({direction}, {confidence}% confidence) "
            f"ka decision {regime} regime (confluence {confluence:+.2f}) ke signs dekhkar liya hai. "
            f"Turant sign: {immediate_sign} | Aage ka sign: {forward_sign}. Net cue: {top_news}."
        )

    async def learn_from_stored_signals(self) -> Dict:
        """Learns from stored signal features & real directional outcomes, persisting to disk & MongoDB."""
        await self.sync_from_mongo_if_needed()
        docs = await signals_col.find({}).to_list(length=500)
        if not docs:
            return {"trained_samples": 0, "version": self.version}

        X_batch: List[List[float]] = []
        y_batch: List[int] = []

        for d in docs:
            feats = d.get("features")
            if isinstance(feats, list) and len(feats) == FEATURE_DIM:
                row = [float(v) for v in feats]
            else:
                chg = float(d.get("change_pct", 0.0))
                row = [max(-2.0, min(2.0, chg)), 0.0, 0.0, 0.0, 0.0, 0.0]

            chg = float(d.get("change_pct", 0.0))
            action = str(d.get("action", "WAIT"))
            if action == "WAIT":
                continue

            if "PE" in action or action == "SELL":
                label = 1 if chg <= 0 else 0
            else:
                label = 1 if chg >= 0 else 0

            X_batch.append(row)
            y_batch.append(label)

        if not X_batch:
            return {"trained_samples": 0, "version": self.version}

        self.model.partial_fit(np.array(X_batch, dtype=float), np.array(y_batch, dtype=int))
        self.version = f"sovereign-v{int(datetime.utcnow().timestamp()) % 10000}"
        self._save_local(self.model)
        await self._save_mongo()

        report = {
            "timestamp": datetime.utcnow().isoformat(),
            "trained_samples": len(X_batch),
            "model_version": self.version,
            "weights": [round(float(w), 4) for w in self.model.coef_[0]],
        }
        await learning_col.insert_one(report)
        return {k: v for k, v in report.items() if k != "_id"}


sovereign_learner = SovereignLearner()
