import os
import pickle
from datetime import datetime
from typing import Dict, List, Tuple
import numpy as np
from sklearn.linear_model import SGDClassifier
from app.core.config import settings
from app.core.database import signals_col, learning_col

MODEL_PATH = os.path.join(settings.MODEL_DIR, "sovereign_sgd.pkl")


class SovereignLearner:
    """Self-contained local model (no external APIs) that learns online from market & net features."""

    def __init__(self) -> None:
        os.makedirs(settings.MODEL_DIR, exist_ok=True)
        self.version = "sovereign-v1"
        self.model = self._load_or_init()

    def _load_or_init(self) -> SGDClassifier:
        if os.path.exists(MODEL_PATH):
            try:
                with open(MODEL_PATH, "rb") as f:
                    data = pickle.load(f)
                    self.version = data.get("version", "sovereign-v1")
                    return data["model"]
            except Exception:
                pass

        clf = SGDClassifier(loss="log_loss", random_state=42)
        X_init = np.array([
            [0.8, 0.5, 0.6],
            [-0.7, -0.4, 0.7],
            [0.4, 0.2, 0.3],
            [-0.5, -0.2, 0.4],
            [0.9, 0.7, 0.8],
            [-0.8, -0.6, 0.8],
        ])
        y_init = np.array([1, 0, 1, 0, 1, 0])
        clf.partial_fit(X_init, y_init, classes=np.array([0, 1]))
        self._save(clf)
        return clf

    def _save(self, clf: SGDClassifier) -> None:
        with open(MODEL_PATH, "wb") as f:
            pickle.dump({"model": clf, "version": self.version}, f)

    def predict_direction_and_confidence(
        self, momentum_pct: float, sentiment: float, vol_intensity: float
    ) -> Tuple[str, int]:
        x = np.array([[
            max(-2.0, min(2.0, momentum_pct)),
            max(-1.0, min(1.0, sentiment)),
            max(0.0, min(1.5, vol_intensity)),
        ]])
        try:
            probs = self.model.predict_proba(x)[0]
            bull_prob = float(probs[1])
        except Exception:
            bull_prob = 0.5 + (0.25 if momentum_pct + sentiment >= 0 else -0.25)

        direction = "BULLISH" if bull_prob >= 0.5 else "BEARISH"
        raw_conf = bull_prob if direction == "BULLISH" else (1.0 - bull_prob)
        confidence = int(max(55, min(95, round(raw_conf * 100))))
        return direction, confidence

    def build_sovereign_reason(
        self,
        strategy: str,
        symbol: str,
        action: str,
        strike: str | None,
        direction: str,
        confidence: int,
        sentiment: float,
        factors: List[str],
        headlines: List[str],
    ) -> str:
        target_label = strike if strike else symbol
        sent_label = (
            "Positive" if sentiment > 0.1 else ("Negative" if sentiment < -0.1 else "Neutral")
        )
        top_news = headlines[0] if headlines else "Net market feed monitored"
        weights = getattr(self.model, "coef_", np.array([[1.0, 0.5, 0.2]]))[0]
        w_info = f"Learned weights [Mom:{weights[0]:.2f}, NetSent:{weights[1]:.2f}]"

        return (
            f"Sovereign model ne {target_label} ({strategy}) par {action} ({direction}, {confidence}% confidence) "
            f"isliye signal diya kyunki {', '.join(factors[:2])} active hain aur net sentiment {sent_label} ({sentiment:+.2f}) mila. "
            f"Latest net cue: {top_news}. ({w_info})"
        )

    async def learn_from_stored_signals(self) -> Dict:
        docs = await signals_col.find({}).to_list(length=500)
        if not docs:
            return {"trained_samples": 0, "version": self.version}

        X_batch = []
        y_batch = []
        for d in docs:
            chg = float(d.get("change_pct", 0.0))
            factors = d.get("key_factors", [])
            sent = (
                0.3 if "Positive" in " ".join(factors)
                else (-0.3 if "Negative" in " ".join(factors) else 0.0)
            )
            vol_i = min(1.5, abs(chg) * 0.8 + 0.3)
            label = 1 if chg >= 0 else 0
            X_batch.append([max(-2.0, min(2.0, chg)), sent, vol_i])
            y_batch.append(label)

        self.model.partial_fit(np.array(X_batch), np.array(y_batch))
        self.version = f"sovereign-v{int(datetime.utcnow().timestamp()) % 10000}"
        self._save(self.model)

        report = {
            "timestamp": datetime.utcnow().isoformat(),
            "trained_samples": len(X_batch),
            "model_version": self.version,
            "weights": [round(float(w), 4) for w in self.model.coef_[0]],
        }
        await learning_col.insert_one(report)
        return {k: v for k, v in report.items() if k != "_id"}


sovereign_learner = SovereignLearner()