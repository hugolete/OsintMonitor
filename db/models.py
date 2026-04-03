from sqlalchemy import Column, String, DateTime, Text, Integer, Boolean, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from datetime import datetime, UTC

Base = declarative_base()

class Tweet(Base):
    __tablename__ = 'tweets'

    # On utilise l'ID de Twitter comme String pour éviter les problèmes d'entiers géants
    id = Column(String, primary_key=True, nullable=False)
    author = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=datetime.now(UTC))
    text = Column(Text, nullable=False)

    def __repr__(self):
        return f"<Tweet(author='{self.author}', id='{self.id}')>"


class Keyword(Base):
    __tablename__ = 'keywords'

    id = Column(Integer, primary_key=True, nullable=False)
    word = Column(String(100), nullable=False)
    group_id = Column(Integer, ForeignKey('groups.id'))
    is_active = Column(Boolean, default=True)


class Group(Base):
    __tablename__ = 'groups'
    id = Column(Integer, primary_key=True, nullable=False)
    name = Column(String(100), nullable=False)


class Summary(Base):
    __tablename__ = 'summaries'
    id = Column(Integer, primary_key=True, nullable=False)
    group_id = Column(Integer, ForeignKey('groups.id'), nullable=True, index=True)
    time_range_hours = Column(Integer,index=True)
    generated_at = Column(DateTime, default=lambda: datetime.now(UTC))
    keywords_snapshot = Column(String) # stockage des derniers mots-clés utilisés pour le résumé
    report_text = Column(Text)


# --- Configuration de la base de données ---
DATABASE_URL = "sqlite:///osintMonitor.db"

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def init_db():
    Base.metadata.create_all(bind=engine)
