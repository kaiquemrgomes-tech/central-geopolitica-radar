CREATE TABLE IF NOT EXISTS posts (
 chat TEXT NOT NULL, mid INTEGER NOT NULL, stamp INTEGER NOT NULL,
 body TEXT NOT NULL, fingerprint TEXT NOT NULL, protected INTEGER NOT NULL,
 PRIMARY KEY(chat,mid)
);
CREATE INDEX IF NOT EXISTS posts_lookup ON posts(chat,stamp,mid);
CREATE INDEX IF NOT EXISTS posts_expiry ON posts(stamp);
CREATE TABLE IF NOT EXISTS audit (
 chat TEXT NOT NULL, mid INTEGER NOT NULL, original INTEGER NOT NULL,
 stamp INTEGER NOT NULL, outcome TEXT NOT NULL, PRIMARY KEY(chat,mid)
);
CREATE INDEX IF NOT EXISTS audit_expiry ON audit(stamp);
