from pathlib import Path
from app.database import engine

sql_file = Path(__file__).with_name("task3_migration.sql")
sql = sql_file.read_text(encoding="utf-8-sig")

statements = [
    statement.strip()
    for statement in sql.split(";")
    if statement.strip()
    and statement.strip().upper() not in ("BEGIN", "COMMIT")
]

try:
    with engine.begin() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)

    print("Task 3 migration completed successfully!")
    print(f"Executed {len(statements)} SQL statements.")

finally:
    engine.dispose()
