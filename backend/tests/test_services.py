from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from app.db import Base
from app.models import User, Profile, Wallet, LedgerTransaction, LedgerEntry
from app.services import credit, transfer

def make_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()

def make_user(db, tg_id):
    user = User(telegram_id=tg_id, first_name="Test")
    db.add(user)
    db.flush()
    user.profile = Profile(display_name="Test")
    user.wallet = Wallet(balance=0)
    db.flush()
    return user

def test_credit_and_transfer_ledger_balances():
    db = make_db()
    sender = make_user(db, 1001)
    recipient = make_user(db, 1002)
    credit(db, sender, 500, "test reward")
    transfer(db, sender, recipient, 125)
    db.commit()
    assert sender.wallet.balance == 375
    assert recipient.wallet.balance == 125
    for tx in db.scalars(select(LedgerTransaction)).all():
        entries = db.scalars(select(LedgerEntry).where(LedgerEntry.transaction_id == tx.id)).all()
        assert sum(entry.amount for entry in entries) == 0

def test_transfer_rejects_insufficient_funds():
    db = make_db()
    sender = make_user(db, 1003)
    recipient = make_user(db, 1004)
    try:
        transfer(db, sender, recipient, 1)
        assert False, "transfer should fail"
    except ValueError as exc:
        assert "Недостаточно" in str(exc)

def test_legacy_user_gets_missing_wallet_and_profile():
    from app.services import get_or_create_user

    db = make_db()
    user = User(telegram_id=1005, first_name="Legacy")
    db.add(user)
    db.flush()

    restored = get_or_create_user(db, {"id": 1005, "first_name": "Legacy", "username": "legacy"})
    db.commit()

    assert restored.profile.display_name == "Legacy"
    assert restored.wallet.balance == 0
    assert restored.username == "legacy"


def test_verify_telegram_init_data(monkeypatch):
    import hashlib
    import hmac
    import json
    import time
    from urllib.parse import urlencode
    from fastapi import HTTPException
    from app import services

    token = "123456:example-token"
    monkeypatch.setattr(services.settings, "bot_token", token)
    values = {
        "auth_date": str(int(time.time())),
        "user": json.dumps({"id": 12345, "first_name": "Test"}, separators=(",", ":")),
    }
    check = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    init_data = urlencode(values)

    assert services.verify_init_data(init_data)["id"] == 12345
    try:
        services.verify_init_data(init_data.replace("Test", "Fake"))
        assert False, "invalid signature should be rejected"
    except HTTPException as exc:
        assert exc.status_code == 401


def test_new_user_receives_one_time_500_coin_welcome_grant():
    from app.services import get_or_create_user

    db = make_db()
    payload = {"id": 2001, "first_name": "New", "username": "new_user"}
    user = get_or_create_user(db, payload)
    db.commit()

    assert user.wallet.balance == 500
    assert len(db.scalars(select(LedgerTransaction)).all()) == 1
    assert db.scalars(select(LedgerEntry)).all()
    # A subsequent login updates the existing account but never grants another bonus.
    same_user = get_or_create_user(db, payload)
    db.commit()
    assert same_user.id == user.id
    assert same_user.wallet.balance == 500
    assert len(db.scalars(select(LedgerTransaction)).all()) == 1
