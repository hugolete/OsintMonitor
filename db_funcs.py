from datetime import datetime, timedelta, UTC
from db.models import Group, Keyword, Tweet, Summary
from db.db import SessionLocal


def addGroup(name:str):
    db = SessionLocal()

    try:
        existing = db.query(Group).filter(Group.name.ilike(name)).first()
        if existing:
            raise ValueError("Group already exists")

        # Ajout du nouveau groupe
        new_group = Group(name=name)
        db.add(new_group)
        db.commit()

        return new_group.name
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()


def deleteGroup(name:str):
    db = SessionLocal()

    try:
        group = db.query(Group).filter(Group.name==name).first()
        db.delete(group)
        db.commit()

        return name
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()


def addKeyword(name:str,group_name:str):
    db = SessionLocal()

    try:
        existing = db.query(Keyword).filter(Keyword.word.ilike(name)).first()
        if existing:
            raise ValueError("Group already exists")

        group = db.query(Group).filter(Group.name.ilike(group_name)).first()

        new_keyword = Keyword(word=name, group_id=group.id, is_active=True)
        db.add(new_keyword)

        db.add(new_keyword)
        db.commit()

        return new_keyword.word
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()


def deleteKeyword(name:str):
    db = SessionLocal()

    try:
        keyword = db.query(Keyword).filter(Keyword.word == name).first()
        name = keyword.word
        db.delete(keyword)
        db.commit()

        return name
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()


def updateKeyword(keyword_id:int,new_group_id:int=None,new_activity:bool=None):
    db = SessionLocal()

    try:
        keyword = db.query(Keyword).filter(Keyword.id == keyword_id).first()
        if not keyword:
            raise Exception(f"Keyword with ID {keyword_id} not found in database.")

        if new_group_id is not None:
            keyword.group_id = new_group_id

        if new_activity is not None:
            keyword.is_active = new_activity

        db.commit()
        return keyword_id
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()


def cleanup_old_tweets():
    db = SessionLocal()

    try:
        expiration_limit = datetime.now(UTC) - timedelta(hours=25)
        deleted_count = db.query(Tweet).filter(Tweet.created_at < expiration_limit).delete()
        db.commit()
        print(f"--- Nettoyage : {deleted_count} anciens tweets supprimés ---")
    except Exception as e:
        db.rollback()
        print(f"--- Erreur lors du nettoyage : {e} ---")
    finally:
        db.close()


def get_cached_summary(hours: int,group_id: int=0):
    db = SessionLocal()
    try:
        # Seuil de validité du cache (10 minutes)
        cache_limit = datetime.now(UTC) - timedelta(minutes=10)

        # On cherche un résumé qui match TOUT
        cached = db.query(Summary).filter(
            Summary.group_id == group_id,
            Summary.time_range_hours == hours,
            Summary.generated_at >= cache_limit
        ).first()

        return cached # Retourne l'objet ou None
    except Exception as e:
        print(f"--- Erreur lors de la récup du cache summary : {e} ---")
    finally:
        db.close()


def delete_all_summaries():
    db = SessionLocal()

    try:
        summaries = db.query(Summary).all()

        for summary in summaries:
            db.delete(summary)
            db.commit()
    except Exception as e:
        db.rollback()
        raise ValueError(f"--- Erreur lors du nettoyage des summaries : {e} ---")
    finally:
        db.close()

