CREATE TABLE IF NOT EXISTS accounts (
    email TEXT PRIMARY KEY,
    salt BYTEA NOT NULL,
    digest BYTEA NOT NULL,
    profile TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    digest TEXT PRIMARY KEY,
    email TEXT NOT NULL REFERENCES accounts(email),
    expires BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS versions (
    email TEXT NOT NULL REFERENCES accounts(email),
    id TEXT NOT NULL,
    version INTEGER NOT NULL,
    idea TEXT NOT NULL,
    created_at BIGINT NOT NULL,
    PRIMARY KEY (email, id, version)
);
