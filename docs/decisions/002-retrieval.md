# Keep citation IDs stable across ingestion runs

Each canonical source URL is hashed into a card ID. Chunks use the card ID and a stable offset index. Ingestion ignores repeats so existing citations continue to resolve. SQLite FTS5 and hashed lexical vectors provide a local retrieval baseline with no model downloads. This approach favours simple recovery and deterministic fixtures. Semantic retrieval and citation versioning for edited cards need separate evaluation.
