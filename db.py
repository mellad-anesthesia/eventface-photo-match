"""تخزين SQLite: أحداث، صور، وجوه (بصمات)، مهام فهرسة، جلسات بحث."""
import json
import os
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS events(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  source_kind TEXT NOT NULL,
  source_ref TEXT NOT NULL,
  threshold REAL NOT NULL DEFAULT 0.40,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS photos(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT NOT NULL,
  source_id TEXT NOT NULL,
  name TEXT NOT NULL,
  width INTEGER,
  height INTEGER,
  n_faces INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'ok',
  error TEXT,
  UNIQUE(event_id, source_id)
);
CREATE INDEX IF NOT EXISTS photos_event ON photos(event_id);
CREATE TABLE IF NOT EXISTS faces(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  photo_id INTEGER NOT NULL,
  event_id TEXT NOT NULL,
  box TEXT NOT NULL,
  det_score REAL NOT NULL,
  emb BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS faces_event ON faces(event_id);
CREATE INDEX IF NOT EXISTS faces_photo ON faces(photo_id);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT NOT NULL,
  state TEXT NOT NULL,
  total INTEGER NOT NULL DEFAULT 0,
  done INTEGER NOT NULL DEFAULT 0,
  faces INTEGER NOT NULL DEFAULT 0,
  skipped INTEGER NOT NULL DEFAULT 0,
  errors INTEGER NOT NULL DEFAULT 0,
  message TEXT,
  started_at REAL,
  finished_at REAL
);
CREATE INDEX IF NOT EXISTS jobs_event ON jobs(event_id);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY,
  event_id TEXT NOT NULL,
  photo_ids TEXT NOT NULL,
  expires REAL NOT NULL
);
"""


class _ClosingConnection(sqlite3.Connection):
    """`with conn:` يثبّت المعاملة فقط ولا يغلق الاتصال؛ نغلقه هنا فوراً."""

    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


class DB:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)
            try:
                c.execute("PRAGMA journal_mode=WAL")
            except sqlite3.Error:
                pass

    def _conn(self):
        c = sqlite3.connect(self.path, timeout=30, factory=_ClosingConnection)
        c.row_factory = sqlite3.Row
        return c

    # ---------- events ----------
    def create_event(self, event_id, name, kind, ref, threshold):
        with self._conn() as c:
            c.execute("INSERT INTO events(id,name,source_kind,source_ref,threshold,created_at) VALUES(?,?,?,?,?,?)",
                      (event_id, name, kind, ref, float(threshold), time.time()))

    def get_event(self, event_id):
        with self._conn() as c:
            row = c.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
        return dict(row) if row else None

    def list_events(self):
        with self._conn() as c:
            rows = c.execute(
                "SELECT e.*, "
                " (SELECT COUNT(*) FROM photos p WHERE p.event_id=e.id) AS photos, "
                " (SELECT COUNT(*) FROM faces f WHERE f.event_id=e.id) AS faces "
                "FROM events e ORDER BY e.created_at DESC").fetchall()
        return [dict(r) for r in rows]

    def delete_event(self, event_id):
        with self._conn() as c:
            c.execute("DELETE FROM faces WHERE event_id=?", (event_id,))
            c.execute("DELETE FROM photos WHERE event_id=?", (event_id,))
            c.execute("DELETE FROM jobs WHERE event_id=?", (event_id,))
            c.execute("DELETE FROM events WHERE id=?", (event_id,))

    def set_threshold(self, event_id, value):
        with self._conn() as c:
            c.execute("UPDATE events SET threshold=? WHERE id=?", (float(value), event_id))


    def update_site(self, event_id, name, kind, ref, threshold):
        with self._conn() as c:
            c.execute("UPDATE events SET name=?, source_kind=?, source_ref=?, threshold=? WHERE id=?",
                      (name, kind, ref, float(threshold), event_id))

    def count_photos(self, event_id):
        with self._conn() as c:
            return int(c.execute("SELECT COUNT(*) AS n FROM photos WHERE event_id=?", (event_id,)).fetchone()["n"])

    def count_faces(self, event_id):
        with self._conn() as c:
            return int(c.execute("SELECT COUNT(*) AS n FROM faces WHERE event_id=?", (event_id,)).fetchone()["n"])

    # ---------- photos / faces ----------
    def photo_status(self, event_id, source_id):
        with self._conn() as c:
            row = c.execute("SELECT status FROM photos WHERE event_id=? AND source_id=?",
                            (event_id, source_id)).fetchone()
        return row["status"] if row else None

    def upsert_photo(self, event_id, source_id, name, width, height, n_faces, status="ok", error=None):
        with self._conn() as c:
            c.execute(
                "INSERT INTO photos(event_id,source_id,name,width,height,n_faces,status,error) "
                "VALUES(?,?,?,?,?,?,?,?) "
                "ON CONFLICT(event_id,source_id) DO UPDATE SET name=excluded.name, width=excluded.width, "
                "height=excluded.height, n_faces=excluded.n_faces, status=excluded.status, error=excluded.error",
                (event_id, source_id, name, width, height, int(n_faces), status, error))
            row = c.execute("SELECT id FROM photos WHERE event_id=? AND source_id=?",
                            (event_id, source_id)).fetchone()
        return int(row["id"])

    def replace_faces(self, photo_id, event_id, faces):
        """faces: قائمة (Face, embedding)."""
        with self._conn() as c:
            c.execute("DELETE FROM faces WHERE photo_id=?", (photo_id,))
            for face, emb in faces:
                c.execute("INSERT INTO faces(photo_id,event_id,box,det_score,emb) VALUES(?,?,?,?,?)",
                          (photo_id, event_id, json.dumps([round(v, 1) for v in face.box]),
                           float(face.score), emb.astype("float32").tobytes()))

    def prune_photos(self, event_id, keep_source_ids):
        keep = set(keep_source_ids)
        with self._conn() as c:
            rows = c.execute("SELECT id, source_id FROM photos WHERE event_id=?", (event_id,)).fetchall()
            gone = [r["id"] for r in rows if r["source_id"] not in keep]
            for pid in gone:
                c.execute("DELETE FROM faces WHERE photo_id=?", (pid,))
                c.execute("DELETE FROM photos WHERE id=?", (pid,))
        return gone

    def photo(self, photo_id):
        with self._conn() as c:
            row = c.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()
        return dict(row) if row else None

    def photos_by_ids(self, ids):
        if not ids:
            return []
        q = ",".join("?" * len(ids))
        with self._conn() as c:
            rows = c.execute("SELECT * FROM photos WHERE id IN (%s)" % q, tuple(ids)).fetchall()
        return {int(r["id"]): dict(r) for r in rows}

    def event_embeddings(self, event_id):
        """(photo_ids[], matrix Nx128, boxes[]) لكل وجه في الحفل."""
        with self._conn() as c:
            rows = c.execute("SELECT photo_id, box, det_score, emb FROM faces WHERE event_id=?",
                             (event_id,)).fetchall()
        pids, boxes, vecs = [], [], []
        for r in rows:
            pids.append(int(r["photo_id"]))
            boxes.append(r["box"])
            vecs.append(r["emb"])
        import numpy as np
        mat = (np.frombuffer(b"".join(vecs), dtype=np.float32).reshape(len(vecs), -1)
               if vecs else np.zeros((0, 128), dtype=np.float32))
        return pids, mat, boxes

    # ---------- jobs ----------
    def create_job(self, event_id):
        with self._conn() as c:
            cur = c.execute("INSERT INTO jobs(event_id,state,started_at) VALUES(?,?,?)",
                            (event_id, "running", time.time()))
            return int(cur.lastrowid)

    def update_job(self, job_id, **kw):
        if not kw:
            return
        keys = list(kw)
        sets = ", ".join("%s=?" % k for k in keys)
        with self._conn() as c:
            c.execute("UPDATE jobs SET %s WHERE id=?" % sets, tuple(kw[k] for k in keys) + (job_id,))

    def finish_job(self, job_id, state, message=None):
        with self._conn() as c:
            c.execute("UPDATE jobs SET state=?, message=?, finished_at=? WHERE id=?",
                      (state, message, time.time(), job_id))

    def latest_job(self, event_id):
        with self._conn() as c:
            row = c.execute("SELECT * FROM jobs WHERE event_id=? ORDER BY id DESC LIMIT 1",
                            (event_id,)).fetchone()
        return dict(row) if row else None

    # ---------- guest sessions ----------
    def create_session(self, token, event_id, photo_ids, ttl):
        with self._conn() as c:
            c.execute("INSERT INTO sessions(token,event_id,photo_ids,expires) VALUES(?,?,?,?)",
                      (token, event_id, json.dumps(sorted(int(p) for p in photo_ids)), time.time() + ttl))

    def get_session(self, token):
        with self._conn() as c:
            row = c.execute("SELECT * FROM sessions WHERE token=?", (token,)).fetchone()
        if not row:
            return None
        if row["expires"] < time.time():
            return None
        return {"token": row["token"], "event_id": row["event_id"],
                "photo_ids": json.loads(row["photo_ids"]), "expires": row["expires"]}

    def purge_sessions(self):
        with self._conn() as c:
            c.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
