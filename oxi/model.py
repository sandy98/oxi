# -*- coding: utf-8 -*-
"""Lightweight, zero-dependency async data models and pluggable database backends for Oxi.

Following Oxi's *"Batteries Included, Zero Lock-In"* philosophy:

* Out of the box, :class:`OxiDB` uses :class:`SQLiteDatabaseBackend` powered by
  Python's stdlib ``sqlite3`` in WAL mode (``foreign_keys=ON``,
  ``busy_timeout=5000``), offloaded safely via ``asyncio.to_thread`` and a
  loop-independent ``threading.Lock``.
* :class:`OxiModel` and :class:`Field` provide declarative schemas, automatic
  table creation and non-destructive column migration, async CRUD & filtering,
  form coercion/validation, and rich schema introspection (:meth:`OxiModel.schema`)
  that powers Oxi Studio's Admin UI and VisualForm designer.
* Custom or third-party database backends (PostgreSQL, MySQL, etc.) can plug
  into :class:`DatabaseBackend` via :func:`resolve_database_backend`.
"""

from __future__ import annotations

import asyncio
import datetime
import importlib
import inspect
import logging
import os
import re
import sqlite3
import threading
from typing import TYPE_CHECKING, Any, Callable, Sequence, Type, TypeVar

logger = logging.getLogger("oxi.model")
logger.addHandler(logging.NullHandler())

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MISSING = object()

TModel = TypeVar("TModel", bound="OxiModel")


def _safe_ident(name: str) -> str:
    if not isinstance(name, str) or not _IDENT_RE.match(name):
        raise ValueError(f"Invalid SQL identifier: {name!r}")
    return f'"{name}"'


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


class ValidationError(Exception):
    """Raised when model field validation fails.

    Attributes:
        errors (dict[str, str]): Mapping of field names to human-readable error
            messages.
    """

    def __init__(self, errors: dict[str, str], message: str | None = None) -> None:
        self.errors: dict[str, str] = dict(errors)
        if message is None:
            summary = "; ".join(f"{k}: {v}" for k, v in self.errors.items())
            message = f"Validation failed ({summary})" if summary else "Validation failed"
        super().__init__(message)


class Field:
    """Declarative field specification for :class:`OxiModel` subclasses.

    Carries both database column metadata and UI/form metadata used by
    :meth:`OxiModel.from_form`, Admin UI, and VisualForm.

    Args:
        field_type (str | None): Logical field type (``"text"``, ``"textarea"``,
            ``"email"``, ``"password"``, ``"int"``/``"number"``, ``"float"``,
            ``"bool"``, ``"date"``, ``"datetime"``, ``"select"``, ``"file"``).
            Inferred automatically from the Python type annotation if omitted.
        primary_key (bool): Mark this field as the table's primary key.
        auto_increment (bool): Enable ``AUTOINCREMENT`` on integer primary keys.
        default (Any): Default value or zero-argument callable.
        required (bool): Reject missing/empty values during validation.
        unique (bool): Add a ``UNIQUE`` constraint on the column.
        nullable (bool): Allow ``None`` values (defaults to ``not required``).
        label (str | None): Human-readable form/table label (defaults to
            title-cased field name).
        placeholder (str): Optional UI input placeholder text.
        help_text (str): Optional helper text rendered beneath form inputs.
        choices (Sequence[Any] | None): Allowed values (automatically implies
            ``field_type="select"`` when not explicitly set).
        min_value (int | float | None): Minimum numeric value.
        max_value (int | float | None): Maximum numeric value.
        max_length (int | None): Maximum string length.
        foreign_key (Any): Referenced :class:`OxiModel` subclass or
            ``"table.column"`` string.
        auto_now_add (bool): Automatically set ISO timestamp/date on creation.
        auto_now (bool): Automatically update ISO timestamp/date on every save.
        show_in_list (bool): Whether Admin UI list views display this column.
        editable (bool): Whether forms allow editing this field.
        searchable (bool | None): Include this field in ``search=`` queries
            (defaults to ``True`` for text/email/textarea fields).
    """

    if TYPE_CHECKING:
        def __new__(
            cls,
            *,
            field_type: str | None = None,
            primary_key: bool = False,
            auto_increment: bool = False,
            default: Any = ...,
            required: bool = False,
            unique: bool = False,
            nullable: bool | None = None,
            label: str | None = None,
            placeholder: str = "",
            help_text: str = "",
            choices: Sequence[Any] | None = None,
            min_value: int | float | None = None,
            max_value: int | float | None = None,
            max_length: int | None = None,
            foreign_key: Any = None,
            auto_now_add: bool = False,
            auto_now: bool = False,
            show_in_list: bool = True,
            editable: bool = True,
            searchable: bool | None = None,
        ) -> Any: ...

    def __init__(
        self,
        *,
        field_type: str | None = None,
        primary_key: bool = False,
        auto_increment: bool = False,
        default: Any = _MISSING,
        required: bool = False,
        unique: bool = False,
        nullable: bool | None = None,
        label: str | None = None,
        placeholder: str = "",
        help_text: str = "",
        choices: Sequence[Any] | None = None,
        min_value: int | float | None = None,
        max_value: int | float | None = None,
        max_length: int | None = None,
        foreign_key: Any = None,
        auto_now_add: bool = False,
        auto_now: bool = False,
        show_in_list: bool = True,
        editable: bool = True,
        searchable: bool | None = None,
    ) -> None:
        self.name: str = ""
        self.python_type: type = str
        self.field_type = field_type
        self.primary_key = bool(primary_key)
        self.auto_increment = bool(auto_increment)
        self.default = default
        self.required = bool(required)
        self.unique = bool(unique)
        self.nullable = (not self.required) if nullable is None else bool(nullable)
        self.label = label
        self.placeholder = placeholder
        self.help_text = help_text
        self.choices = list(choices) if choices is not None else None
        self.min_value = min_value
        self.max_value = max_value
        self.max_length = max_length
        self.foreign_key = foreign_key
        self.auto_now_add = bool(auto_now_add)
        self.auto_now = bool(auto_now)
        self.show_in_list = bool(show_in_list)
        self.editable = False if (self.primary_key and self.auto_increment) else bool(editable)
        self.searchable = searchable

    def bind(self, name: str, annotation: Any) -> None:
        self.name = name
        if annotation in (int, float, bool, str):
            self.python_type = annotation
        elif annotation is not None:
            ann_str = str(annotation).lower()
            if "bool" in ann_str:
                self.python_type = bool
            elif "int" in ann_str:
                self.python_type = int
            elif "float" in ann_str:
                self.python_type = float
            else:
                self.python_type = str

        if self.field_type is None:
            if self.choices is not None:
                self.field_type = "select"
            elif self.python_type is bool:
                self.field_type = "bool"
            elif self.python_type is int:
                self.field_type = "int"
            elif self.python_type is float:
                self.field_type = "float"
            else:
                self.field_type = "text"
        else:
            ft = self.field_type.strip().lower()
            if ft == "number":
                ft = "int"
            self.field_type = ft
            if ft == "bool":
                self.python_type = bool
            elif ft == "int":
                self.python_type = int
            elif ft == "float":
                self.python_type = float

        if self.label is None:
            self.label = name.replace("_", " ").title()

        if self.searchable is None:
            self.searchable = self.field_type in ("text", "textarea", "email", "select")

    def get_default(self) -> Any:
        if self.auto_now_add or self.auto_now:
            return _today_iso() if self.field_type == "date" else _now_iso()
        if self.default is _MISSING:
            return None
        if callable(self.default):
            return self.default()
        return self.default

    def sql_type(self) -> str:
        if self.field_type in ("int", "bool") or self.python_type in (int, bool):
            return "INTEGER"
        if self.field_type == "float" or self.python_type is float:
            return "REAL"
        return "TEXT"

    def to_db(self, value: Any) -> Any:
        if value is None:
            return None
        if self.field_type == "bool" or self.python_type is bool:
            return 1 if bool(value) else 0
        if self.field_type == "int" or self.python_type is int:
            return int(value)
        if self.field_type == "float" or self.python_type is float:
            return float(value)
        return str(value)

    def from_db(self, value: Any) -> Any:
        if value is None:
            return None
        if self.field_type == "bool" or self.python_type is bool:
            return bool(value)
        if self.field_type == "int" or self.python_type is int:
            return int(value)
        if self.field_type == "float" or self.python_type is float:
            return float(value)
        return str(value)

    def coerce(self, value: Any) -> Any:
        """Coerce raw Python or HTML form input into this field's native type."""
        if value is None:
            return None
        if self.field_type == "bool" or self.python_type is bool:
            if isinstance(value, bool):
                return value
            if isinstance(value, (int, float)):
                return bool(value)
            s = str(value).strip().lower()
            if s in ("1", "true", "yes", "on", "y"):
                return True
            if s in ("0", "false", "no", "off", "n", ""):
                return False
            raise ValueError(f"Expected a boolean value, got {value!r}")
        if self.field_type == "int" or self.python_type is int:
            if isinstance(value, str) and not value.strip():
                return None
            return int(value)
        if self.field_type == "float" or self.python_type is float:
            if isinstance(value, str) and not value.strip():
                return None
            return float(value)
        return str(value)

    def validate(self, value: Any) -> str | None:
        """Validate ``value`` and return an error message string, or ``None`` if valid."""
        if self.primary_key and self.auto_increment and value is None:
            return None
        is_empty = value is None or (isinstance(value, str) and not value.strip())
        if is_empty:
            if self.required:
                return f"{self.label} is required."
            return None

        if self.field_type == "email" and not _EMAIL_RE.match(str(value).strip()):
            return f"{self.label} must be a valid email address."

        if self.max_length is not None and isinstance(value, str) and len(value) > self.max_length:
            return f"{self.label} must be at most {self.max_length} characters."

        if self.min_value is not None and isinstance(value, (int, float)) and value < self.min_value:
            return f"{self.label} must be at least {self.min_value}."

        if self.max_value is not None and isinstance(value, (int, float)) and value > self.max_value:
            return f"{self.label} must be at most {self.max_value}."

        if self.choices is not None and value not in self.choices:
            allowed = ", ".join(str(c) for c in self.choices)
            return f"{self.label} must be one of: {allowed}."

        return None

    def to_schema(self) -> dict[str, Any]:
        """Return a JSON-serializable schema dictionary for Admin UI and VisualForm."""
        fk_target = None
        if self.foreign_key is not None:
            if isinstance(self.foreign_key, type) and issubclass(self.foreign_key, OxiModel):
                fk_target = f"{self.foreign_key.__table__}.{self.foreign_key.primary_key_name()}"
            else:
                fk_target = str(self.foreign_key)
        default_val = None if (self.default is _MISSING or callable(self.default)) else self.default
        return {
            "name": self.name,
            "field_type": self.field_type,
            "sql_type": self.sql_type(),
            "primary_key": self.primary_key,
            "auto_increment": self.auto_increment,
            "required": self.required,
            "unique": self.unique,
            "nullable": self.nullable,
            "default": default_val,
            "label": self.label,
            "placeholder": self.placeholder,
            "help_text": self.help_text,
            "choices": list(self.choices) if self.choices is not None else None,
            "min_value": self.min_value,
            "max_value": self.max_value,
            "max_length": self.max_length,
            "foreign_key": fk_target,
            "auto_now_add": self.auto_now_add,
            "auto_now": self.auto_now,
            "show_in_list": self.show_in_list,
            "editable": self.editable,
            "searchable": bool(self.searchable),
        }


# ---------------------------------------------------------------------------
# Pluggable DatabaseBackend interface & default SQLite WAL implementation
# ---------------------------------------------------------------------------


class DatabaseBackend:
    """Base async interface for pluggable ``OxiDB`` database engines."""

    name: str = "custom"

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        raise NotImplementedError

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        raise NotImplementedError

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def create_table(self, model_cls: Type["OxiModel"]) -> None:
        raise NotImplementedError

    async def insert(self, model_cls: Type["OxiModel"], data: dict[str, Any]) -> Any:
        raise NotImplementedError

    async def update(self, model_cls: Type["OxiModel"], pk_val: Any, data: dict[str, Any]) -> int:
        raise NotImplementedError

    async def delete(self, model_cls: Type["OxiModel"], pk_val: Any) -> int:
        raise NotImplementedError

    async def select(
        self,
        model_cls: Type["OxiModel"],
        *,
        filters: dict[str, Any] | None = None,
        search: str | None = None,
        order_by: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def count(
        self,
        model_cls: Type["OxiModel"],
        *,
        filters: dict[str, Any] | None = None,
        search: str | None = None,
    ) -> int:
        raise NotImplementedError

    async def close(self) -> None:
        """Release any open connections/resources (called on lifespan shutdown)."""


class SQLiteDatabaseBackend(DatabaseBackend):
    """Zero-dependency SQLite WAL backend using stdlib ``sqlite3``.

    Safe for concurrent ASGI requests via a loop-independent ``threading.Lock``
    and ``asyncio.to_thread``. Supports both file paths (creating parent
    directories automatically) and ``":memory:"``.
    """

    name: str = "sqlite"

    def __init__(self, path: str = "data/app.sqlite") -> None:
        self.path = path
        self._lock = threading.Lock()
        self._memory_conn: sqlite3.Connection | None = None
        if self.path != ":memory:":
            parent = os.path.dirname(os.path.abspath(self.path))
            if parent:
                os.makedirs(parent, exist_ok=True)

    def _connect(self) -> tuple[sqlite3.Connection, bool]:
        if self.path == ":memory:":
            if self._memory_conn is None:
                conn = sqlite3.connect(":memory:", check_same_thread=False)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA foreign_keys=ON;")
                self._memory_conn = conn
            return self._memory_conn, False
        conn = sqlite3.connect(self.path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn, True

    async def _run(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        def _worker():
            with self._lock:
                conn, should_close = self._connect()
                try:
                    result = fn(conn)
                    conn.commit()
                    return result
                finally:
                    if should_close:
                        conn.close()

        return await asyncio.to_thread(_worker)

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        def _op(conn: sqlite3.Connection) -> int:
            cur = conn.execute(sql, tuple(params))
            return cur.rowcount

        return await self._run(_op)

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        def _op(conn: sqlite3.Connection) -> dict[str, Any] | None:
            row = conn.execute(sql, tuple(params)).fetchone()
            return dict(row) if row is not None else None

        return await self._run(_op)

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        def _op(conn: sqlite3.Connection) -> list[dict[str, Any]]:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [dict(r) for r in rows]

        return await self._run(_op)

    @staticmethod
    def _column_def(field: Field) -> str:
        parts = [_safe_ident(field.name), field.sql_type()]
        if field.primary_key:
            parts.append("PRIMARY KEY")
            if field.auto_increment and field.sql_type() == "INTEGER":
                parts.append("AUTOINCREMENT")
        if field.unique and not field.primary_key:
            parts.append("UNIQUE")
        if not field.nullable and not field.primary_key:
            if field.default is not _MISSING and not callable(field.default):
                parts.append("NOT NULL")
        if field.foreign_key is not None:
            if isinstance(field.foreign_key, type) and issubclass(field.foreign_key, OxiModel):
                fk_table = _safe_ident(field.foreign_key.__table__)
                fk_col = _safe_ident(field.foreign_key.primary_key_name())
                parts.append(f"REFERENCES {fk_table}({fk_col})")
            elif isinstance(field.foreign_key, str) and "." in field.foreign_key:
                t_name, c_name = field.foreign_key.split(".", 1)
                parts.append(f"REFERENCES {_safe_ident(t_name)}({_safe_ident(c_name)})")
        return " ".join(parts)

    async def create_table(self, model_cls: Type["OxiModel"]) -> None:
        table = _safe_ident(model_cls.__table__)
        col_defs = [self._column_def(f) for f in model_cls._fields.values()]
        create_sql = f"CREATE TABLE IF NOT EXISTS {table} ({', '.join(col_defs)});"

        def _op(conn: sqlite3.Connection) -> None:
            conn.execute(create_sql)
            # Non-destructive schema sync: add any newly declared columns
            existing = {
                row["name"]
                for row in conn.execute(f"PRAGMA table_info({table});").fetchall()
            }
            for fname, field in model_cls._fields.items():
                if fname not in existing:
                    alter_col = f"{_safe_ident(fname)} {field.sql_type()}"
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {alter_col};")

        await self._run(_op)

    async def insert(self, model_cls: Type["OxiModel"], data: dict[str, Any]) -> Any:
        table = _safe_ident(model_cls.__table__)
        pk_name = model_cls.primary_key_name()
        pk_field = model_cls._fields[pk_name]
        insert_items = {
            k: v for k, v in data.items()
            if not (k == pk_name and pk_field.auto_increment and v is None)
        }
        if not insert_items:
            sql = f"INSERT INTO {table} DEFAULT VALUES;"
            params: tuple[Any, ...] = ()
        else:
            cols = ", ".join(_safe_ident(k) for k in insert_items)
            placeholders = ", ".join("?" for _ in insert_items)
            sql = f"INSERT INTO {table} ({cols}) VALUES ({placeholders});"
            params = tuple(insert_items.values())

        def _op(conn: sqlite3.Connection) -> Any:
            try:
                cur = conn.execute(sql, params)
            except sqlite3.IntegrityError as exc:
                raise ValidationError({"__all__": str(exc)}) from exc
            if pk_field.auto_increment and data.get(pk_name) is None:
                return cur.lastrowid
            return data.get(pk_name)

        return await self._run(_op)

    async def update(self, model_cls: Type["OxiModel"], pk_val: Any, data: dict[str, Any]) -> int:
        table = _safe_ident(model_cls.__table__)
        pk_name = model_cls.primary_key_name()
        update_items = {k: v for k, v in data.items() if k != pk_name}
        if not update_items:
            return 0
        sets = ", ".join(f"{_safe_ident(k)} = ?" for k in update_items)
        sql = f"UPDATE {table} SET {sets} WHERE {_safe_ident(pk_name)} = ?;"
        params = (*update_items.values(), pk_val)

        def _op(conn: sqlite3.Connection) -> int:
            try:
                cur = conn.execute(sql, params)
                return cur.rowcount
            except sqlite3.IntegrityError as exc:
                raise ValidationError({"__all__": str(exc)}) from exc

        return await self._run(_op)

    async def delete(self, model_cls: Type["OxiModel"], pk_val: Any) -> int:
        table = _safe_ident(model_cls.__table__)
        pk_name = model_cls.primary_key_name()
        sql = f"DELETE FROM {table} WHERE {_safe_ident(pk_name)} = ?;"
        return await self.execute(sql, (pk_val,))

    @staticmethod
    def _build_where(
        model_cls: Type["OxiModel"],
        filters: dict[str, Any] | None,
        search: str | None,
    ) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if filters:
            for k, v in filters.items():
                if k not in model_cls._fields:
                    raise ValueError(f"Unknown field {k!r} on model {model_cls.__name__}")
                field = model_cls._fields[k]
                if v is None:
                    clauses.append(f"{_safe_ident(k)} IS NULL")
                else:
                    clauses.append(f"{_safe_ident(k)} = ?")
                    params.append(field.to_db(v))
        if search and search.strip():
            term = f"%{search.strip()}%"
            search_cols = [
                f"{_safe_ident(fname)} LIKE ?"
                for fname, f in model_cls._fields.items()
                if f.searchable
            ]
            if search_cols:
                clauses.append("(" + " OR ".join(search_cols) + ")")
                params.extend([term] * len(search_cols))
        where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        return where_sql, params

    async def select(
        self,
        model_cls: Type["OxiModel"],
        *,
        filters: dict[str, Any] | None = None,
        search: str | None = None,
        order_by: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[dict[str, Any]]:
        table = _safe_ident(model_cls.__table__)
        where_sql, params = self._build_where(model_cls, filters, search)
        order_sql = ""
        if order_by:
            desc = order_by.startswith("-")
            col = order_by[1:] if desc else order_by
            if col not in model_cls._fields:
                raise ValueError(f"Unknown order_by field {col!r} on {model_cls.__name__}")
            order_sql = f" ORDER BY {_safe_ident(col)} {'DESC' if desc else 'ASC'}"
        limit_sql = ""
        if limit is not None:
            limit_sql = " LIMIT ?"
            params.append(int(limit))
            if offset is not None:
                limit_sql += " OFFSET ?"
                params.append(int(offset))
        elif offset is not None:
            limit_sql = " LIMIT -1 OFFSET ?"
            params.append(int(offset))
        sql = f"SELECT * FROM {table}{where_sql}{order_sql}{limit_sql};"
        return await self.fetchall(sql, params)

    async def count(
        self,
        model_cls: Type["OxiModel"],
        *,
        filters: dict[str, Any] | None = None,
        search: str | None = None,
    ) -> int:
        table = _safe_ident(model_cls.__table__)
        where_sql, params = self._build_where(model_cls, filters, search)
        row = await self.fetchone(f"SELECT COUNT(*) AS cnt FROM {table}{where_sql};", params)
        return int(row["cnt"]) if row else 0

    async def close(self) -> None:
        with self._lock:
            if self._memory_conn is not None:
                self._memory_conn.close()
                self._memory_conn = None


def resolve_database_backend(
    spec: str | DatabaseBackend | None,
    *,
    options: dict[str, Any] | None = None,
) -> DatabaseBackend:
    """Resolve a database path, backend name, ``"module:attr"`` path, or instance.

    * ``None`` -> :class:`SQLiteDatabaseBackend` at ``"data/app.sqlite"``.
    * ``"sqlite"`` -> :class:`SQLiteDatabaseBackend` using ``options["path"]``.
    * ``"sqlite:///path/to.db"`` or any file path / ``":memory:"`` -> :class:`SQLiteDatabaseBackend`.
    * ``"module:attr"`` -> custom :class:`DatabaseBackend` subclass, instance, or factory.
    """
    if isinstance(spec, DatabaseBackend):
        return spec
    opts = dict(options or {})
    if spec is None:
        return SQLiteDatabaseBackend(path=opts.pop("path", "data/app.sqlite"))
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError(f"Invalid database backend spec: {spec!r}")
    raw = spec.strip()
    low = raw.lower()
    if low == "sqlite":
        return SQLiteDatabaseBackend(path=opts.pop("path", "data/app.sqlite"))
    if low.startswith("sqlite:///"):
        return SQLiteDatabaseBackend(path=raw[len("sqlite:///"):])
    if raw == ":memory:" or raw.endswith((".sqlite", ".sqlite3", ".db")) or os.path.sep in raw:
        return SQLiteDatabaseBackend(path=raw)
    if ":" in raw:
        mod_name, attr_name = raw.split(":", 1)
        mod = importlib.import_module(mod_name.strip())
        target = getattr(mod, attr_name.strip())
        if isinstance(target, DatabaseBackend):
            return target
        if callable(target):
            inst = target(**opts)
            if not isinstance(inst, DatabaseBackend):
                raise ValueError(f"Custom database backend '{raw}' must return a DatabaseBackend.")
            return inst
    raise ValueError(f"Unknown database backend {spec!r}. Pass a SQLite path, DatabaseBackend, or 'module:attr'.")


class OxiDB:
    """High-level database registry and lifecycle manager for :class:`OxiModel` classes.

    Example:
        .. code-block:: python

            from oxi.model import OxiDB, OxiModel, Field

            db = OxiDB("data/app.sqlite")
            db.bind(app)  # creates tables on startup, closes cleanly on shutdown
    """

    def __init__(
        self,
        backend: str | DatabaseBackend | None = "data/app.sqlite",
        *,
        options: dict[str, Any] | None = None,
    ) -> None:
        self.backend: DatabaseBackend = resolve_database_backend(backend, options=options)
        self.models: list[Type[OxiModel]] = []

    def register(self, model_cls: Type[TModel]) -> Type[TModel]:
        """Bind ``model_cls`` to this database and track it for ``create_tables()``."""
        model_cls.__db__ = self
        if model_cls not in self.models:
            self.models.append(model_cls)
        return model_cls

    async def create_tables(self, models: Sequence[Type["OxiModel"]] | None = None) -> None:
        """Create (or migrate) tables for ``models`` (or all registered models)."""
        targets = list(models) if models is not None else list(self.models)
        for model_cls in targets:
            if model_cls.__db__ is None:
                model_cls.__db__ = self
            await self.backend.create_table(model_cls)

    def bind(self, app: Any, models: Sequence[Type["OxiModel"]] | None = None) -> "OxiDB":
        """Register lifespan startup/shutdown hooks on an ``OxiApp`` instance."""
        if models:
            for m in models:
                self.register(m)
        if hasattr(app, "on_startup"):
            @app.on_startup
            async def _oxi_db_startup():
                await self.create_tables()
        if hasattr(app, "on_shutdown"):
            @app.on_shutdown
            async def _oxi_db_shutdown():
                await self.close()
        return self

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        return await self.backend.execute(sql, params)

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        return await self.backend.fetchone(sql, params)

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        return await self.backend.fetchall(sql, params)

    async def close(self) -> None:
        await self.backend.close()


# ---------------------------------------------------------------------------
# OxiModel metaclass & base class
# ---------------------------------------------------------------------------


class OxiModelMeta(type):
    _fields: dict[str, Field]
    __table__: str

    def __new__(mcs, name: str, bases: tuple[type, ...], namespace: dict[str, Any]):
        cls = super().__new__(mcs, name, bases, namespace)
        if name == "OxiModel" and not bases:
            cls._fields = {}
            return cls

        annotations: dict[str, Any] = {}
        inherited_fields: dict[str, Field] = {}
        for base in reversed(bases):
            if hasattr(base, "_fields"):
                inherited_fields.update(base._fields)
            annotations.update(getattr(base, "__annotations__", {}))
        annotations.update(namespace.get("__annotations__", {}))

        fields: dict[str, Field] = dict(inherited_fields)

        # Collect declared Field instances and plain annotated attributes
        seen_names: list[str] = []
        for k in list(annotations.keys()) + list(namespace.keys()):
            if k.startswith("_") or k in seen_names:
                continue
            val = namespace.get(k, _MISSING)
            if isinstance(val, Field):
                seen_names.append(k)
                val.bind(k, annotations.get(k))
                fields[k] = val
            elif k in annotations and not callable(val) and not isinstance(val, (classmethod, staticmethod, property)):
                seen_names.append(k)
                f = Field(default=val)
                f.bind(k, annotations[k])
                fields[k] = f

        # Auto-add integer autoincrement 'id' PK if none was declared
        if not any(f.primary_key for f in fields.values()):
            pk = Field(primary_key=True, auto_increment=True, label="ID")
            pk.bind("id", int)
            fields = {"id": pk, **fields}

        cls._fields = fields
        if "__table__" not in namespace or not namespace["__table__"]:
            cls.__table__ = f"{name.lower()}s"

        db = getattr(cls, "__db__", None)
        if isinstance(db, OxiDB):
            db.register(cls)  # type: ignore[arg-type]

        return cls


class OxiModel(metaclass=OxiModelMeta):
    """Declarative async model base class backed by :class:`OxiDB`.

    Subclass ``OxiModel`` and declare fields using :class:`Field` or plain
    Python type annotations. If no primary key is declared, an auto-incrementing
    integer ``id`` field is added automatically.
    """

    __db__: OxiDB | None = None
    __table__: str = ""
    _fields: dict[str, Field] = {}

    def __init__(self, **kwargs: Any) -> None:
        for fname, field in self._fields.items():
            if fname in kwargs:
                setattr(self, fname, field.coerce(kwargs[fname]))
            else:
                setattr(self, fname, field.get_default())

    def __repr__(self) -> str:
        pk = self.primary_key_name()
        return f"<{self.__class__.__name__} {pk}={getattr(self, pk, None)!r}>"

    @classmethod
    def _require_db(cls) -> OxiDB:
        if cls.__db__ is None:
            raise RuntimeError(
                f"Model {cls.__name__} has no __db__ configured. "
                f"Set __db__ = OxiDB(...) or call db.register({cls.__name__})."
            )
        return cls.__db__

    @classmethod
    def primary_key_name(cls) -> str:
        for fname, f in cls._fields.items():
            if f.primary_key:
                return fname
        return "id"

    @classmethod
    def fields(cls) -> dict[str, Field]:
        """Return the ordered mapping of field names to :class:`Field` definitions."""
        return dict(cls._fields)

    @classmethod
    def schema(cls) -> dict[str, Any]:
        """Return a JSON-serializable schema descriptor for Admin UI and VisualForm."""
        return {
            "model": cls.__name__,
            "table": cls.__table__,
            "primary_key": cls.primary_key_name(),
            "fields": [f.to_schema() for f in cls._fields.values()],
        }

    @classmethod
    async def create_table(cls) -> None:
        """Create (or migrate) this model's table in its configured :class:`OxiDB`."""
        await cls._require_db().backend.create_table(cls)

    @classmethod
    def _from_row(cls: Type[TModel], row: dict[str, Any]) -> TModel:
        obj = cls.__new__(cls)
        for fname, field in cls._fields.items():
            raw = row.get(fname)
            setattr(obj, fname, field.from_db(raw))
        return obj

    def validate(self) -> dict[str, str]:
        """Validate all field values on this instance and return any errors."""
        errors: dict[str, str] = {}
        for fname, field in self._fields.items():
            val = getattr(self, fname, None)
            err = field.validate(val)
            if err:
                errors[fname] = err
        return errors

    def to_dict(self, *, exclude: Sequence[str] | set[str] | None = None) -> dict[str, Any]:
        """Serialize this model instance into a plain JSON-friendly dictionary."""
        skip = set(exclude or ())
        return {
            fname: getattr(self, fname, None)
            for fname in self._fields
            if fname not in skip
        }

    @classmethod
    def from_form(
        cls: Type[TModel],
        form_data: dict[str, Any],
        *,
        partial: bool = False,
    ) -> dict[str, Any]:
        """Coerce and validate an HTML form dictionary (e.g. ``app.form``) for this model.

        Returns a clean dict of field values ready for :meth:`create` or
        :meth:`update`, or raises :class:`ValidationError` with field-level errors.
        """
        cleaned: dict[str, Any] = {}
        errors: dict[str, str] = {}
        for fname, field in cls._fields.items():
            if not field.editable:
                continue
            if fname not in form_data:
                if field.field_type == "bool" and not partial:
                    # Unchecked HTML checkbox is omitted from form submissions
                    cleaned[fname] = False
                elif not partial:
                    default_val = field.get_default()
                    err = field.validate(default_val)
                    if err:
                        errors[fname] = err
                    elif default_val is not None:
                        cleaned[fname] = default_val
                continue
            try:
                val = field.coerce(form_data[fname])
            except (ValueError, TypeError) as exc:
                errors[fname] = f"{field.label}: {exc}"
                continue
            err = field.validate(val)
            if err:
                errors[fname] = err
            else:
                cleaned[fname] = val
        if errors:
            raise ValidationError(errors)
        return cleaned

    @classmethod
    async def create(cls: Type[TModel], **kwargs: Any) -> TModel:
        """Validate, insert, and return a new persisted model instance."""
        instance = cls(**kwargs)
        await instance.save(force_insert=True)
        return instance

    async def save(self, *, force_insert: bool = False) -> "OxiModel":
        """Insert or update this model instance in the database."""
        db = self._require_db()
        pk_name = self.primary_key_name()
        pk_val = getattr(self, pk_name, None)
        is_insert = force_insert or pk_val is None

        for fname, field in self._fields.items():
            if field.auto_now:
                setattr(self, fname, _today_iso() if field.field_type == "date" else _now_iso())
            elif is_insert and field.auto_now_add and getattr(self, fname, None) is None:
                setattr(self, fname, _today_iso() if field.field_type == "date" else _now_iso())

        errors = self.validate()
        if errors:
            raise ValidationError(errors)

        db_data = {
            fname: field.to_db(getattr(self, fname, None))
            for fname, field in self._fields.items()
        }

        if is_insert:
            new_pk = await db.backend.insert(self.__class__, db_data)
            setattr(self, pk_name, self._fields[pk_name].from_db(new_pk))
        else:
            await db.backend.update(self.__class__, self._fields[pk_name].to_db(pk_val), db_data)
        return self

    async def update(self, **kwargs: Any) -> "OxiModel":
        """Update specified fields on this instance, validate, and persist."""
        for k, v in kwargs.items():
            if k not in self._fields:
                raise ValueError(f"Unknown field {k!r} on {self.__class__.__name__}")
            setattr(self, k, self._fields[k].coerce(v))
        await self.save(force_insert=False)
        return self

    async def delete(self) -> int:
        """Delete this instance from the database by primary key."""
        db = self._require_db()
        pk_name = self.primary_key_name()
        pk_val = getattr(self, pk_name, None)
        if pk_val is None:
            return 0
        return await db.backend.delete(self.__class__, self._fields[pk_name].to_db(pk_val))

    @classmethod
    async def get(cls: Type[TModel], pk: Any) -> TModel | None:
        """Fetch a single record by primary key, or ``None`` if not found."""
        pk_name = cls.primary_key_name()
        rows = await cls._require_db().backend.select(cls, filters={pk_name: pk}, limit=1)
        return cls._from_row(rows[0]) if rows else None

    @classmethod
    async def get_by(cls: Type[TModel], **filters: Any) -> TModel | None:
        """Fetch the first record matching ``filters``, or ``None``."""
        rows = await cls._require_db().backend.select(cls, filters=filters, limit=1)
        return cls._from_row(rows[0]) if rows else None

    @classmethod
    async def all(
        cls: Type[TModel],
        *,
        order_by: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[TModel]:
        """Return all records (optionally ordered and paginated)."""
        rows = await cls._require_db().backend.select(
            cls, order_by=order_by, limit=limit, offset=offset
        )
        return [cls._from_row(r) for r in rows]

    @classmethod
    async def filter(
        cls: Type[TModel],
        *,
        search: str | None = None,
        order_by: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
        **where: Any,
    ) -> list[TModel]:
        """Return records matching exact ``where`` filters and optional ``search`` text."""
        rows = await cls._require_db().backend.select(
            cls,
            filters=where or None,
            search=search,
            order_by=order_by,
            limit=limit,
            offset=offset,
        )
        return [cls._from_row(r) for r in rows]

    @classmethod
    async def count(cls, *, search: str | None = None, **where: Any) -> int:
        """Count records matching optional ``where`` filters and ``search`` text."""
        return await cls._require_db().backend.count(
            cls, filters=where or None, search=search
        )
