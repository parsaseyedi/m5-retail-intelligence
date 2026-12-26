from sqlalchemy import text
from m5_retail.database.connection import get_engine

engine = get_engine()
try:
    with engine.connect() as conn:
        print("Connection successful!", conn.execute(text("SELECT current_database(), version()")).one())
finally:
    engine.dispose()