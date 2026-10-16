import pyodbc

SERVER = r"localhost\SQLEXPRESS"
DATABASE = "TravelCore"

conn = pyodbc.connect(
    f"DRIVER={{ODBC Driver 17 for SQL Server}};"
    f"SERVER={SERVER};Trusted_Connection=yes;Encrypt=no;"
)
conn.autocommit = True

cursor = conn.cursor()

cursor.execute(
    f"SELECT name FROM sys.databases WHERE name = '{DATABASE}'"
)
exists = cursor.fetchone()

if not exists:
    print(f"База {DATABASE} не найдена. Создаю...")
    cursor.execute(f"CREATE DATABASE {DATABASE}")
else:
    print(f"База {DATABASE} уже существует.")

cursor.close()
conn.close()
