"""pytest 全局夹具。

两件事必须在任何 src 导入之前完成：
1. 清空 DATABASE_URL / DB_HOST —— 让 connection.py 走本地 SQLite 降级，
   避免测试去连 .env 里的远程 MySQL（曾导致每个用例等 60s 超时）。
2. 给 Cross-Encoder 预热打桩 —— retriever.py 在 import 时加载
   bge-reranker-large，与路由/解析/导出测试无关，打桩避免每次跑测试重载模型。
"""

import os
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_PROJECT_ROOT))

# 必须在 src.database.connection 导入前设置（load_dotenv 默认不覆盖已有 key）
os.environ["DATABASE_URL"] = ""
os.environ["DB_HOST"] = ""
os.environ["CHROMA_HOST"] = ""

import src.utils.vector_store as _vector_store  # noqa: E402

if not getattr(_vector_store, "_pytest_warmup_stubbed", False):
    _vector_store.warmup_reranker = lambda: False
    _vector_store._pytest_warmup_stubbed = True

from src.database.connection import _get_engine  # noqa: E402
from src.database.models import Base  # noqa: E402

Base.metadata.create_all(bind=_get_engine())
