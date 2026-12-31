CREATE TABLE IF NOT EXISTS instance(id INTEGER PRIMARY KEY,mode TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,name TEXT NOT NULL,role TEXT CHECK(role IN ('student','security','admin')),password TEXT, email TEXT UNIQUE, phone TEXT UNIQUE, enabled INTEGER DEFAULT 1, seen INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid TEXT REFERENCES users(id),until BIGINT);
CREATE TABLE IF NOT EXISTS pickup_points(name TEXT PRIMARY KEY,description TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS parcels(
 id AUTO_ID PRIMARY KEY, owner TEXT REFERENCES users(id), carrier TEXT, tracking TEXT UNIQUE NOT NULL, point TEXT REFERENCES pickup_points(name), shelf TEXT, arrived BIGINT,
 status TEXT DEFAULT 'READY' CHECK(status IN ('READY','HOLD','ESCALATED','COLLECTED','RETURNED')),
 reminded INTEGER DEFAULT 0, deadline BIGINT, returned BIGINT);
CREATE TABLE IF NOT EXISTS delegations(id AUTO_ID PRIMARY KEY,pid INTEGER REFERENCES parcels(id),owner TEXT REFERENCES users(id),friend TEXT REFERENCES users(id),created BIGINT,expires BIGINT,accepted_at BIGINT,ended BIGINT,status TEXT, CHECK(owner<>friend));
CREATE UNIQUE INDEX IF NOT EXISTS active_delegation ON delegations(pid) WHERE status IN ('PENDING','ACCEPTED');
CREATE TABLE IF NOT EXISTS pickup_tokens(id AUTO_ID PRIMARY KEY,pid INTEGER REFERENCES parcels(id),uid TEXT REFERENCES users(id),did INTEGER REFERENCES delegations(id),digest TEXT UNIQUE,valid BIGINT,used BIGINT,revoked BIGINT);
CREATE TABLE IF NOT EXISTS overrides(id AUTO_ID PRIMARY KEY,pid INTEGER REFERENCES parcels(id),uid TEXT REFERENCES users(id),did INTEGER REFERENCES delegations(id),guard TEXT REFERENCES users(id),reason TEXT,created BIGINT,expires BIGINT,status TEXT,reviewer TEXT REFERENCES users(id),reviewed BIGINT);
CREATE UNIQUE INDEX IF NOT EXISTS active_override ON overrides(pid) WHERE status IN ('PENDING','APPROVED');
CREATE TABLE IF NOT EXISTS collections(pid INTEGER PRIMARY KEY REFERENCES parcels(id),collector TEXT REFERENCES users(id),guard TEXT REFERENCES users(id),collected BIGINT,method TEXT,token_id INTEGER REFERENCES pickup_tokens(id),override_id INTEGER REFERENCES overrides(id));
CREATE TABLE IF NOT EXISTS disputes(id AUTO_ID PRIMARY KEY,pid INTEGER REFERENCES parcels(id),author TEXT REFERENCES users(id),issue TEXT,created BIGINT,resolution TEXT,resolver TEXT,resolved BIGINT);
CREATE UNIQUE INDEX IF NOT EXISTS open_dispute ON disputes(pid) WHERE resolved IS NULL;
CREATE TABLE IF NOT EXISTS queue_entries(pid INTEGER PRIMARY KEY REFERENCES parcels(id),queued BIGINT);
CREATE TABLE IF NOT EXISTS reservations(pid INTEGER PRIMARY KEY REFERENCES parcels(id),slot BIGINT);
CREATE TABLE IF NOT EXISTS events(id AUTO_ID PRIMARY KEY,pid INTEGER REFERENCES parcels(id),ts BIGINT,actor TEXT,msg TEXT,recipient TEXT,other TEXT);
CREATE TABLE IF NOT EXISTS audit_logs(id AUTO_ID PRIMARY KEY,pid INTEGER REFERENCES parcels(id),ts BIGINT,actor TEXT,action TEXT,detail TEXT);
CREATE TABLE IF NOT EXISTS notifications(id AUTO_ID PRIMARY KEY,uid TEXT REFERENCES users(id),eid INTEGER REFERENCES events(id),attempts INTEGER DEFAULT 0,next_try BIGINT DEFAULT 0,sent BIGINT,UNIQUE(uid,eid));
CREATE INDEX IF NOT EXISTS token_pid ON pickup_tokens(pid);
CREATE INDEX IF NOT EXISTS due ON parcels(status,deadline);
CREATE INDEX IF NOT EXISTS notify_uid ON notifications(uid,eid);
CREATE TABLE IF NOT EXISTS expected_parcels(
 ref TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id),
 carrier TEXT NOT NULL, tracking TEXT, eta TEXT, created BIGINT NOT NULL,
 UNIQUE(owner,tracking)
);
CREATE TABLE IF NOT EXISTS login_limits(subject TEXT PRIMARY KEY, failures INTEGER NOT NULL, expires BIGINT NOT NULL);
CREATE INDEX IF NOT EXISTS login_limits_expiry ON login_limits(expires);
