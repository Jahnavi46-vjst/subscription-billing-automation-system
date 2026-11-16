from app.database import test_connection

try:
    version = test_connection()
    print("Database connected successfully!")
    print("PostgreSQL version:", version)

except Exception as e:
    print("Database connection failed!")
    print("Error:", e)