from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from db.models import Base, Tweet, Summary, Group, Keyword
import os

# Utilise un chemin relatif depuis la racine du projet
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "db", "osintMonitor.db")
print(DB_PATH)

SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Crée les tables SEULEMENT si ce fichier est exécuté directement
if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    print(f"Database created successfully at: {DB_PATH}")
