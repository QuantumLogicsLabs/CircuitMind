"""Local SQLite project library with immutable revision snapshots."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from utils.circuit_schema import validate_circuit

class ProjectStore:
    def __init__(self, path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
                CREATE TABLE IF NOT EXISTS revisions (
                id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                payload TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db: yield db
        finally: db.close()

    def save(self, name, circuit):
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
            raise ValueError('Project name must be 1–100 characters.')
        payload = json.dumps(validate_circuit(circuit), allow_nan=False)
        if len(payload.encode()) > 1_000_000: raise ValueError('Project exceeds 1 MB.')
        with self.connect() as db:
            db.execute('INSERT OR IGNORE INTO projects(name) VALUES (?)', (name.strip(),))
            project = db.execute('SELECT id FROM projects WHERE name=?', (name.strip(),)).fetchone()[0]
            return db.execute('INSERT INTO revisions(project_id,payload) VALUES (?,?)', (project,payload)).lastrowid

    def projects(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT p.id,p.name,COUNT(r.id) AS revisions,MAX(r.created) AS updated FROM projects p JOIN revisions r ON p.id=r.project_id GROUP BY p.id ORDER BY MAX(r.id) DESC')]

    def revisions(self, project_id):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT id,created FROM revisions WHERE project_id=? ORDER BY id DESC',(project_id,))]

    def load(self, revision_id):
        with self.connect() as db:
            row = db.execute('SELECT payload FROM revisions WHERE id=?',(revision_id,)).fetchone()
        if row is None: raise ValueError('Revision not found.')
        return validate_circuit(json.loads(row[0]))
