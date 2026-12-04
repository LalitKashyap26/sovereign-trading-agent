from motor.motor_asyncio import AsyncIOMotorClient
from app.core.config import settings

client = AsyncIOMotorClient(settings.MONGODB_URL)
db = client[settings.DB_NAME]

signals_col = db["signals"]
market_snapshots_col = db["market_snapshots"]
learning_col = db["sovereign_learning_logs"]
knowledge_col = db["knowledge_bank"]
model_state_col = db["sovereign_model_state"]
