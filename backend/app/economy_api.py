import random
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from .api import current_user
from .db import get_db
from .models import User, Wallet, Pet, ShopItem, UsageEvent, InventoryItem, WorkState
from .services import utcnow, log_event, credit, ensure_system_wallet, post_transaction, is_admin_id, PET_INCOME_BY_RARITY, PET_RARITY_LABELS

router = APIRouter(prefix="/api")

EGGS = {
    "ordinary": {"name":"🥚 Обычное яйцо","price":1000,"pets":[("🐹 Хомячок",70,"ordinary"),("🐰 Кролик",15,"uncommon"),("🐱 Котёнок",7,"rare"),("🦊 Лисёнок",6,"epic"),("🦄 Маленький единорог",2,"legendary")]},
    "ocean": {"name":"🌊 Морское яйцо","price":30000,"pets":[("🐠 Рыбка",70,"ordinary"),("🐙 Осьминожек",15,"uncommon"),("🦀 Крабик",7,"rare"),("🐬 Дельфинёнок",6,"epic"),("🧜‍♀️ Морской котёнок",2,"legendary")]},
    "tropical": {"name":"🌴 Тропическое яйцо","price":60000,"pets":[("🦜 Попугайчик",70,"ordinary"),("🦎 Ящерка",15,"uncommon"),("🐒 Обезьянка",7,"rare"),("🦩 Фламинго",6,"epic"),("🐆 Радужный леопард",2,"legendary")]},
    "mystic": {"name":"🌙 Мистическое яйцо","price":150000,"pets":[("🐈 Лунный кот",70,"ordinary"),("🦋 Ночная бабочка",15,"uncommon"),("🐺 Серебряный волк",7,"rare"),("🦌 Лунный олень",6,"epic"),("🐉 Дракон бездны",2,"legendary")]},
    "legendary": {"name":"💎 Легендарное яйцо","price":500000,"pets":[("🦊 Кристальный лис",70,"ordinary"),("🐺 Звёздный волк",15,"uncommon"),("🦄 Радужный единорог",7,"rare"),("🐉 Небесный дракон",6,"epic"),("🌌 Космический феникс",2,"legendary")]},
    "divine": {"name":"👑 Божественное яйцо","price":1000000,"pets":[("🐈‍⬛ Тёмная луна",70,"ordinary"),("🦋 Звёздная бабочка",15,"uncommon"),("🦌 Небесный олень",7,"rare"),("🐉 Императорский дракон",6,"epic"),("❔ Неизвестный питомец",2,"legendary")]},
    "cursed": {"name":"🥚 Проклятое яйцо","price":10000,"hidden":True,"pets":[("🐈‍⬛ Кот без глаз",70,"ordinary"),("🦇 Кровавая летучая мышь",15,"uncommon"),("🕷️ Чёрная вдова",7,"rare"),("🐺 Оборотень",2,"legendary")]},
}

def active_user(user: User = Depends(current_user)):
    if user.status != "active":
        raise HTTPException(403, "Доступ к LDCoin для этого аккаунта ограничен.")
    return user

def admin(user: User):
    if not is_admin_id(user.telegram_id):
        raise HTTPException(403, "Доступ только владельцу или администратору.")

class GameBody(BaseModel):
    game: str
    guess: int | None = Field(default=None, ge=1, le=6)
    choice: str | None = Field(default=None, pattern="^(heads|tails)$")

class AdminBalanceBody(BaseModel):
    telegram_id: int
    amount: int = Field(gt=0, le=10000000)
    reason: str = Field(default="Изменение баланса администратором", min_length=3, max_length=200)

class AdminSetBody(BaseModel):
    telegram_id: int
    balance: int = Field(ge=0, le=1000000000)

class CatalogBody(BaseModel):
    item_key: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=100)
    category: str = Field(default="item", max_length=32)
    price: int = Field(ge=0, le=1000000000)
    active: bool = True

@router.get("/leaderboard")
def leaderboard(user: User = Depends(active_user), db: Session = Depends(get_db)):
    rows = db.execute(select(User, Wallet.balance).join(Wallet, Wallet.user_id == User.id)
        .where(User.status == "active").order_by(Wallet.balance.desc(), User.created_at.asc()).limit(10)).all()
    result = []
    for index, (member, balance) in enumerate(rows, 1):
        result.append({"place":index,"telegram_id":member.telegram_id,"username":member.username,
            "name":member.first_name or "Игрок","balance":balance,
            "medal":["🥇","🥈","🥉"][index-1] if index <= 3 else str(index)+"."})
    place = db.scalar(select(func.count(User.id)).join(Wallet, Wallet.user_id == User.id)
        .where(Wallet.balance > user.wallet.balance, User.status == "active")) or 0
    return {"top":result,"my_place":place+1}

@router.get("/profile")
def profile_details(user: User = Depends(active_user), db: Session = Depends(get_db)):
    rank = db.scalar(select(func.count(User.id)).join(Wallet, Wallet.user_id == User.id)
        .where(Wallet.balance > user.wallet.balance, User.status == "active")) or 0
    games = db.scalar(select(func.count(UsageEvent.id)).where(UsageEvent.user_id == user.id, UsageEvent.event_type.like("game_%"))) or 0
    purchases = db.scalars(select(InventoryItem).where(InventoryItem.user_id == user.id)).all()
    return {"username":user.username,"name":user.first_name,"balance":user.wallet.balance,"rank":rank+1,
        "games_played":games,"items":[{"name":x.name,"quantity":x.quantity} for x in purchases]}

@router.get("/eggs")
def eggs(user: User = Depends(active_user)):
    return [{"key":key,"name":value["name"],"price":value["price"],
        "hidden":value.get("hidden",False),"odds":[] if value.get("hidden") else [{"name":p[0],"chance":p[1],"rarity":p[2],"income_per_hour":PET_INCOME_BY_RARITY[p[2]]} for p in value["pets"]]} for key,value in EGGS.items()]

@router.post("/eggs/{egg_key}/buy")
def buy_egg(egg_key: str, user: User = Depends(active_user), db: Session = Depends(get_db)):
    egg = EGGS.get(egg_key)
    if not egg:
        raise HTTPException(404,"Яйцо не найдено")
    if user.wallet.balance < egg["price"]:
        raise HTTPException(400,"Недостаточно LDCoin")
    system = ensure_system_wallet(db)
    try:
        pet_name, _, rarity = random.choices(egg["pets"], weights=[x[1] for x in egg["pets"]], k=1)[0]
        post_transaction(db,"egg_purchase",[(user.wallet,-egg["price"]),(system,egg["price"])],user.id,f"Покупка: {egg['name']}")
        db.add(Pet(user_id=user.id,name=pet_name,rarity=rarity,income_per_hour=PET_INCOME_BY_RARITY[rarity],active=False))
        log_event(db,user.id,"egg_open")
        db.commit()
        return {"ok":True,"pet":pet_name,"rarity":rarity,"rarity_label":PET_RARITY_LABELS.get(rarity, rarity),"income_per_hour":PET_INCOME_BY_RARITY[rarity],"balance":user.wallet.balance}
    except Exception:
        db.rollback()
        raise

@router.get("/games")
def games(user: User = Depends(active_user)):
    return [
        {"key":"slot","name":"🎰 Слот","description":"Три одинаковых символа — 60 LDCoin, два совпадения — 25, иначе — 10."},
        {"key":"dice","name":"🎲 Кубик","description":"Бросок от 1 до 6: награда равна 10 + 5 за выпавшее значение (15–40 LDCoin)."},
        {"key":"coin","name":"🪙 Монетка","description":"Выбери орла или решку. Верный ответ приносит 40 LDCoin."},
        {"key":"darts","name":"🎯 Дартс","description":"Случайный результат от 1 до 10 приносит от 5 до 50 LDCoin."},
        {"key":"guess","name":"🃏 Угадай число","description":"Угадай число от 1 до 6. Верный ответ приносит 100 LDCoin."}
    ]

@router.post("/games/play")
def play_game(body: GameBody, user: User = Depends(active_user), db: Session = Depends(get_db)):
    if body.game not in {"slot","dice","coin","darts","guess"}:
        raise HTTPException(404,"Игра не найдена")
    since = utcnow() - timedelta(hours=1)
    recent = db.scalar(select(func.count(UsageEvent.id)).where(
        UsageEvent.user_id == user.id, UsageEvent.event_type == "game_"+body.game,
        UsageEvent.created_at >= since)) or 0
    if recent:
        raise HTTPException(429,"Эта игра снова станет доступна через час.")
    if body.game == "guess" and body.guess is None:
        raise HTTPException(400,"Для этой игры укажи число от 1 до 6.")
    if body.game == "coin" and body.choice is None:
        raise HTTPException(400,"Выбери сторону монеты: heads или tails.")
    roll = random.randint(1,6)
    if body.game == "slot":
        icons = ["🍒","🍋","🍇","⭐"]
        result = " ".join(random.choices(icons,k=3))
        reward = 60 if len(set(result.split())) == 1 else 25 if len(set(result.split())) == 2 else 10
    elif body.game == "dice":
        result = f"Выпало: {roll}"
        reward = 10 + roll * 5
    elif body.game == "coin":
        result = random.choice(["heads","tails"])
        reward = 40 if body.choice == result else 0
        result = ("Орёл" if result == "heads" else "Решка") + (" — угадал!" if reward else " — не угадал.")
    elif body.game == "darts":
        score = random.randint(1,10)
        result = f"Попадание: {score}/10"
        reward = score * 5
    else:
        result = f"Загаданное число: {roll}"
        reward = 100 if body.guess == roll else 0
    if reward:
        credit(db,user,reward,f"Награда за игру: {body.game}","game_reward")
    log_event(db,user.id,"game_"+body.game)
    db.commit()
    return {"ok":True,"result":result,"reward":reward,"balance":user.wallet.balance}

@router.get("/admin/users")
def admin_users(user: User = Depends(active_user), db: Session = Depends(get_db)):
    admin(user)
    rows = db.execute(select(User,Wallet.balance).join(Wallet,Wallet.user_id==User.id).order_by(User.created_at.desc()).limit(100)).all()
    return [{"telegram_id":u.telegram_id,"username":u.username,"name":u.first_name,"balance":b,"status":u.status} for u,b in rows]

@router.post("/admin/credit")
def admin_credit(body: AdminBalanceBody, user: User = Depends(active_user), db: Session = Depends(get_db)):
    admin(user)
    target = db.scalar(select(User).where(User.telegram_id==body.telegram_id))
    if not target: raise HTTPException(404,"Пользователь не найден")
    credit(db,target,body.amount,body.reason,"admin_credit")
    db.commit()
    return {"ok":True,"balance":target.wallet.balance}

@router.post("/admin/debit")
def admin_debit(body: AdminBalanceBody, user: User = Depends(active_user), db: Session = Depends(get_db)):
    admin(user)
    target = db.scalar(select(User).where(User.telegram_id==body.telegram_id))
    if not target: raise HTTPException(404,"Пользователь не найден")
    system = ensure_system_wallet(db)
    try:
        post_transaction(db,"admin_debit",[(target.wallet,-body.amount),(system,body.amount)],user.id,body.reason)
        db.commit()
        return {"ok":True,"balance":target.wallet.balance}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400,str(exc))

@router.put("/admin/balance")
def admin_set_balance(body: AdminSetBody, user: User = Depends(active_user), db: Session = Depends(get_db)):
    admin(user)
    target = db.scalar(select(User).where(User.telegram_id==body.telegram_id))
    if not target: raise HTTPException(404,"Пользователь не найден")
    delta = body.balance - target.wallet.balance
    if delta > 0:
        credit(db,target,delta,"Установка баланса администратором","admin_balance_set")
    elif delta < 0:
        system = ensure_system_wallet(db)
        post_transaction(db,"admin_balance_set",[(target.wallet,delta),(system,-delta)],user.id,"Установка баланса администратором")
    db.commit()
    return {"ok":True,"balance":target.wallet.balance}

@router.post("/admin/ban/{telegram_id}")
def admin_ban(telegram_id: int, user: User = Depends(active_user), db: Session = Depends(get_db)):
    admin(user)
    target = db.scalar(select(User).where(User.telegram_id==telegram_id))
    if not target: raise HTTPException(404,"Пользователь не найден")
    if target.telegram_id == user.telegram_id: raise HTTPException(400,"Нельзя заблокировать самого себя")
    target.status = "banned"
    db.commit()
    return {"ok":True}

@router.post("/admin/unban/{telegram_id}")
def admin_unban(telegram_id: int, user: User = Depends(active_user), db: Session = Depends(get_db)):
    admin(user)
    target = db.scalar(select(User).where(User.telegram_id==telegram_id))
    if not target: raise HTTPException(404,"Пользователь не найден")
    target.status = "active"
    db.commit()
    return {"ok":True}

@router.post("/admin/catalog")
def admin_catalog_create(body: CatalogBody, user: User = Depends(active_user), db: Session = Depends(get_db)):
    admin(user)
    if db.scalar(select(ShopItem).where(ShopItem.item_key==body.item_key)):
        raise HTTPException(409,"Такой ключ товара уже существует")
    item=ShopItem(**body.model_dump())
    db.add(item); db.commit()
    return {"ok":True,"key":item.item_key}

@router.put("/admin/catalog/{item_key}")
def admin_catalog_update(item_key: str, body: CatalogBody, user: User = Depends(active_user), db: Session = Depends(get_db)):
    admin(user)
    item=db.scalar(select(ShopItem).where(ShopItem.item_key==item_key))
    if not item: raise HTTPException(404,"Товар не найден")
    for key,value in body.model_dump().items(): setattr(item,key,value)
    db.commit()
    return {"ok":True}

@router.delete("/admin/catalog/{item_key}")
def admin_catalog_delete(item_key: str, user: User = Depends(active_user), db: Session = Depends(get_db)):
    admin(user)
    item=db.scalar(select(ShopItem).where(ShopItem.item_key==item_key))
    if not item: raise HTTPException(404,"Товар не найден")
    item.active=False
    db.commit()
    return {"ok":True}

@router.post("/jobs/quit")
def quit_job(user: User = Depends(active_user), db: Session = Depends(get_db)):
    state = db.get(WorkState, user.id)
    if not state or not state.job_key:
        raise HTTPException(400, "У тебя сейчас нет активной профессии.")
    state.job_key = None
    state.streak = 0
    state.switch_available_at = utcnow() + timedelta(hours=12)
    db.commit()
    return {"ok": True, "switch_available_at": state.switch_available_at.isoformat()}

@router.get("/admin/users/{telegram_id}")
def admin_user_balance(telegram_id: int, user: User = Depends(active_user), db: Session = Depends(get_db)):
    admin(user)
    target = db.scalar(select(User).where(User.telegram_id == telegram_id))
    if not target:
        raise HTTPException(404, "Пользователь не найден")
    return {"telegram_id":target.telegram_id,"username":target.username,"name":target.first_name,
        "balance":target.wallet.balance,"status":target.status}
