"""Everything Lore does before it can answer, in order."""

from lore.classify import classify_all
from lore.collect import collect
from lore.database import create
from lore.detect import detect_topics
from lore.ownership import decide_all
from lore.state import check_all
from lore.understand import understand_all


def prepare(source):
    """Return (db, model_ready). Without the model, some cases stay unclear."""
    db = create(source / "lore.db")
    collect(db, source)
    detect_topics(db, source)
    check_all(db, source / "repos")
    classify_all(db, source)
    model_ready = understand_all(db, source)
    decide_all(db, source)
    return db, model_ready
