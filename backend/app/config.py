import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # 基础配置
    DEBUG = os.getenv("DEBUG", "False").lower() == "true"
    PORT = int(os.getenv("PORT", 8000))
    HOST = os.getenv("HOST", "0.0.0.0")
    SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-here")
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

    # 数据库
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")

    # OpenAI / LLM
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    OPENAI_API_BASE = os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1")
    OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    # DeepSeek (主后端)
    DEEPSEEK_API_BASE = os.getenv("DEEPSEEK_API_BASE", "https://api.deepseek.com/v1")
    DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
    DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")

    # Ollama (备用后端)
    OLLAMA_API_BASE = os.getenv("OLLAMA_API_BASE", "http://localhost:11434/v1")
    OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY", "ollama")
    OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "deepseek-chat")

    # 嵌入模型
    EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
    EMBEDDING_DIMENSION = int(os.getenv("EMBEDDING_DIMENSION", 1536))

    # 向量数据库 (ChromaDB)
    CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./data/chroma")
    CHROMA_COLLECTION_STOCK = "pankaila_stock_data"
    CHROMA_COLLECTION_MEMORY = "agent_memory"

    # 记忆系统
    SHORT_TERM_MAX_MESSAGES = int(os.getenv("SHORT_TERM_MAX_MESSAGES", 20))
    LONG_TERM_SUMMARY_THRESHOLD = int(os.getenv("LONG_TERM_SUMMARY_THRESHOLD", 10))
    MEMORY_RETRIEVAL_TOP_K = int(os.getenv("MEMORY_RETRIEVAL_TOP_K", 5))

    # 爬虫配置
    PANKAILA_BASE_URL = os.getenv("PANKAILA_BASE_URL", "https://www.kaipanla.com")
    CRAWLER_INTERVAL_HOURS = int(os.getenv("CRAWLER_INTERVAL_HOURS", 24))
    CRAWLER_TIMEOUT = int(os.getenv("CRAWLER_TIMEOUT", 30))
    CRAWLER_USER_AGENT = os.getenv(
        "CRAWLER_USER_AGENT",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    )

    # 文本分块
    CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 500))
    CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 50))

    # RAG 评估配置
    EVAL_DATASET_PATH = os.getenv("EVAL_DATASET_PATH", "./data/test_dataset.json")
    EVAL_REPORT_DIR = os.getenv("EVAL_REPORT_DIR", "./data/eval_reports")
    EVAL_TOP_K = int(os.getenv("EVAL_TOP_K", 5))

    # 回测服务配置
    BACKTEST_API_URL = os.getenv("BACKTEST_API_URL", "http://localhost:5600/api/backtest")

    # MCP Server 配置
    MCP_BASE_URL = os.getenv("MCP_BASE_URL", "http://localhost:8000/mcp")

    # 重试配置
    RETRY_MAX_RETRIES = int(os.getenv("RETRY_MAX_RETRIES", 3))
    RETRY_INITIAL_DELAY = float(os.getenv("RETRY_INITIAL_DELAY", 1.0))
    RETRY_MULTIPLIER = float(os.getenv("RETRY_MULTIPLIER", 2.0))
    RETRY_MAX_DELAY = float(os.getenv("RETRY_MAX_DELAY", 30.0))
    RETRY_TIMEOUT = float(os.getenv("RETRY_TIMEOUT", 60.0))

    # 容灾配置
    CIRCUIT_BREAKER_FAILURE_THRESHOLD = int(os.getenv("CIRCUIT_BREAKER_FAILURE_THRESHOLD", 3))
    CIRCUIT_BREAKER_FAILURE_RATE = float(os.getenv("CIRCUIT_BREAKER_FAILURE_RATE", 0.5))
    CIRCUIT_BREAKER_OPEN_TIMEOUT = int(os.getenv("CIRCUIT_BREAKER_OPEN_TIMEOUT", 60))
    HEALTH_CHECK_INTERVAL = int(os.getenv("HEALTH_CHECK_INTERVAL", 30))

    # 日志配置
    LOG_DIR = os.getenv("LOG_DIR", "./logs")
    LOG_MAX_SIZE = int(os.getenv("LOG_MAX_SIZE", 10 * 1024 * 1024))
    LOG_BACKUP_COUNT = int(os.getenv("LOG_BACKUP_COUNT", 5))

    # 轨迹配置
    TRACE_DIR = os.getenv("TRACE_DIR", "./traces")
    TRACES_ENABLED = os.getenv("TRACES_ENABLED", "True").lower() == "true"

    # 沙箱配置
    SANDBOX_ENABLED = os.getenv("SANDBOX_ENABLED", "True").lower() == "true"
    SANDBOX_MAX_EXECUTION_TIME = float(os.getenv("SANDBOX_MAX_EXECUTION_TIME", 60.0))
    SANDBOX_MAX_MEMORY_MB = int(os.getenv("SANDBOX_MAX_MEMORY_MB", 256))
    SANDBOX_MAX_CPU_SECONDS = float(os.getenv("SANDBOX_MAX_CPU_SECONDS", 30.0))
    SANDBOX_ALLOWED_PATHS = os.getenv("SANDBOX_ALLOWED_PATHS", "./data,./logs,./traces").split(",")
    SANDBOX_BLOCKED_PATHS = os.getenv("SANDBOX_BLOCKED_PATHS", "").split(",") if os.getenv("SANDBOX_BLOCKED_PATHS") else []
    SANDBOX_ALLOWED_HOSTS = os.getenv("SANDBOX_ALLOWED_HOSTS", "api.deepseek.com,localhost,127.0.0.1").split(",")
    SANDBOX_BLOCKED_HOSTS = os.getenv("SANDBOX_BLOCKED_HOSTS", "").split(",") if os.getenv("SANDBOX_BLOCKED_HOSTS") else []
    SANDBOX_ALLOW_NETWORK = os.getenv("SANDBOX_ALLOW_NETWORK", "True").lower() == "true"
    SANDBOX_ALLOW_FILE_READ = os.getenv("SANDBOX_ALLOW_FILE_READ", "True").lower() == "true"
    SANDBOX_ALLOW_FILE_WRITE = os.getenv("SANDBOX_ALLOW_FILE_WRITE", "True").lower() == "true"
    SANDBOX_ALLOW_SUBPROCESS = os.getenv("SANDBOX_ALLOW_SUBPROCESS", "False").lower() == "true"

config = Config()