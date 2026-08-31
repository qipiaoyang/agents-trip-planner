"""数据库基础设施 - SQLAlchemy 2.0 风格"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from app.config import config

# SQLite 默认，支持连接池
engine = create_engine(
    config.DATABASE_URL,
    connect_args={"check_same_thread": False}  # SQLite 多线程支持
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """FastAPI 依赖：获取数据库会话"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """创建所有表"""
    # 导入所有 ORM 模型以触发注册
    from app.models.workflow_entity import WorkflowEntity  # noqa: F401
    Base.metadata.create_all(bind=engine)
