"""Small SQLAlchemy store for users, login sessions, saved scheduling runs and meter readings."""

import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import (Column, DateTime, Float, ForeignKey, Integer, String, Text, create_engine,
                        func, inspect, text)
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import declarative_base, sessionmaker

ANONYMOUS = "anonymous"
ADMIN, CUSTOMER = "admin", "customer"
ROLES = (ADMIN, CUSTOMER)
SESSION_DAYS = 7
_PBKDF2_ROUNDS = 200_000

Base = declarative_base()


def hash_password(password: str, salt: Optional[str] = None) -> str:
    """Salted PBKDF2-SHA256, stored as 'salt$hash'. The plain password is never stored."""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), _PBKDF2_ROUNDS)
    return f"{salt}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, _ = stored.split("$", 1)
    return hmac.compare_digest(hash_password(password, salt), stored)


def _utc(dt: datetime) -> datetime:
    """SQLite gives back naive datetimes; treat them as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(200), nullable=False)
    role = Column(String(20), nullable=False, default=CUSTOMER)     # admin | customer
    created = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class LoginSession(Base):
    """One row per logged-in browser. The token is what the dashboard sends back."""
    __tablename__ = "sessions"
    token = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires = Column(DateTime, nullable=False)


class Run(Base):
    __tablename__ = "runs"
    id = Column(Integer, primary_key=True)
    created = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    user = Column(String(64), index=True, default=ANONYMOUS)   # who saved this run
    kind = Column(String(20))          # schedule | simulate | replan
    policy = Column(String(20))
    cost = Column(Float)
    peak_grid_kw = Column(Float)
    request_json = Column(Text)
    result_json = Column(Text)


class MeterReading(Base):
    __tablename__ = "meter_readings"
    id = Column(Integer, primary_key=True)
    created = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    slot = Column(Integer)
    solar_kw = Column(Float)
    usage_kw = Column(Float)


class Database:
    def __init__(self, url: Optional[str] = None):
        url = url or os.environ.get("DATABASE_URL", "sqlite:///./data/oods.db")
        if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
            folder = os.path.dirname(url.replace("sqlite:///", "", 1)) or "."
            os.makedirs(folder, exist_ok=True)
        kwargs = {}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if ":memory:" in url:
                from sqlalchemy.pool import StaticPool
                kwargs["poolclass"] = StaticPool    # one shared connection for the memory db
        self.engine = create_engine(url, **kwargs)
        if url.startswith("sqlite") and ":memory:" not in url:
            from sqlalchemy import event

            @event.listens_for(self.engine, "connect")
            def _fast_sqlite(dbapi_conn, _record):
                # WAL lets readers and one writer work together; NORMAL sync is much cheaper.
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA synchronous=NORMAL")
                cur.execute("PRAGMA busy_timeout=5000")
                cur.close()
        self._create_schema()
        self._session = sessionmaker(bind=self.engine, expire_on_commit=False)

    def _create_schema(self) -> None:
        """Create tables, and add the 'user' column to databases made before it existed.
        Several API workers can start at once, so losing the race to another worker is fine."""
        try:
            Base.metadata.create_all(self.engine)
        except OperationalError:
            pass            # another worker created the tables first
        columns = {c["name"] for c in inspect(self.engine).get_columns("runs")}
        if "user" not in columns:
            try:
                with self.engine.begin() as conn:
                    conn.execute(text('ALTER TABLE runs ADD COLUMN "user" VARCHAR(64) '
                                      f"DEFAULT '{ANONYMOUS}'"))
            except OperationalError:
                pass        # another worker added it first

    # ---------- users and login ----------
    @staticmethod
    def _user_dict(u: User) -> dict:
        return {"id": u.id, "username": u.username, "role": u.role,
                "created": u.created.isoformat() if u.created else None}

    def create_user(self, username: str, password: str, role: str = CUSTOMER) -> dict:
        """Raises ValueError if the username is taken."""
        if role not in ROLES:
            raise ValueError(f"role must be one of {ROLES}")
        with self._session() as s:
            u = User(username=username, password_hash=hash_password(password), role=role)
            s.add(u)
            try:
                s.commit()
            except IntegrityError:
                s.rollback()
                raise ValueError("username already taken")
            return self._user_dict(u)

    def ensure_admin(self, username: str, password: str) -> None:
        """Create the admin account if it is missing (called when the API starts).
        If a user with that name exists it is made admin; its password is not changed."""
        with self._session() as s:
            u = s.query(User).filter(User.username == username).first()
            if u is None:
                s.add(User(username=username, password_hash=hash_password(password), role=ADMIN))
            elif u.role != ADMIN:
                u.role = ADMIN
            try:
                s.commit()
            except IntegrityError:
                s.rollback()        # another API worker created it at the same moment

    def authenticate(self, username: str, password: str) -> Optional[dict]:
        with self._session() as s:
            u = s.query(User).filter(User.username == username).first()
            if u is None or not check_password(password, u.password_hash):
                return None
            return self._user_dict(u)

    def create_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        with self._session() as s:
            s.add(LoginSession(token=token, user_id=user_id,
                               expires=datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)))
            s.commit()
        return token

    def user_for_token(self, token: str) -> Optional[dict]:
        """The logged-in user for a token, or None if the token is unknown or expired."""
        with self._session() as s:
            sess = s.get(LoginSession, token)
            if sess is None:
                return None
            if _utc(sess.expires) < datetime.now(timezone.utc):
                s.delete(sess)
                s.commit()
                return None
            u = s.get(User, sess.user_id)
            return self._user_dict(u) if u else None

    def delete_session(self, token: str) -> None:
        with self._session() as s:
            s.query(LoginSession).filter(LoginSession.token == token).delete()
            s.commit()

    def set_password(self, username: str, new_password: str) -> bool:
        """Change a password and log that user out everywhere. False if no such user."""
        with self._session() as s:
            u = s.query(User).filter(User.username == username).first()
            if u is None:
                return False
            u.password_hash = hash_password(new_password)
            s.query(LoginSession).filter(LoginSession.user_id == u.id).delete()
            s.commit()
            return True

    def list_users(self):
        """All users, with how many runs each one saved (admin view)."""
        with self._session() as s:
            counts = dict(s.query(Run.user, func.count(Run.id)).group_by(Run.user).all())
            return [{**self._user_dict(u), "runs": counts.get(u.username, 0)}
                    for u in s.query(User).order_by(User.id).all()]

    def set_role(self, username: str, role: str) -> Optional[dict]:
        if role not in ROLES:
            raise ValueError(f"role must be one of {ROLES}")
        with self._session() as s:
            u = s.query(User).filter(User.username == username).first()
            if u is None:
                return None
            u.role = role
            s.commit()
            return self._user_dict(u)

    def stats(self) -> dict:
        """Totals for the admin panel."""
        with self._session() as s:
            return {
                "users": s.query(User).count(),
                "customers": s.query(User).filter(User.role == CUSTOMER).count(),
                "admins": s.query(User).filter(User.role == ADMIN).count(),
                "runs": s.query(Run).count(),
                "total_cost": round(s.query(func.coalesce(func.sum(Run.cost), 0.0)).scalar(), 3),
                "meter_readings": s.query(MeterReading).count(),
            }

    # ---------- runs ----------
    def save_run(self, kind: str, policy: str, request: dict, result: dict,
                 user: str = ANONYMOUS) -> int:
        metrics = result.get("metrics", {})
        # per-slot chart arrays are large and can be recomputed from the request
        result = {k: v for k, v in result.items() if not k.startswith("series")}
        with self._session() as s:
            run = Run(user=user, kind=kind, policy=policy, cost=metrics.get("cost"),
                      peak_grid_kw=metrics.get("peak_grid_kw"),
                      request_json=json.dumps(request), result_json=json.dumps(result))
            s.add(run)
            s.commit()
            return run.id

    def list_runs(self, limit: int = 50, user: Optional[str] = None):
        """Newest runs first. With a user, only that user's runs."""
        with self._session() as s:
            q = s.query(Run)
            if user is not None:
                q = q.filter(Run.user == user)
            rows = q.order_by(Run.id.desc()).limit(limit).all()
            return [{"id": r.id, "created": r.created.isoformat(), "user": r.user, "kind": r.kind,
                     "policy": r.policy, "jobs": len(json.loads(r.request_json).get("jobs", [])),
                     "cost": r.cost, "peak_grid_kw": r.peak_grid_kw}
                    for r in rows]

    def get_run(self, run_id: int, user: Optional[str] = None):
        """None if the run does not exist, or belongs to a different user."""
        with self._session() as s:
            r = s.get(Run, run_id)
            if r is None or (user is not None and r.user != user):
                return None
            return {"id": r.id, "user": r.user, "kind": r.kind, "policy": r.policy,
                    "request": json.loads(r.request_json), "result": json.loads(r.result_json)}

    def save_readings(self, readings: list) -> int:
        with self._session() as s:
            for r in readings:
                s.add(MeterReading(slot=r["slot"], solar_kw=r["solar_kw"], usage_kw=r["usage_kw"]))
            s.commit()
        return len(readings)

    def count_readings(self) -> int:
        with self._session() as s:
            return s.query(MeterReading).count()
