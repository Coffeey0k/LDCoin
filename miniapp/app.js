const tg = window.Telegram?.WebApp;
tg?.ready();
tg?.expand();
const initData = tg?.initData || "";
const $ = id => document.getElementById(id);
let me = null;
let activeSection = "home";
const titles = {
  home:"Главная", games:"Игры", catalog:"Каталог", transfers:"Переводы", profile:"Профиль", settings:"Настройки", admin:"Админ-панель"
};

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function notice(message, kind="error") {
  const node = $("notice");
  node.hidden = false;
  node.dataset.kind = kind;
  node.textContent = message;
}
function loading(message="Загружаем данные…") {
  $("content").innerHTML = '<article class="stat-card"><strong>'+esc(message)+'</strong><small>Подключаемся к единой экономике LDCoin.</small></article>';
}
async function api(path, options={}) {
  const headers = {"Accept":"application/json", "X-Telegram-Init-Data":initData, ...(options.headers||{})};
  if (options.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch("/api"+path, {...options, headers, cache:"no-store"});
  } catch {
    throw new Error("Не удалось связаться с сервером LDCoin. Проверь подключение.");
  }
  const raw = await response.text();
  let data = {};
  try { data = raw ? JSON.parse(raw) : {}; }
  catch { data = {detail:raw.slice(0,240) || "Сервер вернул пустой ответ"}; }
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || data);
    throw new Error("API "+response.status+": "+(detail || "ошибка сервера"));
  }
  return data;
}
function card(title, body, sub="") {
  return '<article class="stat-card"><span>'+esc(title)+'</span><strong>'+esc(body)+'</strong><small>'+esc(sub)+'</small></article>';
}
function empty(message) { return '<article class="stat-card"><span>'+esc(message)+'</span></article>'; }
function setActive(section) {
  document.querySelectorAll(".nav").forEach(x=>x.classList.toggle("active",x.dataset.section===section));
}

async function home() {
  loading();
  const [m, jobs, board] = await Promise.all([api("/me"), api("/jobs"), api("/leaderboard")]);
  me = m;
  const jobOptions = jobs.map(j=>'<option value="'+esc(j.key)+'" '+(j.key===m.job?'selected':'')+'>'+esc(j.name)+' — '+Number(j.salary).toLocaleString("ru-RU")+' LD / '+esc(j.cooldown)+' ч</option>').join("");
  $("content").innerHTML =
    '<div class="welcome"><div><div class="eyebrow light">ТВОЁ ПРОСТРАНСТВО</div><h2 id="hello"></h2><p>Твоя игровая экономика — в одном месте.</p></div><div class="coin-art">Ł</div></div>'+
    '<div class="stats-grid">'+
      '<article class="stat-card balance"><span>Баланс</span><strong>'+Number(m.balance).toLocaleString("ru-RU")+'</strong><small>LD Coin</small></article>'+
      '<article class="stat-card"><span>Уровень</span><strong>'+esc(m.level)+'</strong><small>'+Number(m.xp).toLocaleString("ru-RU")+' XP</small></article>'+
      '<article class="stat-card"><span>Питомцы</span><strong>'+esc(m.pets)+'</strong><small>'+esc(m.active_pets)+' активных</small></article></div>'+
    '<div class="section-head"><div><div class="eyebrow">ПРОФЕССИЯ</div><h2>Работа</h2></div></div>'+
    '<div class="actions"><select id="job-select" class="action" '+(m.job?'disabled':'')+'>'+jobOptions+'</select>'+(m.job?'<button id="job-quit" class="action">Уволиться · уровень '+esc(m.job_level)+'</button>':'<button id="job-btn" class="action">Выбрать профессию</button>')+'</div>'+
    '<div class="section-head" style="margin-top:26px"><div><div class="eyebrow">БЫСТРЫЕ ДЕЙСТВИЯ</div><h2>Твой следующий шаг</h2></div></div>'+
    '<div class="actions"><button id="bank-btn" class="action primary">Получить награду банка <span>↗</span></button><button id="work-btn" class="action">Завершить смену <span>→</span></button></div>'+
    '<div class="section-head" style="margin-top:28px"><h2>🏆 Топ игроков</h2></div>'+
    '<article class="stat-card leaderboard">'+board.top.map(x=>'<div class="leader-row"><span>'+esc(x.medal)+'</span><strong>'+(x.username?'@'+esc(x.username):esc(x.name))+'</strong><b>'+Number(x.balance).toLocaleString("ru-RU")+' 🪙</b></div>').join("")+'</article>';
  $("hello").textContent = "Привет, "+(m.name || "пользователь")+"!";
  $("avatar").textContent = (m.name || "L").slice(0,1).toUpperCase();
  if (m.is_owner && !$("admin-nav")) {
    const nav = document.createElement("button");
    nav.id="admin-nav"; nav.className="nav"; nav.dataset.section="admin";
    nav.innerHTML="⚙ <span>Админ-панель</span>"; $("navigation").append(nav);
  }
}

async function renderSection(section) {
  if (section === "home") return home();

  if (section === "games") {
    const rows = await api("/games");
    $("content").innerHTML = '<div class="section-head"><h2>🎮 Игры</h2><small>Без ставок и потери монет. Повторный запуск каждой игры — через час.</small></div><div class="stats-grid">'+rows.map(g=>'<article class="stat-card"><strong>'+esc(g.name)+'</strong><small>'+esc(g.description)+'</small><button class="action primary" data-action="game-play" data-game="'+esc(g.key)+'">Играть</button></article>').join("")+'</div>';
    return;
  }
  if (section === "catalog") {
    const [eggs,items] = await Promise.all([api("/eggs"),api("/shop")]);
    $("content").innerHTML = '<div class="section-head"><h2>🥚 Яйца LDCoin</h2></div><div class="stats-grid">'+eggs.map(x=>'<article class="stat-card"><strong>'+esc(x.name)+'</strong><span>'+Number(x.price).toLocaleString("ru-RU")+' 🪙</span><small>'+x.odds.map(o=>esc(o.name)+" — "+o.chance+"%").join("<br>")+'</small><button class="action primary" data-action="egg-buy" data-key="'+esc(x.key)+'">Купить и открыть</button></article>').join("")+'</div><div class="section-head"><h2>📦 Товары</h2></div><div class="stats-grid">'+(items.length?items.map(p=>'<article class="stat-card"><strong>'+esc(p.name)+'</strong><small>'+Number(p.price).toLocaleString("ru-RU")+' 🪙</small><button class="action" data-action="shop-buy" data-key="'+esc(p.key)+'">Купить</button></article>').join(""):empty("Каталог товаров пока пуст."))+'</div>';
    return;
  }
  if (section === "transfers") {
    $("content").innerHTML = '<div class="section-head"><h2>💸 Перевод LDCoin</h2><small>Лимит одного перевода — 200 000 монет.</small></div><form id="transfer-form" class="actions"><input id="recipient" type="number" min="1" placeholder="Telegram ID получателя" required><input id="amount" type="number" min="1" max="200000" placeholder="Сумма" required><button class="action primary" type="submit">Перевести ↗</button></form>';
    return;
  }
  if (section === "profile") {
    const m = await api("/profile");
    $("content").innerHTML = '<div class="stats-grid">'+card("Username",m.username?"@"+m.username:m.name||"—","Публичный профиль")+card("Место в топе","#"+m.rank,"Рейтинг по балансу")+card("Баланс",Number(m.balance).toLocaleString("ru-RU"),"LDCoin")+card("Игр сыграно",m.games_played,"Всего раундов")+'</div>'+
      '<div class="section-head"><h2>🎁 Предметы и услуги</h2></div><div class="stats-grid">'+(m.items.length?m.items.map(x=>card(x.name,x.quantity,"В инвентаре")).join(""):empty("Покупок пока нет."))+'</div>';
    return;
  }
  if (section === "pets") {
    const rows = await api("/pets");
    $("content").innerHTML = '<div class="stats-grid">'+(rows.length ? rows.map(p=>'<article class="stat-card"><span>'+esc(p.rarity)+'</span><strong>'+esc(p.name)+'</strong><small>'+Number(p.income_per_hour).toLocaleString("ru-RU")+' LD / час</small><button class="action" data-action="pet-toggle" data-id="'+esc(p.id)+'">'+(p.active?'Отключить':'Активировать')+'</button></article>').join("") : empty("Питомцев пока нет."))+'</div>';
    return;
  }
  if (section === "shop") {
    const rows = await api("/shop");
    $("content").innerHTML = '<div class="stats-grid">'+(rows.length ? rows.map(p=>'<article class="stat-card"><span>'+esc(p.category)+'</span><strong>'+esc(p.name)+'</strong><small>'+Number(p.price).toLocaleString("ru-RU")+' LD</small><button class="action primary" data-action="shop-buy" data-key="'+esc(p.key)+'">Купить</button></article>').join("") : empty("Магазин пока пуст. Новые товары появятся после добавления каталога."))+'</div>';
    return;
  }
  if (section === "friends") {
    const rows = await api("/friends");
    $("content").innerHTML = '<div class="section-head"><div><div class="eyebrow">СООБЩЕСТВО</div><h2>Добавить друга</h2></div></div><form id="friend-form" class="actions"><input id="friend-id" type="number" min="1" placeholder="Telegram ID пользователя" required><button class="action primary" type="submit">Отправить заявку</button></form><div class="section-head" style="margin-top:24px"><h2>Список друзей и заявок</h2></div><div class="stats-grid">'+(rows.length ? rows.map(f=>'<article class="stat-card"><span>'+esc(f.status)+'</span><strong>Связь LDCoin</strong><small>'+esc(f.requester_id===me?.id?'Исходящая заявка':'Входящая или подтверждённая связь')+'</small>'+(f.status==='pending'&&f.addressee_id===me?.id?'<button class="action" data-action="friend-accept" data-id="'+esc(f.id)+'">Принять</button>':'')+'</article>').join("") : empty("Пока нет друзей или заявок."))+'</div>';
    return;
  }
  const endpoints = {inventory:"/inventory",market:"/market",quests:"/quests",notifications:"/notifications"};
  if (endpoints[section]) {
    const rows = await api(endpoints[section]);
    if (section === "notifications") {
      $("content").innerHTML = '<div class="stats-grid">'+(rows.length ? rows.map(n=>'<article class="stat-card"><span>'+esc(n.category)+(n.is_read?' · прочитано':' · новое')+'</span><strong>'+esc(n.title)+'</strong><small>'+esc(n.body)+'</small>'+(n.is_read?'':'<button class="action" data-action="notification-read" data-id="'+esc(n.id)+'">Отметить прочитанным</button>')+'</article>').join("") : empty("Уведомлений пока нет."))+'</div>';
      return;
    }
    const labels = {inventory:["name","quantity"],market:["title","unit_price"],quests:["title","description"]};
    const [main,secondary] = labels[section];
    $("content").innerHTML = '<div class="section-head"><div><div class="eyebrow">L D C O I N</div><h2>'+esc(titles[section])+'</h2></div></div><div class="stats-grid">'+(rows.length ? rows.map(x=>card(x[main]??"—",x[secondary]??"",section==="market"?"LD за единицу":"")).join("") : empty("Здесь пока пусто."))+'</div>';
    return;
  }
  if (section === "settings") {
    const s = await api("/settings");
    $("content").innerHTML = '<div class="section-head"><div><div class="eyebrow">ПРИЛОЖЕНИЕ</div><h2>Настройки</h2></div></div><article class="stat-card"><span>Тема интерфейса</span><select id="theme-select" class="action"><option value="lavender" '+(s.theme==='lavender'?'selected':'')+'>Лавандовая</option><option value="light" '+(s.theme==='light'?'selected':'')+'>Светлая</option><option value="dark" '+(s.theme==='dark'?'selected':'')+'>Тёмная</option></select><button id="theme-save" class="action primary">Сохранить тему</button><small>Настройка сохраняется в профиле аккаунта.</small></article><article class="stat-card"><span>Авторизация</span><strong>Telegram Web App</strong><small>Данные аккаунта проверяются по подписи Telegram.</small></article>';
    return;
  }
  if (section === "admin") return showAdmin();
}

async function openSection(section) {
  activeSection = section;
  $("page-title").textContent = titles[section] || "LDCoin";
  $("notice").hidden = true;
  loading("Открываем раздел «"+(titles[section]||section)+"»…");
  try { await renderSection(section); setActive(section); }
  catch (error) {
    $("content").innerHTML = '<article class="stat-card"><strong>Не удалось загрузить раздел</strong><small>'+esc(error.message)+'</small><button id="retry-btn" class="action">Повторить</button></article>';
    notice(error.message);
  }
}
async function showAdmin() {
  const [s,users,items] = await Promise.all([api("/admin/stats"),api("/admin/users"),api("/shop")]);
  const max = Math.max(1,...s.daily_events.map(x=>x.count));
  const bars = s.daily_events.map(x=>'<div class="bar-col"><div class="bar" style="height:'+Math.max(3,x.count/max*100)+'%"></div><small>'+esc(x.date.slice(5))+'</small></div>').join("");
  $("content").innerHTML =
    '<div class="stats-grid">'+card("Всего пользователей",s.total_users,"Зарегистрировано")+card("Активных за сутки",s.active_today,"Уникальные пользователи")+card("Действий за сутки",s.events_today,"События")+'</div>'+
    '<article class="stat-card chart-card"><span>Активность за 7 дней</span><div class="chart">'+bars+'</div></article>'+
    '<div class="section-head"><h2>💰 Управление балансом</h2></div>'+
    '<form id="admin-balance-form" class="actions"><input id="admin-tg" type="number" placeholder="Telegram ID" required><input id="admin-amount" type="number" min="1" placeholder="Количество LDCoin" required><select id="admin-op"><option value="credit">➕ Выдать</option><option value="debit">➖ Забрать</option><option value="set">🔄 Установить баланс</option></select><button class="action primary" type="submit">Выполнить</button></form>'+
    '<div class="section-head"><h2>🛍️ Добавить товар</h2></div>'+
    '<form id="admin-item-form" class="actions"><input id="item-key" placeholder="Ключ товара" required><input id="item-name" placeholder="Название" required><input id="item-category" placeholder="Категория" value="item"><input id="item-price" type="number" min="0" placeholder="Цена" required><button class="action primary" type="submit">Добавить в каталог</button></form>'+
    '<div class="section-head"><h2>👥 Пользователи</h2></div><div class="stats-grid">'+users.map(u=>'<article class="stat-card"><strong>'+(u.username?'@'+esc(u.username):esc(u.name))+'</strong><span>ID: '+u.telegram_id+'</span><small>'+Number(u.balance).toLocaleString("ru-RU")+' 🪙 · '+esc(u.status)+'</small><button class="action" data-action="user-balance" data-id="'+u.telegram_id+'">Посмотреть баланс</button><button class="action" data-action="user-status" data-id="'+u.telegram_id+'" data-status="'+esc(u.status)+'">'+(u.status==="active"?"Заблокировать":"Разблокировать")+'</button></article>').join("")+'</div>'+
    '<div class="section-head"><h2>📦 Управление каталогом</h2></div><div class="stats-grid">'+(items.length?items.map(x=>'<article class="stat-card"><strong>'+esc(x.name)+'</strong><small>'+Number(x.price).toLocaleString("ru-RU")+' 🪙 · '+esc(x.category)+'</small><button class="action" data-action="product-edit" data-key="'+esc(x.key)+'" data-name="'+esc(x.name)+'" data-category="'+esc(x.category)+'" data-price="'+x.price+'">Изменить</button><button class="action" data-action="product-delete" data-key="'+esc(x.key)+'">Удалить</button></article>').join(""):empty("В каталоге пока нет товаров."))+'</div>';
}


$("content").addEventListener("click", async e => {
  const button = e.target.closest("button");
  if (!button) return;
  const id = button.id;
  const action = button.dataset.action;
  button.disabled = true;
  try {
    if (id === "bank-btn") { const r=await api("/bank",{method:"POST"}); notice("Банк начислил "+r.amount+" LD Coin.","success"); await home(); }
    else if (id === "work-btn") { const r=await api("/work",{method:"POST"}); notice("За смену начислено "+r.amount+" LD Coin.","success"); await home(); }
    else if (id === "job-btn") { await api("/jobs/select",{method:"POST",body:JSON.stringify({job_key:$("job-select").value})}); notice("Профессия выбрана.","success"); await home(); }
    else if (id === "job-quit") { await api("/jobs/quit",{method:"POST"}); notice("Ты уволился. Сменить профессию можно будет через 12 часов.","success"); await home(); }
    else if (id === "retry-btn") await load();
    else if (action === "pet-toggle") { await api("/pets/"+encodeURIComponent(button.dataset.id)+"/toggle",{method:"POST"}); notice("Состояние питомца обновлено.","success"); await openSection("pets"); }
    else if (action === "shop-buy") { const r=await api("/shop/"+encodeURIComponent(button.dataset.key)+"/buy",{method:"POST"}); notice("Покупка выполнена: "+r.item,"success"); await openSection("catalog"); }
    else if (action === "egg-buy") { const r=await api("/eggs/"+encodeURIComponent(button.dataset.key)+"/buy",{method:"POST"}); notice("Из яйца появился питомец: "+r.pet+"!","success"); await openSection("catalog"); }
    else if (action === "user-balance") { const r=await api("/admin/users/"+button.dataset.id); notice((r.username?"@"+r.username:r.name)+" · "+Number(r.balance).toLocaleString("ru-RU")+" LDCoin · "+r.status,"success"); }
    else if (action === "product-edit") { const name=prompt("Новое название товара",button.dataset.name); if(name===null)return; const price=Number(prompt("Новая цена",button.dataset.price)); if(!Number.isFinite(price)||price<0)return; await api("/admin/catalog/"+encodeURIComponent(button.dataset.key),{method:"PUT",body:JSON.stringify({item_key:button.dataset.key,name,category:button.dataset.category,price,active:true})}); notice("Товар обновлён.","success"); await showAdmin(); }
    else if (action === "product-delete") { if(!confirm("Убрать товар из каталога?"))return; await api("/admin/catalog/"+encodeURIComponent(button.dataset.key),{method:"DELETE"}); notice("Товар удалён из каталога.","success"); await showAdmin(); }
    else if (action === "user-status") { const banned=button.dataset.status!=="active"; await api("/admin/"+(banned?"unban/":"ban/")+button.dataset.id,{method:"POST"}); notice(banned?"Пользователь разблокирован.":"Пользователь заблокирован.","success"); await showAdmin(); }
    else if (action === "user-balance") { const r=await api("/admin/users/"+button.dataset.id); notice((r.username?"@"+r.username:r.name)+" · "+Number(r.balance).toLocaleString("ru-RU")+" LDCoin · "+r.status,"success"); }
    else if (action === "user-status") { const banned=button.dataset.status!=="active"; await api("/admin/"+(banned?"unban/":"ban/")+button.dataset.id,{method:"POST"}); notice(banned?"Пользователь разблокирован.":"Пользователь заблокирован.","success"); await showAdmin(); }
    else if (action === "product-edit") { const name=prompt("Новое название товара",button.dataset.name); if(name===null)return; const price=Number(prompt("Новая цена",button.dataset.price)); if(!Number.isFinite(price)||price<0)return; await api("/admin/catalog/"+encodeURIComponent(button.dataset.key),{method:"PUT",body:JSON.stringify({item_key:button.dataset.key,name,category:button.dataset.category,price,active:true})}); notice("Товар обновлён.","success"); await showAdmin(); }
    else if (action === "product-delete") { if(!confirm("Убрать товар из каталога?"))return; await api("/admin/catalog/"+encodeURIComponent(button.dataset.key),{method:"DELETE"}); notice("Товар удалён из каталога.","success"); await showAdmin(); }
    else if (action === "game-play") { const game=button.dataset.game; const body={game}; if(game==="guess"){const guess=Number(prompt("Угадай число от 1 до 6")); if(!Number.isInteger(guess)||guess<1||guess>6)return; body.guess=guess;} const r=await api("/games/play",{method:"POST",body:JSON.stringify(body)}); notice(r.result+" · награда: "+r.reward+" LDCoin","success"); await openSection("games"); }
    else if (action === "friend-accept") { await api("/friends/"+encodeURIComponent(button.dataset.id)+"/accept",{method:"POST"}); notice("Заявка принята.","success"); await openSection("friends"); }
    else if (action === "notification-read") { await api("/notifications/"+encodeURIComponent(button.dataset.id)+"/read",{method:"POST"}); await openSection("notifications"); }
    else if (id === "theme-save") { const r=await api("/settings/theme",{method:"PUT",body:JSON.stringify({theme:$("theme-select").value})}); document.documentElement.dataset.theme = r.theme; notice("Тема сохранена: "+r.theme,"success"); }
  } catch(error) { notice(error.message); }
  finally { if (button.isConnected) button.disabled=false; }
});

$("content").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    if (e.target.id === "transfer-form") {
      const r=await api("/transfers",{method:"POST",body:JSON.stringify({recipient_telegram_id:Number($("recipient").value),amount:Number($("amount").value)})});
      notice("Перевод выполнен. Остаток: "+Number(r.balance).toLocaleString("ru-RU")+" LD","success"); await home();
    } else if (e.target.id === "admin-balance-form") {
      const payload={telegram_id:Number($("admin-tg").value),amount:Number($("admin-amount").value),reason:"Изменение баланса администратором"};
      await api("/admin/"+$("admin-op").value,{method:"POST",body:JSON.stringify(payload)});
      notice("Баланс обновлён.","success"); await showAdmin();
    } else if (e.target.id === "admin-item-form") {
      const payload={item_key:$("item-key").value,name:$("item-name").value,category:$("item-category").value,price:Number($("item-price").value),active:true};
      await api("/admin/catalog",{method:"POST",body:JSON.stringify(payload)});
      notice("Товар добавлен.","success"); await showAdmin();
    } else if (e.target.id === "admin-balance-form") {
      const telegram_id=Number($("admin-tg").value), amount=Number($("admin-amount").value), op=$("admin-op").value;
      const payload=op==="set"?{telegram_id,balance:amount}:{telegram_id,amount,reason:"Изменение баланса администратором"};
      await api(op==="set"?"/admin/balance":"/admin/"+op,{method:op==="set"?"PUT":"POST",body:JSON.stringify(payload)});
      notice("Баланс обновлён.","success"); await showAdmin();
    } else if (e.target.id === "admin-item-form") {
      const payload={item_key:$("item-key").value,name:$("item-name").value,category:$("item-category").value,price:Number($("item-price").value),active:true};
      await api("/admin/catalog",{method:"POST",body:JSON.stringify(payload)});
      notice("Товар добавлен.","success"); await showAdmin();
    } else if (e.target.id === "friend-form") {
      await api("/friends/request",{method:"POST",body:JSON.stringify({telegram_id:Number($("friend-id").value)})});
      notice("Заявка отправлена.","success"); await openSection("friends");
    }
  } catch(error) { notice(error.message); }
});

$("navigation").addEventListener("click", e => {
  const button=e.target.closest(".nav");
  if (button) openSection(button.dataset.section||"home");
});

async function load() {
  if (!initData) {
    $("content").innerHTML = '<article class="stat-card"><strong>Нужен запуск из Telegram</strong><small>Закрой это окно и открой Mini App кнопкой «Открыть LDCoin» в личном чате с ботом.</small></article>';
    notice("Telegram не передал данные авторизации. Открой приложение из личного чата с ботом.");
    return;
  }
  const prefs = await api("/settings");
  document.documentElement.dataset.theme = prefs.theme || "lavender";
  const requested = new URLSearchParams(window.location.search).get("section") || "home";
  await openSection(titles[requested] ? requested : "home");
}
load().catch(error => {
  const message = error?.message || "Неизвестная ошибка запуска Mini App.";
  $("content").innerHTML =
    '<article class="stat-card"><strong>Не удалось запустить LDCoin</strong>' +
    '<small>' + esc(message) + '</small>' +
    '<button id="retry-btn" class="action primary">Повторить подключение</button>' +
    '<small>Если ошибка повторяется, открой Mini App заново из личного чата с ботом.</small></article>';
  notice(message);
});
