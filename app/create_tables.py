
from app.database import Base, engine
from app import models

# Create all tables that do not already exist
Base.metadata.create_all(bind=engine)

print("All database tables created successfully!")
