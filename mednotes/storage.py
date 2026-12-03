"""SQLite storage, authentication and portable backups."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime
from pathlib import Path


FIELDS = (
    "complaints", "disease_history", "life_history", "objective_status",
    "status_localis", "examinations", "diagnoses", "exam_plan",
    "treatment_plan", "conclusion", "recommendations", "sick_leave",
)
SCHEMA_VERSION = 1


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def password_hash(secret: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(secret.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return f"scrypt$16384${salt.hex()}${digest.hex()}"


def verify_hash(secret: str, encoded: str | None) -> bool:
    if not encoded:
        return False
    try:
        scheme, cost, salt, digest = encoded.split("$")
        if scheme != "scrypt" or int(cost) != 16384:
            return False
        candidate = hashlib.scrypt(secret.encode("utf-8"), salt=bytes.fromhex(salt), n=int(cost), r=8, p=1)
        return hmac.compare_digest(candidate, bytes.fromhex(digest))
    except (ValueError, TypeError):
        return False


class Store:
    def __init__(self, base: Path):
        self.base = Path(base)
        self.base.mkdir(parents=True, exist_ok=True)
        self.attachments = self.base / "attachments"
        self.attachments.mkdir(exist_ok=True)
        self.db_path = self.base / "mednotes.sqlite3"
        self._connect()
        self._migrate()

    def _connect(self):
        self.db = sqlite3.connect(self.db_path)
        self.db.row_factory = sqlite3.Row
        self.db.create_function("ucontains", 2, lambda text, needle: bool(text and needle.casefold() in text.casefold()), deterministic=True)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA busy_timeout=5000")

    def _migrate(self):
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError("База создана более новой версией программы")
        if version == 0:
            with self.db:
                self.db.executescript("""
                    CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                    CREATE TABLE patients(
                        id INTEGER PRIMARY KEY, full_name TEXT NOT NULL,
                        birth_date TEXT NOT NULL, emr_number TEXT UNIQUE,
                        phone TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
                        last_opened TEXT NOT NULL DEFAULT ''
                    );
                    CREATE TABLE visits(
                        id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
                        visited_at TEXT NOT NULL, visit_type TEXT NOT NULL,
                        complaints TEXT NOT NULL DEFAULT '', disease_history TEXT NOT NULL DEFAULT '',
                        life_history TEXT NOT NULL DEFAULT '', objective_status TEXT NOT NULL DEFAULT '',
                        status_localis TEXT NOT NULL DEFAULT '', examinations TEXT NOT NULL DEFAULT '',
                        diagnoses TEXT NOT NULL DEFAULT '', exam_plan TEXT NOT NULL DEFAULT '',
                        treatment_plan TEXT NOT NULL DEFAULT '', conclusion TEXT NOT NULL DEFAULT '',
                        recommendations TEXT NOT NULL DEFAULT '', sick_leave TEXT NOT NULL DEFAULT '',
                        updated_at TEXT NOT NULL
                    );
                    CREATE INDEX visits_patient_date ON visits(patient_id, visited_at DESC, id DESC);
                    CREATE TABLE templates(
                        id INTEGER PRIMARY KEY, title TEXT NOT NULL, section TEXT,
                        shortcut TEXT UNIQUE, body TEXT NOT NULL
                    );
                    CREATE TABLE files(
                        id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
                        visit_id INTEGER REFERENCES visits(id) ON DELETE CASCADE,
                        original_name TEXT NOT NULL, stored_name TEXT NOT NULL UNIQUE,
                        added_at TEXT NOT NULL
                    );
                    PRAGMA user_version=1;
                """)
                self.db.executemany(
                    "INSERT INTO templates(title,section,shortcut,body) VALUES(?,?,?,?)",
                    [
                        ("Вредные привычки", "life_history", "прив", "Вредные привычки: отрицает."),
                        ("Аллергоанамнез", "life_history", "алл", "Аллергоанамнез: не отягощён."),
                        ("Эпидемиологический анамнез", "life_history", "эпид", "Эпидемиологический анамнез: без особенностей."),
                        ("Общее состояние", "objective_status", "сост", "Общее состояние удовлетворительное."),
                    ],
                )

    def close(self):
        self.db.close()

    def setting(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_setting(self, key: str, value: str):
        with self.db:
            self.db.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def create_credentials(self, password: str) -> str:
        if self.setting("password"):
            raise ValueError("Пароль уже задан")
        code = secrets.token_hex(16).upper()
        with self.db:
            self.db.execute("INSERT INTO settings VALUES('password',?)", (password_hash(password),))
            self.db.execute("INSERT INTO settings VALUES('recovery',?)", (password_hash(code),))
        return code

    def authenticate(self, secret: str, recovery: bool = False) -> bool:
        return verify_hash(secret.strip() if recovery else secret, self.setting("recovery" if recovery else "password"))

    def change_password(self, password: str, rotate_recovery: bool = False) -> str | None:
        code = secrets.token_hex(16).upper() if rotate_recovery else None
        with self.db:
            self.db.execute("UPDATE settings SET value=? WHERE key='password'", (password_hash(password),))
            if code:
                self.db.execute("UPDATE settings SET value=? WHERE key='recovery'", (password_hash(code),))
        return code

    def patient(self, patient_id: int):
        return self.db.execute("SELECT * FROM patients WHERE id=?", (patient_id,)).fetchone()

    def save_patient(self, patient_id: int | None, full_name: str, birth_date: str, emr_number: str, phone: str, note: str) -> int:
        full_name = full_name.strip()
        if not full_name:
            raise ValueError("Укажите ФИО")
        try:
            datetime.strptime(birth_date, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Дата рождения должна быть в формате ГГГГ-ММ-ДД") from None
        if birth_date > datetime.now().strftime("%Y-%m-%d"):
            raise ValueError("Дата рождения не может быть в будущем")
        emr_number = emr_number.strip() or None
        with self.db:
            if patient_id is None:
                cur = self.db.execute("INSERT INTO patients(full_name,birth_date,emr_number,phone,note,last_opened) VALUES(?,?,?,?,?,?)", (full_name, birth_date, emr_number, phone.strip(), note.strip(), now()))
                return cur.lastrowid
            self.db.execute("UPDATE patients SET full_name=?,birth_date=?,emr_number=?,phone=?,note=? WHERE id=?", (full_name, birth_date, emr_number, phone.strip(), note.strip(), patient_id))
        return patient_id

    def touch_patient(self, patient_id: int):
        with self.db:
            self.db.execute("UPDATE patients SET last_opened=? WHERE id=?", (now(), patient_id))

    def search_patients(self, query: str, limit: int = 100):
        words = query.strip().split()
        if not words:
            return self.db.execute("SELECT * FROM patients ORDER BY last_opened DESC,id DESC LIMIT ?", (limit,)).fetchall()
        # SQLite LIKE ignores case only for ASCII. The Unicode function also handles Cyrillic.
        where = []
        args = []
        for word in words:
            clauses = ["ucontains(p.full_name, ?)", "ucontains(p.emr_number, ?)", "ucontains(p.note, ?)"]
            clauses += [f"ucontains(v.{field}, ?)" for field in FIELDS]
            where.append("(" + " OR ".join(clauses) + ")")
            args.extend([word] * len(clauses))
        sql = "SELECT DISTINCT p.* FROM patients p LEFT JOIN visits v ON v.patient_id=p.id WHERE " + " AND ".join(where) + " ORDER BY p.last_opened DESC,p.id DESC LIMIT ?"
        return self.db.execute(sql, (*args, limit)).fetchall()

    def visits(self, patient_id: int):
        return self.db.execute("SELECT id,visited_at,visit_type,diagnoses,conclusion FROM visits WHERE patient_id=? ORDER BY visited_at DESC,id DESC", (patient_id,)).fetchall()

    def visit(self, visit_id: int):
        return self.db.execute("SELECT * FROM visits WHERE id=?", (visit_id,)).fetchone()

    def latest_visit(self, patient_id: int):
        return self.db.execute("SELECT * FROM visits WHERE patient_id=? ORDER BY visited_at DESC,id DESC LIMIT 1", (patient_id,)).fetchone()

    def save_visit(self, visit_id: int | None, patient_id: int, visited_at: str, visit_type: str, values: dict) -> int:
        try:
            datetime.strptime(visited_at, "%Y-%m-%d %H:%M")
        except ValueError:
            raise ValueError("Дата и время приёма: ГГГГ-ММ-ДД ЧЧ:ММ") from None
        if not self.patient(patient_id):
            raise ValueError("Пациент не найден")
        data = [str(values.get(field, "")) for field in FIELDS]
        with self.db:
            if visit_id is None:
                columns = ",".join(FIELDS)
                placeholders = ",".join("?" for _ in FIELDS)
                cur = self.db.execute(f"INSERT INTO visits(patient_id,visited_at,visit_type,{columns},updated_at) VALUES(?,?,?,{placeholders},?)", (patient_id, visited_at, visit_type.strip(), *data, now()))
                return cur.lastrowid
            existing = self.visit(visit_id)
            if not existing or existing["patient_id"] != patient_id:
                raise ValueError("Приём не найден")
            assignments = ",".join(f"{field}=?" for field in FIELDS)
            self.db.execute(f"UPDATE visits SET visited_at=?,visit_type=?,{assignments},updated_at=? WHERE id=?", (visited_at, visit_type.strip(), *data, now(), visit_id))
        return visit_id

    def delete_visit(self, visit_id: int):
        files = self.db.execute("SELECT stored_name FROM files WHERE visit_id=?", (visit_id,)).fetchall()
        with self.db:
            self.db.execute("DELETE FROM visits WHERE id=?", (visit_id,))
        for row in files:
            (self.attachments / row[0]).unlink(missing_ok=True)

    def templates(self, section: str | None = None):
        if section:
            return self.db.execute("SELECT * FROM templates WHERE section IS NULL OR section=? ORDER BY title", (section,)).fetchall()
        return self.db.execute("SELECT * FROM templates ORDER BY title").fetchall()

    def save_template(self, template_id: int | None, title: str, section: str | None, shortcut: str, body: str):
        if not title.strip() or not body.strip():
            raise ValueError("Укажите название и текст заготовки")
        if section and section not in FIELDS:
            raise ValueError("Неизвестный раздел")
        with self.db:
            if template_id:
                self.db.execute("UPDATE templates SET title=?,section=?,shortcut=?,body=? WHERE id=?", (title.strip(), section, shortcut.strip() or None, body, template_id))
            else:
                self.db.execute("INSERT INTO templates(title,section,shortcut,body) VALUES(?,?,?,?)", (title.strip(), section, shortcut.strip() or None, body))

    def delete_template(self, template_id: int):
        with self.db:
            self.db.execute("DELETE FROM templates WHERE id=?", (template_id,))

    def add_file(self, patient_id: int, visit_id: int | None, source: Path):
        source = Path(source)
        if not source.is_file():
            raise ValueError("Файл не найден")
        if visit_id and (not self.visit(visit_id) or self.visit(visit_id)["patient_id"] != patient_id):
            raise ValueError("Приём не найден")
        stored = secrets.token_hex(16) + source.suffix.lower()
        destination = self.attachments / stored
        shutil.copy2(source, destination)
        try:
            with self.db:
                self.db.execute("INSERT INTO files(patient_id,visit_id,original_name,stored_name,added_at) VALUES(?,?,?,?,?)", (patient_id, visit_id, source.name, stored, now()))
        except Exception:
            destination.unlink(missing_ok=True)
            raise

    def files(self, patient_id: int, visit_id: int | None = None):
        if visit_id is None:
            return self.db.execute("SELECT * FROM files WHERE patient_id=? AND visit_id IS NULL ORDER BY id DESC", (patient_id,)).fetchall()
        return self.db.execute("SELECT * FROM files WHERE patient_id=? AND visit_id=? ORDER BY id DESC", (patient_id, visit_id)).fetchall()

    def delete_file(self, file_id: int):
        row = self.db.execute("SELECT stored_name FROM files WHERE id=?", (file_id,)).fetchone()
        if not row:
            return
        with self.db:
            self.db.execute("DELETE FROM files WHERE id=?", (file_id,))
        (self.attachments / row[0]).unlink(missing_ok=True)

    def backup(self, target: Path):
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as temp:
            snapshot = Path(temp) / "mednotes.sqlite3"
            with closing(sqlite3.connect(snapshot)) as out:
                self.db.backup(out)
            descriptor, staged_name = tempfile.mkstemp(prefix=".mednotes-", suffix=".zip", dir=target.parent)
            os.close(descriptor)
            staged = Path(staged_name)
            try:
                with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED) as archive:
                    archive.write(snapshot, "mednotes.sqlite3")
                    for file in self.attachments.iterdir():
                        if file.is_file():
                            archive.write(file, "attachments/" + file.name)
                os.replace(staged, target)
            finally:
                staged.unlink(missing_ok=True)
        self.set_setting("last_backup", now())

    def restore(self, source: Path):
        with tempfile.TemporaryDirectory(dir=self.base) as temp:
            stage = Path(temp)
            with zipfile.ZipFile(source) as archive:
                names = archive.namelist()
                if "mednotes.sqlite3" not in names or len(names) != len(set(names)):
                    raise ValueError("Некорректная резервная копия")
                for info in archive.infolist():
                    parts = Path(info.filename).parts
                    if info.file_size > 2_000_000_000 or not parts or (parts[0] != "mednotes.sqlite3" and (len(parts) != 2 or parts[0] != "attachments")) or ".." in parts or info.filename.startswith("/"):
                        raise ValueError("Некорректное содержимое копии")
                archive.extractall(stage)
            candidate = stage / "mednotes.sqlite3"
            with closing(sqlite3.connect(f"file:{candidate}?mode=ro", uri=True)) as db:
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("База в копии повреждена")
                if db.execute("PRAGMA user_version").fetchone()[0] > SCHEMA_VERSION:
                    raise ValueError("Копия создана более новой версией программы")
                for table in ("settings", "patients", "visits", "templates", "files"):
                    db.execute(f"SELECT 1 FROM {table} LIMIT 1")
            old_db = stage / "old.sqlite3"
            old_files = stage / "old_attachments"
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.close()
            for suffix in ("-wal", "-shm"):
                Path(str(self.db_path) + suffix).unlink(missing_ok=True)
            old_db_moved = False
            old_files_moved = False
            new_db_installed = False
            try:
                os.replace(self.db_path, old_db)
                old_db_moved = True
                os.replace(self.attachments, old_files)
                old_files_moved = True
                os.replace(candidate, self.db_path)
                new_db_installed = True
                restored_files = stage / "attachments"
                if restored_files.exists():
                    os.replace(restored_files, self.attachments)
                else:
                    self.attachments.mkdir()
                self._connect()
                self._migrate()
            except Exception:
                try:
                    self.db.close()
                except Exception:
                    pass
                for suffix in ("-wal", "-shm"):
                    Path(str(self.db_path) + suffix).unlink(missing_ok=True)
                if new_db_installed and self.db_path.exists():
                    self.db_path.unlink()
                if old_db_moved:
                    os.replace(old_db, self.db_path)
                if old_files_moved and self.attachments.exists():
                    shutil.rmtree(self.attachments)
                if old_files_moved:
                    os.replace(old_files, self.attachments)
                self._connect()
                raise
