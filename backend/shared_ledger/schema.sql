PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS books (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS members (
    id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL REFERENCES books(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    roles TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
    joined_at TEXT NOT NULL,
    left_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS active_membership
    ON members(book_id, user_id) WHERE active = 1;
CREATE TABLE IF NOT EXISTS invites (
    id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL REFERENCES books(id),
    token_hash TEXT NOT NULL UNIQUE,
    creator_id TEXT NOT NULL REFERENCES members(id),
    used_by TEXT REFERENCES members(id),
    created_at TEXT NOT NULL,
    used_at TEXT
);
CREATE TABLE IF NOT EXISTS categories (
    id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL REFERENCES books(id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('income', 'expense')),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
    UNIQUE(book_id, kind, name)
);
CREATE TABLE IF NOT EXISTS entries (
    id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL REFERENCES books(id),
    creator_id TEXT NOT NULL REFERENCES members(id),
    kind TEXT NOT NULL CHECK(kind IN ('income', 'expense')),
    state TEXT NOT NULL CHECK(state IN
        ('draft', 'pending', 'approved', 'rejected', 'withdrawn', 'voided')),
    revision INTEGER NOT NULL DEFAULT 1,
    lock_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS revisions (
    entry_id TEXT NOT NULL REFERENCES entries(id),
    number INTEGER NOT NULL,
    cents INTEGER CHECK(cents BETWEEN 0 AND 2000000),
    category_id TEXT REFERENCES categories(id),
    owner_id TEXT REFERENCES members(id),
    occurred_on TEXT,
    note TEXT NOT NULL,
    participants TEXT NOT NULL,
    author_id TEXT NOT NULL REFERENCES members(id),
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(entry_id, number)
);
CREATE TABLE IF NOT EXISTS reviews (
    id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES entries(id),
    revision INTEGER NOT NULL,
    reviewer_id TEXT NOT NULL REFERENCES members(id),
    decision TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(entry_id, revision) REFERENCES revisions(entry_id, number)
);
CREATE TABLE IF NOT EXISTS applications (
    id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES entries(id),
    applicant_id TEXT NOT NULL REFERENCES members(id),
    expected_version INTEGER NOT NULL,
    operation TEXT NOT NULL CHECK(operation IN ('correct', 'void')),
    replacement TEXT,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
    reviewer_id TEXT REFERENCES members(id),
    replacement_id TEXT REFERENCES entries(id),
    review_reason TEXT,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS pending_application
    ON applications(entry_id) WHERE status = 'pending';
CREATE TABLE IF NOT EXISTS grants (
    id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES entries(id),
    revision INTEGER NOT NULL,
    administrator_id TEXT NOT NULL REFERENCES members(id),
    grantee_id TEXT NOT NULL REFERENCES members(id),
    used_revision INTEGER,
    created_at TEXT NOT NULL,
    used_at TEXT,
    FOREIGN KEY(entry_id, revision) REFERENCES revisions(entry_id, number)
);
CREATE TABLE IF NOT EXISTS budgets (
    book_id TEXT NOT NULL REFERENCES books(id),
    month TEXT NOT NULL,
    cents INTEGER NOT NULL CHECK(cents BETWEEN 0 AND 2000000),
    creator_id TEXT NOT NULL REFERENCES members(id),
    created_at TEXT NOT NULL,
    PRIMARY KEY(book_id, month)
);
CREATE TRIGGER IF NOT EXISTS immutable_budget_update
    BEFORE UPDATE ON budgets BEGIN SELECT RAISE(ABORT, 'budget is immutable'); END;
CREATE TRIGGER IF NOT EXISTS immutable_budget_delete
    BEFORE DELETE ON budgets BEGIN SELECT RAISE(ABORT, 'budget is immutable'); END;
CREATE TABLE IF NOT EXISTS settlements (
    id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL REFERENCES books(id),
    name TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settlement_versions (
    settlement_id TEXT NOT NULL REFERENCES settlements(id),
    version INTEGER NOT NULL,
    snapshot TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(settlement_id, version)
);
CREATE TABLE IF NOT EXISTS settlement_entries (
    settlement_id TEXT NOT NULL REFERENCES settlements(id),
    entry_id TEXT NOT NULL REFERENCES entries(id),
    PRIMARY KEY(settlement_id, entry_id)
);
CREATE TABLE IF NOT EXISTS plans (
    id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL REFERENCES books(id),
    name TEXT NOT NULL,
    cents INTEGER NOT NULL CHECK(cents BETWEEN 1 AND 2000000),
    start_on TEXT NOT NULL,
    due_on TEXT NOT NULL,
    creator_id TEXT NOT NULL REFERENCES members(id),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS imports (
    book_id TEXT NOT NULL REFERENCES books(id),
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    entry_id TEXT NOT NULL REFERENCES entries(id),
    created_at TEXT NOT NULL,
    PRIMARY KEY(book_id, source, source_id)
);
CREATE TABLE IF NOT EXISTS requests (
    user_id TEXT NOT NULL REFERENCES users(id),
    request_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(user_id, request_id)
);
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id TEXT REFERENCES books(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('success', 'rejected')),
    details TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS entries_book_state ON entries(book_id, state, created_at);
CREATE INDEX IF NOT EXISTS members_book ON members(book_id, active);
CREATE INDEX IF NOT EXISTS logs_book ON logs(book_id, id);
CREATE INDEX IF NOT EXISTS revisions_date ON revisions(occurred_on, category_id, owner_id);
PRAGMA user_version = 1;
