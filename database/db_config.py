
import mysql.connector
from dotenv import load_dotenv
import os

load_dotenv()

def get_db_connection():
    db_host = os.getenv("DB_HOST")
    use_ssl = os.getenv("DB_SSL", "false").lower() == "true"

    config = {
        "host": db_host,
        "port": int(os.getenv("DB_PORT", "4000" if use_ssl else "3306")),
        "user": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD"),
        "database": os.getenv("DB_NAME")
    }

    if use_ssl:
        config["ssl_verify_cert"] = True
        config["ssl_verify_identity"] = True

    return mysql.connector.connect(**config)
