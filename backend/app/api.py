from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from .config import settings
from .db import get_db
from .models import User, WorkState, Pet, InventoryItem, ShopItem, MarketListing, Friendship, Quest, Notification, UserSettings, CatalogRequest
from .services import verify_init_data, get_or_create_user, log_event, claim_bank, claim_work, transfer, get_stats, JOBS, credit, ensure_system_wallet, post_transaction, is_admin_id, normalize_pet_income

router = APIRouter(prefix="/api")

def current_user(x_telegram_init_data: str = Header(default=""), db: Session = Depends(get_db)):
    tg = verify_init_data(x_telegram_init_data)
    user = get_or_create_user(db, tg)
    if user.status != "active":
        db.rollback()
        raise HTTPException(403, "Доступ к LDCoin для этого аккаунта ограничен.")
    db.commit()
    db.refresh(user)
    return user

class TransferBody(BaseModel):
    recipient_telegram_id: int
    amount: int = Field(gt=0, le=200000)

class JobBody(BaseModel):
    job_key: str

class FriendRequestBody(BaseModel):
    telegram_id: int

class ThemeBody(BaseModel):
    theme: str = Field(pattern="^(lavender|light|dark|neon|autumn|azure|sand|white|green|hell|orange|paper|glass|pixel|terminal|ice|graphite|rgb|ocean)$")

class OwnerCreditBody(BaseModel):
    telegram_id: int
    amount: int = Field(gt=0, le=10000000)
    reason: str = Field(min_length=3, max_length=200)

class CatalogReviewBody(BaseModel):
    approved: bool

def require_admin(user: User):
    if not is_admin_id(user.telegram_id):
        raise HTTPException(403, "Доступ только владельцу или администратору")

def require_owner(user: User):
    # Keep existing balance-management permissions for configured admins.
    require_admin(user)

def require_owner_only(user: User):
    if not settings.owner_id or user.telegram_id != settings.owner_id:
        raise HTTPException(403, "Это действие доступно только владельцу LDCoin.")

@router.get("/health")
def health():
    return {"status": "ok", "service": "ldcoin-api"}

@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    log_event(db, user.id, "miniapp_open")
    db.commit()
    state = db.get(WorkState, user.id)
    pets = db.query(Pet).filter(Pet.user_id == user.id).all()
    return {"id": user.id, "telegram_id": user.telegram_id, "name": user.profile.display_name or user.first_name,
            "username": user.username, "balance": user.wallet.balance, "level": user.profile.level,
            "xp": user.profile.xp, "job": state.job_key if state else None,
            "job_level": state.level if state else 1, "streak": state.streak if state else 0,
            "pets": len(pets), "active_pets": sum(p.active for p in pets),
            "is_owner": bool(settings.owner_id and user.telegram_id == settings.owner_id), "is_admin": is_admin_id(user.telegram_id)}

@router.post("/bank")
def bank(user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        amount = claim_bank(db, user); db.commit()
        return {"ok": True, "amount": amount, "balance": user.wallet.balance}
    except ValueError as e:
        db.rollback(); raise HTTPException(400, str(e))

@router.post("/work")
def work(user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        amount = claim_work(db, user); db.commit()
        return {"ok": True, "amount": amount, "balance": user.wallet.balance}
    except ValueError as e:
        db.rollback(); raise HTTPException(400, str(e))

@router.get("/jobs")
def jobs(user: User = Depends(current_user)):
    return [{"key": k, **v} for k, v in JOBS.items() if not v.get("admin_only") or is_admin_id(user.telegram_id)]

@router.post("/jobs/select")
def select_job(body: JobBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.job_key not in JOBS:
        raise HTTPException(404, "Профессия не найдена")
    if JOBS[body.job_key].get("admin_only") and not is_admin_id(user.telegram_id):
        raise HTTPException(403, "Эта профессия доступна только администраторам.")
    state = db.get(WorkState, user.id)
    if not state:
        state = WorkState(user_id=user.id)
        db.add(state)
    if state.switch_available_at and state.switch_available_at > datetime.now(timezone.utc):
        raise HTTPException(400, "Смена профессии будет доступна после окончания периода ожидания.")
    if not state.job_key:
        if user.wallet.balance < 1000:
            raise HTTPException(400, "Для устройства нужно 1 000 LD")
        from .services import ensure_system_wallet, post_transaction
        system = ensure_system_wallet(db)
        post_transaction(db, "job_entry", [(user.wallet, -1000), (system, 1000)], user.id, "Устройство на работу")
    elif state.job_key != body.job_key:
        raise HTTPException(400, "Сначала уволься с текущей работы; смена профессии будет доступна после периода ожидания.")
    state.job_key = body.job_key
    db.commit()
    return {"ok": True, "job": body.job_key}

@router.post("/transfers")
def make_transfer(body: TransferBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    recipient = db.scalar(select(User).where(User.telegram_id == body.recipient_telegram_id))
    if not recipient:
        raise HTTPException(404, "Получатель ещё не зарегистрирован")
    try:
        transfer(db, user, recipient, body.amount); db.commit()
        return {"ok": True, "balance": user.wallet.balance}
    except ValueError as e:
        db.rollback(); raise HTTPException(400, str(e))

@router.get("/pets")
def pets(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Pet).where(Pet.user_id == user.id)).all()
    result = []
    for pet in rows:
        income = normalize_pet_income(pet)
        result.append({"id": pet.id, "name": pet.name, "rarity": pet.rarity,
                       "income_per_hour": income, "active": pet.active})
    db.commit()
    return result

@router.get("/inventory")
def inventory(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": i.id, "key": i.item_key, "name": i.name, "quantity": i.quantity}
            for i in db.scalars(select(InventoryItem).where(InventoryItem.user_id == user.id)).all()]

SHOP_DESCRIPTIONS = {
    "anti_warn": "Даёт право снять одно предупреждение. Покупка появится в инвентаре; применяет услугу администрация вручную.",
    "immunity": "Даёт право на иммунитет от одной чистки. Покупка появится в инвентаре; применяет услугу администрация вручную.",
    "unban": "Запрос на разбан. Покупка и списание монет возможны только после решения владельца.",
    "admin": "Запрос на получение роли администратора. Не выдаёт права автоматически; решение принимает владелец.",
}

@router.get("/shop")
def shop(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"key": i.item_key, "name": i.name, "category": i.category, "price": i.price,
             "description": SHOP_DESCRIPTIONS.get(i.item_key, "")}
            for i in db.scalars(select(ShopItem).where(ShopItem.active.is_(True))).all()]

@router.get("/market")
def market(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": i.id, "title": i.title, "quantity": i.quantity, "unit_price": i.unit_price}
            for i in db.scalars(select(MarketListing).where(MarketListing.status == "active")).all()]

@router.get("/friends")
def friends(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": f.id, "requester_id": f.requester_id, "addressee_id": f.addressee_id, "status": f.status}
            for f in db.scalars(select(Friendship).where((Friendship.requester_id == user.id) | (Friendship.addressee_id == user.id))).all()]

@router.get("/quests")
def quests(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": q.id, "title": q.title, "description": q.description, "reward_coins": q.reward_coins}
            for q in db.scalars(select(Quest).where(Quest.active.is_(True))).all()]

@router.get("/notifications")
def notifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": n.id, "category": n.category, "title": n.title, "body": n.body, "is_read": n.is_read}
            for n in db.scalars(select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(50)).all()]


@router.get("/settings")
def get_settings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    prefs = db.get(UserSettings, user.id)
    if prefs is None:
        prefs = UserSettings(user_id=user.id)
        db.add(prefs)
        db.commit()
    return {"theme": prefs.theme, "language": prefs.language,
            "sound_enabled": prefs.sound_enabled, "animations_enabled": prefs.animations_enabled}

@router.put("/settings/theme")
def update_theme(body: ThemeBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    prefs = db.get(UserSettings, user.id)
    if prefs is None:
        prefs = UserSettings(user_id=user.id)
        db.add(prefs)
    prefs.theme = body.theme
    db.commit()
    return {"ok": True, "theme": prefs.theme}

@router.post("/pets/collect")
def collect_pet_income(user: User = Depends(current_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    active_pets = db.scalars(select(Pet).where(Pet.user_id == user.id, Pet.active.is_(True))).all()
    total = 0
    for pet in active_pets:
        normalize_pet_income(pet)
        if pet.income_per_hour <= 0:
            continue
        started = pet.last_collected_at or pet.created_at or now
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        elapsed = max(0.0, (now - started).total_seconds())
        earned_exact = elapsed * pet.income_per_hour / 3600
        earned = int(earned_exact)
        if earned > 0:
            total += earned
            remainder_seconds = (earned_exact - earned) * 3600 / pet.income_per_hour
            pet.last_collected_at = now - timedelta(seconds=remainder_seconds)
        elif pet.last_collected_at is None:
            pet.last_collected_at = started
    if total > 0:
        credit(db, user, total, "Доход активных питомцев", "pet_income")
    db.commit()
    return {"ok": True, "amount": total, "balance": user.wallet.balance,
            "active_income_per_hour": sum(p.income_per_hour for p in active_pets)}

@router.post("/pets/{pet_id}/toggle")
def toggle_pet(pet_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    pet = db.scalar(select(Pet).where(Pet.id == pet_id, Pet.user_id == user.id))
    if pet is None:
        raise HTTPException(404, "Питомец не найден")
    active_count = len(db.scalars(select(Pet).where(Pet.user_id == user.id, Pet.active.is_(True))).all())
    if not pet.active and active_count >= 5:
        raise HTTPException(400, "Можно держать активными не больше 5 питомцев")
    pet.active = not pet.active
    pet.last_collected_at = datetime.now(timezone.utc) if pet.active else None
    db.commit()
    return {"ok": True, "active": pet.active}

@router.post("/shop/{item_key}/buy")
def buy_shop_item(item_key: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = db.scalar(select(ShopItem).where(ShopItem.item_key == item_key, ShopItem.active.is_(True)))
    if item is None:
        raise HTTPException(404, "Товар не найден или уже недоступен")
    if user.wallet.balance < item.price:
        raise HTTPException(400, "Недостаточно LD Coin")

    if item.category == "service_request":
        pending = db.scalar(select(CatalogRequest).where(
            CatalogRequest.user_id == user.id,
            CatalogRequest.item_key == item.item_key,
            CatalogRequest.status == "pending",
        ))
        if pending:
            raise HTTPException(409, "У тебя уже есть ожидающий рассмотрения запрос на эту услугу.")
        request = CatalogRequest(
            user_id=user.id, item_key=item.item_key, item_name=item.name,
            price=item.price, status="pending",
        )
        db.add(request)
        owner = db.scalar(select(User).where(User.telegram_id == settings.owner_id)) if settings.owner_id else None
        if owner:
            db.add(Notification(
                user_id=owner.id, category="catalog_request",
                title="Новый запрос в каталоге",
                body=f"{user.first_name or user.username or user.telegram_id}: {item.name} — {item.price:,} LDCoin. Открой админ-панель для решения.",
            ))
        db.add(Notification(
            user_id=user.id, category="catalog_request",
            title="Запрос отправлен владельцу",
            body=f"Запрос «{item.name}» ожидает решения владельца. Монеты пока не списаны.",
        ))
        log_event(db, user.id, "catalog_request")
        db.commit()
        return {"ok": True, "request_pending": True, "item": item.name,
                "message": "Запрос отправлен владельцу. Монеты спишутся только после одобрения."}

    system = ensure_system_wallet(db)
    try:
        post_transaction(db, "shop_purchase", [(user.wallet, -item.price), (system, item.price)], user.id, f"Покупка: {item.name}")
        owned = db.scalar(select(InventoryItem).where(InventoryItem.user_id == user.id, InventoryItem.item_key == item.item_key))
        if owned:
            owned.quantity += 1
        else:
            db.add(InventoryItem(user_id=user.id, item_key=item.item_key, name=item.name, quantity=1))
        log_event(db, user.id, "shop_purchase")
        db.add(Notification(
            user_id=user.id, category="purchase",
            title="Покупка оформлена",
            body=f"«{item.name}» добавлено в инвентарь. Для применения услуги обратись к администрации сообщества.",
        ))
        db.commit()
        return {"ok": True, "item": item.name, "balance": user.wallet.balance}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc))

@router.get("/admin/catalog-requests")
def admin_catalog_requests(user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_owner_only(user)
    rows = db.execute(
        select(CatalogRequest, User).join(User, User.id == CatalogRequest.user_id)
        .order_by(CatalogRequest.created_at.desc()).limit(100)
    ).all()
    return [{
        "id": request.id, "telegram_id": member.telegram_id,
        "username": member.username, "name": member.first_name,
        "item_key": request.item_key, "item_name": request.item_name,
        "price": request.price, "status": request.status,
        "created_at": request.created_at.isoformat(),
    } for request, member in rows]

@router.post("/admin/catalog-requests/{request_id}/review")
def review_catalog_request(request_id: str, body: CatalogReviewBody,
                           user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_owner_only(user)
    request = db.scalar(select(CatalogRequest).where(CatalogRequest.id == request_id))
    if request is None:
        raise HTTPException(404, "Запрос не найден")
    if request.status != "pending":
        raise HTTPException(409, "Этот запрос уже рассмотрен")
    member = db.get(User, request.user_id)
    if member is None:
        raise HTTPException(404, "Пользователь не найден")
    if body.approved:
        if member.wallet.balance < request.price:
            raise HTTPException(400, "У пользователя больше недостаточно монет для покупки.")
        item = db.scalar(select(ShopItem).where(ShopItem.item_key == request.item_key))
        if item is None:
            raise HTTPException(404, "Товар больше не существует")
        system = ensure_system_wallet(db)
        try:
            post_transaction(db, "shop_purchase", [(member.wallet, -request.price), (system, request.price)],
                             user.id, f"Одобрена покупка: {request.item_name}")
        except ValueError as exc:
            db.rollback()
            raise HTTPException(400, str(exc))
        owned = db.scalar(select(InventoryItem).where(
            InventoryItem.user_id == member.id, InventoryItem.item_key == request.item_key
        ))
        if owned:
            owned.quantity += 1
        else:
            db.add(InventoryItem(user_id=member.id, item_key=request.item_key,
                                 name=request.item_name, quantity=1))
        request.status = "approved"
        message = f"Владелец одобрил запрос «{request.item_name}». Списано {request.price:,} LDCoin. Обратись к администрации для дальнейшего оформления."
    else:
        request.status = "rejected"
        message = f"Владелец отклонил запрос «{request.item_name}». Монеты не списывались."
    request.reviewed_by = user.telegram_id
    request.reviewed_at = datetime.now(timezone.utc)
    db.add(Notification(user_id=member.id, category="catalog_request",
                        title="Решение по запросу", body=message))
    db.commit()
    return {"ok": True, "status": request.status}

@router.post("/friends/request")
def request_friend(body: FriendRequestBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    recipient = db.scalar(select(User).where(User.telegram_id == body.telegram_id))
    if recipient is None:
        raise HTTPException(404, "Пользователь ещё не зарегистрирован в LDCoin")
    if recipient.id == user.id:
        raise HTTPException(400, "Нельзя добавить самого себя")
    existing = db.scalar(select(Friendship).where(
        ((Friendship.requester_id == user.id) & (Friendship.addressee_id == recipient.id)) |
        ((Friendship.requester_id == recipient.id) & (Friendship.addressee_id == user.id))
    ))
    if existing:
        raise HTTPException(409, "Заявка или дружба уже существует")
    relation = Friendship(requester_id=user.id, addressee_id=recipient.id, status="pending")
    db.add(relation)
    log_event(db, user.id, "friend_request")
    db.commit()
    return {"ok": True, "status": relation.status}

@router.post("/friends/{friendship_id}/accept")
def accept_friend(friendship_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    relation = db.scalar(select(Friendship).where(Friendship.id == friendship_id, Friendship.addressee_id == user.id))
    if relation is None:
        raise HTTPException(404, "Заявка не найдена")
    if relation.status != "pending":
        raise HTTPException(400, "Заявка уже обработана")
    relation.status = "accepted"
    db.commit()
    return {"ok": True, "status": relation.status}

@router.post("/notifications/{notification_id}/read")
def mark_notification_read(notification_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = db.scalar(select(Notification).where(Notification.id == notification_id, Notification.user_id == user.id))
    if item is None:
        raise HTTPException(404, "Уведомление не найдено")
    item.is_read = True
    db.commit()
    return {"ok": True}

@router.get("/admin/stats")
def admin_stats(user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_admin(user)
    log_event(db, user.id, "owner_stats_view")
    db.commit()
    return get_stats(db)

@router.post("/admin/credit")
def admin_credit(body: OwnerCreditBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_owner(user)
    target = db.scalar(select(User).where(User.telegram_id == body.telegram_id))
    if not target:
        raise HTTPException(404, "Пользователь не найден")
    try:
        credit(db, target, body.amount, body.reason, "admin_credit")
        log_event(db, user.id, "admin_credit")
        db.commit()
        return {"ok": True, "target": target.telegram_id, "balance": target.wallet.balance}
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))
