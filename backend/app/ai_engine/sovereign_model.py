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


class SovereignLearner:
    """Self-learning local classifier persisted both locally (.pkl) and in MongoDB."""

    def __init__(self) -> None:
        os.makedirs(settings.MODEL_DIR, exist_ok=True)
        self.version = "sovereign-v1"
        self.model = self._load_or_init_local()
        self._mongo_synced = False

    def _default_classifier(self) -> SGDClassifier:
        clf = SGDClassifier(loss="log_loss", random_state=42)
        X_init = np.array([
            [0.8, 0.5, 0.4, 0.3, 0.6, 0.3],
            [-0.7, -0.4, -0.4, -0.3, -0.6, -0.3],
            [0.5, 0.2, 0.2, 0.2, 0.4, 0.2],
            [-0.5, -0.2, -0.2, -0.2, -0.4, -0.2],
            [1.1, 0.7, 0.6, 0.4, 0.8, 0.5],
            [-1.1, -0.7, -0.6, -0.4, -0.8, -0.5],
        ])
        y_init = np.array([1, 0, 1, 0, 1, 0])
        clf.partial_fit(X_init, y_init, classes=np.array([0, 1]))
        return clf

    def _load_or_init_local(self) -> SGDClassifier:
        if os.path.exists(MODEL_PATH):
            try:
                with open(MODEL_PATH, "rb") as f:
                    data = pickle.load(f)
                    clf = data.get("model")
                    if clf is not None and getattr(clf, "n_features_in_", FEATURE_DIM) == FEATURE_DIM:
                        self.version = data.get("version", "sovereign-v1")
                        return clf
            except Exception:
                pass

        clf = self._default_classifier()
        self._save_local(clf)
        return clf

    def _save_local(self, clf: SGDClassifier) -> None:
        with open(MODEL_PATH, "wb") as f:
            pickle.dump({"model": clf, "version": self.version}, f)

    async def sync_from_mongo_if_needed(self) -> None:
        """Restores learned weights & version from MongoDB after cold starts/redeploys."""
        if self._mongo_synced:
            return
        self._mongo_synced = True
        try:
            doc = await model_state_col.find_one({"_id": "active_model"})
            if not doc:
                return
            coef = doc.get("coef")
            intercept = doc.get("intercept")
            classes = doc.get("classes", [0, 1])
            ver = doc.get("version")
            if coef and intercept is not None:
                clf = self._default_classifier()
                clf.classes_ = np.array(classes, dtype=int)
                clf.coef_ = np.array(coef, dtype=float)
                clf.intercept_ = np.array(intercept, dtype=float)
                self.model = clf
                if ver:
                    self.version = str(ver)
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
        self, features: List[float], confluence: float
    ) -> Tuple[str, int]:
        """Returns ('BULLISH' | 'BEARISH' | 'NEUTRAL', confidence_pct)."""
        x = np.array([features[:FEATURE_DIM]], dtype=float)
        try:
            probs = self.model.predict_proba(x)[0]
            bull_prob = float(probs[1])
        except Exception:
            bull_prob = 0.5 + max(-0.35, min(0.35, confluence * 0.1))

        if abs(confluence) < 0.85 and 0.38 <= bull_prob <= 0.62:
            return "NEUTRAL", int(max(50, min(65, round(50 + abs(confluence) * 8))))

        direction = "BULLISH" if (bull_prob + confluence * 0.08) >= 0.5 else "BEARISH"
        raw_conf = bull_prob if direction == "BULLISH" else (1.0 - bull_prob)
        sign_boost = min(0.18, abs(confluence) * 0.04)
        confidence = int(max(55, min(96, round((raw_conf + sign_boost) * 100))))
        return direction, confidence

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
        signs: List[str],
        headlines: List[str],
    ) -> str:
        target_label = strike if strike else symbol
        top_news = headlines[0] if headlines else "Net market feed monitored"
        sign_summary = " | ".join(signs[1:3]) if len(signs) >= 3 else ", ".join(signs)

        if action == "WAIT":
            return (
                f"Agent ne {target_label} ({strategy}) par abhi WAIT ka decision liya hai kyunki "
                f"market regime {regime} mein clear directional sign (confluence {confluence:+.2f}) nahi bana. "
                f"Signs: {sign_summary}. Net cue: {top_news}."
            )

        return (
            f"Agent ne {target_label} ({strategy}) par {action} ({direction}, {confidence}% confidence) "
            f"ka decision {regime} regime aur confluence ({confluence:+.2f}) ke signs dekhkar liya hai. "
            f"Key signs: {sign_summary}. Net cue: {top_news}."
        )

    async def learn_from_stored_signals(self) -> Dict:
        """Learns from stored signal features & outcomes, then persists to disk and MongoDB."""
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
            if "PE" in action or action == "SELL":
                label = 1 if chg < 0 else 0
            else:
                label = 1 if chg >= 0 else 0

            X_batch.append(row)
            y_batch.append(label)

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
