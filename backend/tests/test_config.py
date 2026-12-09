from app.config import normalize_database_url


def test_supabase_postgres_url_uses_psycopg_and_ssl():
    url = normalize_database_url("postgresql://user:pass@db.example.com:5432/postgres")
    assert url.startswith("postgresql+psycopg://")
    assert "sslmode=require" in url


def test_local_postgres_url_does_not_force_ssl():
    url = normalize_database_url("postgres://user:pass@localhost:5432/ldcoin")
    assert url.startswith("postgresql+psycopg://")
    assert "sslmode" not in url


def test_existing_ssl_mode_is_preserved():
    url = normalize_database_url("postgresql://user:pass@db.example.com:5432/postgres?sslmode=verify-full")
    assert "sslmode=verify-full" in url
