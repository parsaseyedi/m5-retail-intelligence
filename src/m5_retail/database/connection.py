from sqlalchemy import create_engine
from m5_retail.config import get_database_url


def get_engine():
    return create_engine(get_database_url(), pool_pre_ping=True)