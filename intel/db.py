from __future__ import annotations
from datetime import datetime
from pathlib import Path

from peewee import (
    AutoField,
    BooleanField,
    DateTimeField,
    FloatField,
    ForeignKeyField,
    IntegerField,
    Model,
    SqliteDatabase,
    TextField,
)

_db = SqliteDatabase(None, check_same_thread=False, timeout=30)


class BaseModel(Model):
    class Meta:
        database = _db


class Source(BaseModel):
    id = AutoField()
    url = TextField(unique=True)
    name = TextField()
    type = TextField()
    credibility = FloatField(default=0.7)
    active = BooleanField(default=True)
    last_fetched = DateTimeField(null=True)
    created_at = DateTimeField(default=datetime.utcnow)
    notes = TextField(null=True)


class Account(BaseModel):
    id = AutoField()
    platform = TextField()
    handle = TextField()
    display_name = TextField()
    priority = IntegerField(default=2)
    active = BooleanField(default=True)
    last_fetched = DateTimeField(null=True)
    created_at = DateTimeField(default=datetime.utcnow)
    notes = TextField(null=True)


class WatchList(BaseModel):
    id = AutoField()
    name = TextField(unique=True)
    description = TextField(null=True)
    keywords = TextField()       # JSON: ["kw1", "kw2"]
    entity_names = TextField(null=True)  # JSON: ["China", "TSMC"]
    weight = FloatField(default=1.0)
    active = BooleanField(default=True)
    created_at = DateTimeField(default=datetime.utcnow)


class Article(BaseModel):
    id = AutoField()
    source = ForeignKeyField(Source, null=True, backref="articles")
    account = ForeignKeyField(Account, null=True, backref="articles")
    url = TextField(null=True)
    title = TextField()
    content = TextField()
    summary = TextField(null=True)
    published_at = DateTimeField(null=True)
    fetched_at = DateTimeField(default=datetime.utcnow)
    content_hash = TextField(unique=True)
    relevance_score = FloatField(null=True)
    entities = TextField(null=True)   # JSON: {persons:[], orgs:[], gpes:[]}
    watch_list_ids = TextField(null=True)  # JSON: [1, 3]
    source_type = TextField()
    priority_flag = BooleanField(default=False)


class Run(BaseModel):
    id = AutoField()
    mode = TextField()
    topic = TextField(null=True)
    started_at = DateTimeField(default=datetime.utcnow)
    finished_at = DateTimeField(null=True)
    articles_collected = IntegerField(default=0)
    articles_filtered = IntegerField(default=0)
    tokens_used = IntegerField(default=0)
    estimated_cost_usd = FloatField(default=0.0)
    errors = TextField(null=True)   # JSON: ["error1", "error2"]
    output_path = TextField(null=True)
    status = TextField(default="running")


class Feedback(BaseModel):
    id = AutoField()
    article = ForeignKeyField(Article, backref="feedback")
    rating = IntegerField()
    watch_list = ForeignKeyField(WatchList, null=True, backref="feedback")
    created_at = DateTimeField(default=datetime.utcnow)
    notes = TextField(null=True)


TABLES = [Source, Account, WatchList, Article, Run, Feedback]


def init_db(db_path: str) -> None:
    """Create the database file and all tables. Idempotent."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not _db.is_closed():
        _db.close()
    _db.init(str(path), pragmas={"foreign_keys": 1})
    _db.connect()
    _db.create_tables(TABLES, safe=True)
