"""Private desk identities: no broker credentials, no legacy active-user fallback."""
import argparse
import contextlib
import getpass
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import stat
import time
from pathlib import Path

ROLES = ('trader', 'researcher', 'team_lead')
ITERATIONS = 600_000
SESSION_TTL = 12 * 3600
INVITE_TTL = 24 * 3600
DEFAULT_DB = Path.home() / 'greenbull-private' / 'auth' / 'identity.db'


class Denied(Exception):
    def __init__(self, code='denied'):
        self.code = code
        super().__init__(code)


def username(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9_]{3,32}', value):
        raise Denied('invalid_username')
    return value.lower()


def password_bytes(value, create=False):
    if not isinstance(value, str) or len(value) > 256 or (create and len(value) < 12):
        raise Denied('invalid_password')
    return value.encode('utf-8')


def digest(token):
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        raise Denied('invalid_token')
    return hashlib.sha256(token.encode('ascii')).hexdigest()


def derive(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password, salt, ITERATIONS)


class DeskAuth:
    def __init__(self, path, clock=time.time):
        self.path = Path(path).expanduser().absolute()
        self.clock = clock
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._check_storage(create=True)
        with self.tx() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS identities(
              uid TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt BLOB NOT NULL,
              password_hash BLOB NOT NULL, role TEXT NOT NULL CHECK(role IN ('owner','trader','researcher','team_lead')),
              active INTEGER NOT NULL DEFAULT 1, created INTEGER NOT NULL);
            CREATE UNIQUE INDEX IF NOT EXISTS one_owner ON identities(role) WHERE role='owner';
            CREATE TABLE IF NOT EXISTS invites(hash TEXT PRIMARY KEY, username TEXT NOT NULL,
              role TEXT NOT NULL CHECK(role IN ('trader','researcher','team_lead')), expiry INTEGER NOT NULL, used INTEGER);
            CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES identities(uid), expiry INTEGER NOT NULL);
            CREATE INDEX IF NOT EXISTS sessions_uid ON sessions(uid);
            CREATE TABLE IF NOT EXISTS attempts(key TEXT PRIMARY KEY, bucket INTEGER NOT NULL, count INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS audit(at INTEGER NOT NULL, actor TEXT, action TEXT NOT NULL, target TEXT);''')

    def _check_storage(self, create=False):
        directory = self.path.parent.lstat()
        if (not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.getuid()
                or directory.st_mode & 0o077):
            raise PermissionError('Identity directory must be owned and private (0700)')
        flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
        if create:
            flags |= os.O_CREAT
        fd = os.open(self.path, flags, 0o600)
        try:
            st = os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                    or st.st_mode & 0o077 or st.st_nlink != 1):
                raise PermissionError('Identity file must be owned, private and unaliased (0600)')
        finally:
            os.close(fd)
        for suffix in ('-journal', '-wal', '-shm'):
            sidecar = Path(str(self.path) + suffix)
            try:
                st = sidecar.lstat()
            except FileNotFoundError:
                continue
            if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                    or st.st_mode & 0o077 or st.st_nlink != 1):
                raise PermissionError('Unsafe identity database sidecar')

    @contextlib.contextmanager
    def tx(self):
        self._check_storage()
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            c.execute('PRAGMA foreign_keys=ON')
            c.execute('BEGIN IMMEDIATE')
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def now(self):
        return int(self.clock())

    def audit(self, c, actor, action, target=None):
        c.execute('INSERT INTO audit VALUES (?,?,?,?)', (self.now(), actor, action, target))

    def insert_user(self, c, name, password, role):
        uid = secrets.token_hex(16)
        salt = secrets.token_bytes(32)
        try:
            c.execute('INSERT INTO identities VALUES (?,?,?,?,?,1,?)', (uid, name, salt, derive(password, salt), role, self.now()))
        except sqlite3.IntegrityError:
            raise Denied('username_unavailable') from None
        return {'uid': uid, 'username': name, 'role': role}

    def bootstrap_owner(self, name, password):
        name, password = username(name), password_bytes(password, True)
        with self.tx() as c:
            if c.execute('SELECT 1 FROM identities').fetchone():
                raise Denied('already_initialized')
            user = self.insert_user(c, name, password, 'owner')
            self.audit(c, user['uid'], 'owner_created')
            return user

    def principal(self, c, token):
        row = c.execute('''SELECT i.uid,i.username,i.role FROM sessions s JOIN identities i ON i.uid=s.uid
                           WHERE s.hash=? AND s.expiry>? AND i.active=1''', (digest(token), self.now())).fetchone()
        if row is None:
            raise Denied('authentication_required')
        return dict(row)

    def me(self, token):
        with self.tx() as c:
            return self.principal(c, token)

    def invite(self, owner_session, name, role='trader'):
        name = username(name)
        if role not in ROLES:
            raise Denied('invalid_role')
        raw = secrets.token_urlsafe(32)
        with self.tx() as c:
            actor = self.principal(c, owner_session)
            if actor['role'] != 'owner':
                raise Denied('forbidden')
            if c.execute('SELECT 1 FROM identities WHERE username=?', (name,)).fetchone():
                raise Denied('username_unavailable')
            c.execute('DELETE FROM invites WHERE expiry<=? OR username=?', (self.now(), name))
            c.execute('INSERT INTO invites VALUES (?,?,?,?,NULL)', (digest(raw), name, role, self.now()+INVITE_TTL))
            self.audit(c, actor['uid'], 'invite_created', name)
        return raw

    def signup(self, name, password, invite):
        name, password = username(name), password_bytes(password, True)
        key = digest(invite)
        with self.tx() as c:
            row = c.execute('SELECT role FROM invites WHERE hash=? AND username=? AND used IS NULL AND expiry>?', (key, name, self.now())).fetchone()
            if row is None:
                raise Denied('invalid_invite')
            user = self.insert_user(c, name, password, row['role'])
            c.execute('UPDATE invites SET used=? WHERE hash=?', (self.now(), key))
            self.audit(c, user['uid'], 'signup')
            return user

    def reserve_login(self, name, source):
        bucket = self.now()//300
        keys = [('user:'+name, 8), ('source:'+str(source)[:128], 30)]
        with self.tx() as c:
            c.execute('DELETE FROM attempts WHERE bucket<?', (bucket-1,))
            for key, maximum in keys:
                row = c.execute('SELECT count FROM attempts WHERE key=? AND bucket=?', (key, bucket)).fetchone()
                if row and row[0]>=maximum:
                    raise Denied('rate_limited')
            for key, _ in keys:
                c.execute('''INSERT INTO attempts VALUES (?,?,1) ON CONFLICT(key) DO UPDATE SET
                             count=CASE WHEN bucket=excluded.bucket THEN count+1 ELSE 1 END,bucket=excluded.bucket''', (key,bucket))
            return c.execute('SELECT uid,salt,password_hash,active FROM identities WHERE username=?', (name,)).fetchone()

    def login(self, name, password, source):
        name, password = username(name), password_bytes(password)
        row = self.reserve_login(name, source)
        actual = derive(password, row['salt'] if row else b'\0'*32)
        if not hmac.compare_digest(actual, row['password_hash'] if row else b'\0'*32) or not row or not row['active']:
            raise Denied('invalid_credentials')
        raw = secrets.token_urlsafe(32)
        with self.tx() as c:
            if not c.execute('SELECT 1 FROM identities WHERE uid=? AND active=1 AND password_hash=?', (row['uid'],row['password_hash'])).fetchone():
                raise Denied('invalid_credentials')
            c.execute('DELETE FROM sessions WHERE expiry<=?', (self.now(),))
            c.execute('INSERT INTO sessions VALUES (?,?,?)', (digest(raw), row['uid'], self.now()+SESSION_TTL))
            c.execute('DELETE FROM attempts WHERE key=?', ('user:'+name,))
            self.audit(c, row['uid'], 'login')
        return raw

    def logout(self, token, all_sessions=False):
        with self.tx() as c:
            actor = self.principal(c, token)
            if all_sessions:
                c.execute('DELETE FROM sessions WHERE uid=?', (actor['uid'],))
            else:
                c.execute('DELETE FROM sessions WHERE hash=?', (digest(token),))
            self.audit(c, actor['uid'], 'logout_all' if all_sessions else 'logout')


def main():
    p = argparse.ArgumentParser(description='Initialize a private desk identity database; no default password')
    p.add_argument('command', choices=['bootstrap-owner'])
    p.add_argument('--db', type=Path, default=Path(os.environ.get('GB_AUTH_DB', DEFAULT_DB)))
    p.add_argument('--username', required=True)
    a = p.parse_args()
    pw = getpass.getpass('Owner password: ')
    if pw != getpass.getpass('Confirm password: '):
        p.error('Passwords do not match')
    try:
        user = DeskAuth(a.db).bootstrap_owner(a.username, pw)
    except Denied as e:
        p.error(e.code)
    print('Owner created:', user['username'])


if __name__ == '__main__':
    main()
