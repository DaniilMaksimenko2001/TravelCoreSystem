import pyodbc
from datetime import datetime

from app.core.security import hash_password


SERVER = r"localhost\SQLEXPRESS"
DATABASE = "TravelCore"

conn = pyodbc.connect(
    f"DRIVER={{ODBC Driver 17 for SQL Server}};"
    f"SERVER={SERVER};"
    f"DATABASE={DATABASE};"
    "Trusted_Connection=yes;"
)

conn.autocommit = True

cursor = conn.cursor()

now = datetime.now()

cursor.execute(
    """
    INSERT INTO users
    (
        username,
        name,
        surname,
        patronym,
        email,
        password_hash,
        role,
        is_active,
        created_at,
        updated_at
    )
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
    (
        "admin",
        "Admin",
        "Admin",
        None,
        "admin@travelcore.local",
        hash_password("admin"),
        "admin",
        True,
        now,
        now
    )
)

print("Пользователь admin успешно добавлен.")

cursor.close()
conn.close()