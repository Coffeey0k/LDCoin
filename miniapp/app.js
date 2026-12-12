const tg = window.Telegram?.WebApp;
tg?.ready();
tg?.expand();
const initData = tg?.initData || "";
const $ = id => document.getElementById(id);
let me = null;
let activeSection = "home";
const titles = {
  home:"Lavender Dream", games:"Игры", catalog:"Каталог", transfers:"Переводы", profile:"Профиль", pets:"Питомцы", jobs:"Работа", friends:"Друзья", inventory:"Инвентарь", market:"Рынок", quests:"Задания", notifications:"Уведомления", settings:"Настройки", admin:"Админ-панель"
};
const THEME_OPTIONS = [{"key":"lavender","name":"Lavender Dream","description":"Фирменное оформление LDCoin","bg":"#14112b","surface":"#1e1a3f","accent":"#8b5cf6"},{"key":"dark","name":"Тёмная","description":"Альтернативная цветовая палитра","bg":"#1a1a1f","surface":"#26262c","accent":"#6b7280"},{"key":"light","name":"Светлая","description":"Альтернативная цветовая палитра","bg":"#f4f1ff","surface":"#ffffff","accent":"#7c3aed"},{"key":"neon","name":"Неоновая","description":"Альтернативная цветовая палитра","bg":"#0a0015","surface":"#14002b","accent":"#ff00ff"},{"key":"autumn","name":"Осенняя","description":"Альтернативная цветовая палитра","bg":"#2b1810","surface":"#3d2218","accent":"#8b1e1e"},{"key":"azure","name":"Лазурная","description":"Альтернативная цветовая палитра","bg":"#0a2540","surface":"#0f3457","accent":"#0284c7"},{"key":"sand","name":"Песочная","description":"Альтернативная цветовая палитра","bg":"#f5e6c8","surface":"#faf0d7","accent":"#c19a6b"},{"key":"white","name":"Белая (райская)","description":"Альтернативная цветовая палитра","bg":"#fef8ff","surface":"#ffffff","accent":"#c4b5fd"},{"key":"green","name":"Зелёная","description":"Альтернативная цветовая палитра","bg":"#1a2416","surface":"#24331d","accent":"#4d7c0f"},{"key":"hell","name":"Адская","description":"Альтернативная цветовая палитра","bg":"#1a0000","surface":"#2b0808","accent":"#dc2626"},{"key":"orange","name":"Чёрно-оранжевая","description":"Альтернативная цветовая палитра","bg":"#0a0a0a","surface":"#1a1a1a","accent":"#ff6b00"},{"key":"paper","name":"Бумажная (крафт)","description":"Альтернативная цветовая палитра","bg":"#d9c9a3","surface":"#ebdcb8","accent":"#a67c52"},{"key":"glass","name":"Стеклянная","description":"Полупрозрачные панели и мягкое размытие","bg":"#1e3a5f","surface":"rgba(255,255,255,0.1)","accent":"#4a90e2"},{"key":"pixel","name":"Пиксельная","description":"Пиксельный стиль с угловатыми карточками","bg":"#0d0221","surface":"#1a0a3e","accent":"#ff2e63"},{"key":"terminal","name":"Ретро-терминал","description":"Моноширинный стиль терминала","bg":"#0a0e0a","surface":"#0f140f","accent":"#00ff41"},{"key":"ice","name":"Ледяная","description":"Альтернативная цветовая палитра","bg":"#0c1a2b","surface":"#122a44","accent":"#38bdf8"},{"key":"graphite","name":"Графитовая","description":"Альтернативная цветовая палитра","bg":"#18181b","surface":"#27272a","accent":"#52525b"},{"key":"rgb","name":"RGB","description":"Альтернативная цветовая палитра","bg":"#0a0015","surface":"#1a0030","accent":"#ff00ff"},{"key":"ocean","name":"Океаническая глубина","description":"Альтернативная цветовая палитра","bg":"#0a1e3c","surface":"rgba(10, 60, 100, 0.6)","accent":"#0088cc"}];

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
  const [m,jobs,board,p] = await Promise.all([api("/me"),api("/jobs"),api("/leaderboard"),api("/profile")]);
  me=m;
  const job=jobs.find(j=>j.key===m.job);
  $("content").innerHTML =
    '<h2 class="section-head">Lavender Dream</h2>'+
    '<div class="home-tiles">'+
      '<button class="home-tile" data-open-section="catalog"><span class="tile-icon">🛒</span>Каталог</button>'+
      '<button class="home-tile" data-open-section="transfers"><span class="tile-icon">💸</span>Переводы</button>'+
      '<button class="home-tile" data-open-section="jobs"><span class="tile-icon">💼</span>Работа</button>'+
      '<button class="home-tile" data-open-section="games"><span class="tile-icon">🎮</span>Игры</button>'+
      '<button class="home-tile" data-open-section="pets"><span class="tile-icon">🐾</span>Питомцы</button>'+
      '<button class="home-tile" data-open-section="friends"><span class="tile-icon">👥</span>Друзья</button>'+
      '<button class="home-tile" data-open-section="quests"><span class="tile-icon">📋</span>Задания</button>'+
      '<button class="home-tile" data-open-section="settings"><span class="tile-icon">🎨</span>Темы</button>'+
      '<button class="home-tile" data-open-section="inventory"><span class="tile-icon">🎒</span>Инвентарь</button>'+
      '<button class="home-tile" data-open-section="notifications"><span class="tile-icon">🔔</span>Уведомления</button>'+
    '</div>'+
    '<article class="profile-hero"><div class="username">@'+esc(m.username||m.name||"user")+'</div><div class="big-balance">'+Number(m.balance).toLocaleString("ru-RU")+' 🪙</div><div class="profile-pills"><span>🏆 Топ #'+esc(p.rank)+'</span><span>🐾 Питомцы: '+Number(m.active_pets||0)+'</span></div></article>'+
    '<article class="stat-card"><strong>Профессия</strong><span>'+(job?esc(job.name)+' · Уровень '+esc(m.job_level||1):'Пока не выбрана')+'</span><small>'+(job?Number(job.salary).toLocaleString("ru-RU")+' LDCoin за смену':'Выбери профессию в разделе «Работа».')+'</small></article>'+
    '<article class="stat-card" style="margin-top:14px"><strong>Статистика игр</strong><div class="leader-row"><span>Сыграно игр</span><b>'+Number(p.games_played||0).toLocaleString("ru-RU")+'</b></div><div class="leader-row"><span>Покупки</span><b>'+Number(p.items.length).toLocaleString("ru-RU")+'</b></div></article>'+
    '<div class="section-head"><h2>🏆 Топ игроков</h2></div><article class="stat-card leaderboard">'+board.top.map(x=>'<div class="leader-row"><span>'+esc(x.medal)+'</span><strong>'+(x.username?'@'+esc(x.username):esc(x.name))+'</strong><b>'+Number(x.balance).toLocaleString("ru-RU")+' 🪙</b></div>').join("")+'</article>';
  $("avatar").textContent=(m.name||"L").slice(0,1).toUpperCase();
  if (m.is_admin) {
    ["navigation","mobile-navigation"].forEach(id=>{
      const nav=$(id);
      if(nav&&!nav.querySelector('[data-section="admin"]')){
        const item=document.createElement("button");
        item.className="nav";item.dataset.section="admin";item.textContent="⚙";
        const label=document.createElement("span");label.textContent="Админ";item.append(label);nav.append(item);
      }
    });
  }
}

async function renderCatalog(tab="services") {
  const [eggs,items] = await Promise.all([api("/eggs"),api("/shop")]);
  const services = items.filter(item => item.category === "service" || item.category === "service_request");
  const tabs = '<div class="actions catalog-tabs">'+
    '<button class="action '+(tab==="services"?'primary':'')+'" data-catalog-tab="services">🛍️ Услуги</button>'+
    '<button class="action '+(tab==="eggs"?'primary':'')+'" data-catalog-tab="eggs">🥚 Яйца питомцев</button>'+
  '</div>';
  if (tab === "eggs") {
    $("content").innerHTML = tabs+
      '<div class="section-head"><h2>🥚 Яйца питомцев</h2><small>Выбери яйцо, чтобы получить случайного питомца.</small></div>'+
      '<div class="stats-grid">'+eggs.map(x=>'<article class="stat-card"><strong>'+esc(x.name)+'</strong><span>'+Number(x.price).toLocaleString("ru-RU")+' 🪙</span><small>'+(x.hidden?"Содержимое неизвестно до покупки":x.odds.map(o=>esc(o.name)+" — "+o.chance+"%").join("<br>"))+'</small><button class="action primary" data-action="egg-buy" data-key="'+esc(x.key)+'">Купить и открыть</button></article>').join("")+'</div>';
    return;
  }
  $("content").innerHTML = tabs+
    '<div class="section-head"><h2>🛍️ Услуги и возможности</h2><small>Покупки сохраняются в инвентаре. Запросы на разбан и админку рассматривает владелец.</small></div>'+
    '<div class="stats-grid">'+(services.length?services.map(item=>'<article class="stat-card"><strong>'+esc(item.name)+'</strong><span>'+Number(item.price).toLocaleString("ru-RU")+' LDCoin</span><small>'+esc(item.description||"")+'</small><button class="action primary" data-action="shop-buy" data-key="'+esc(item.key)+'">'+(item.category==="service_request"?"Отправить запрос":"Купить")+'</button></article>').join(""):empty("Каталог услуг пока пуст."))+'</div>';
}

async function renderSection(section) {
  if (section === "home") return home();

  if (section === "games") {
    const rows = await api("/games");
    $("content").innerHTML = '<div class="section-head"><h2>🎮 Игры</h2><small>Без ставок и потери монет. Повторный запуск каждой игры — через час.</small></div><div class="stats-grid">'+rows.map(g=>'<article class="stat-card"><strong>'+esc(g.name)+'</strong><small>'+esc(g.description)+'</small><button class="action primary" data-action="game-play" data-game="'+esc(g.key)+'">Играть</button></article>').join("")+'</div>';
    return;
  }
  if (section === "catalog") return renderCatalog("services");
  if (section === "transfers") {
    $("content").innerHTML = '<div class="section-head"><h2>💸 Перевод LDCoin</h2><small>Лимит одного перевода — 200 000 монет.</small></div><form id="transfer-form" class="actions"><input id="recipient" type="number" min="1" placeholder="Telegram ID получателя" required><input id="amount" type="number" min="1" max="200000" placeholder="Сумма" required><button class="action primary" type="submit">Перевести ↗</button></form>';
    return;
  }
  if (section === "profile") {
    const [m,pets] = await Promise.all([api("/profile"),api("/pets")]);
    $("content").innerHTML = '<div class="stats-grid">'+card("Username",m.username?"@"+m.username:m.name||"—","Публичный профиль")+card("Место в топе","#"+m.rank,"Рейтинг по балансу")+card("Баланс",Number(m.balance).toLocaleString("ru-RU"),"LDCoin")+card("Игр сыграно",m.games_played,"Всего раундов")+'</div>'+
      '<article class="stat-card"><span>🎨 Персонализация</span><strong>Оформление LDCoin</strong><small>Выбери одну из 19 тем и настрой внешний вид приложения.</small><button class="action primary" data-open-section="settings">Открыть настройки</button></article>'+
      '<div class="section-head"><h2>🎁 Предметы и услуги</h2></div><div class="stats-grid">'+(m.items.length?m.items.map(x=>card(x.name,x.quantity,"В инвентаре")).join(""):empty("Покупок пока нет."))+'</div>'+
      '<div class="section-head"><h2>🐾 Мои питомцы</h2></div><div class="stats-grid">'+(pets.length?pets.map(p=>'<article class="stat-card"><strong>'+esc(p.name)+'</strong><small>'+esc(p.rarity)+'</small><button class="action" data-action="pet-toggle" data-id="'+esc(p.id)+'">'+(p.active?"Отключить":"Активировать")+'</button></article>').join(""):empty("Питомцев пока нет."))+'</div>';
    return;
  }
  if (section === "jobs") {
    const [jobs,m]=await Promise.all([api("/jobs"),api("/me")]);
    const selected=jobs.find(j=>j.key===m.job);
    $("content").innerHTML='<div class="section-head"><h2>💼 Профессии</h2><small>Одна активная профессия. Зарплата растёт с уровнем.</small></div><div class="stats-grid">'+jobs.map(j=>'<article class="stat-card"><strong>'+esc(j.name)+'</strong><span>'+Number(j.salary).toLocaleString("ru-RU")+' 🪙 · '+esc(j.cooldown)+' ч</span><small>'+esc(j.description)+'</small><button class="action primary" data-action="job-select" data-key="'+esc(j.key)+'" '+(m.job?'disabled':'')+'>'+(m.job===j.key?'Выбрана':'Выбрать')+'</button></article>').join("")+'</div>'+(selected?'<article class="stat-card"><strong>'+esc(selected.name)+' · уровень '+esc(m.job_level||1)+'</strong><button class="action" id="job-quit">Уволиться</button><button class="action primary" id="work-btn">Работать</button></article>':'');
    return;
  }
  if (section === "pets") {
    const rows = await api("/pets");
    const hourly = rows.filter(p=>p.active).reduce((sum,p)=>sum+Number(p.income_per_hour||0),0);
    $("content").innerHTML = '<div class="section-head"><h2>🐾 Мои питомцы</h2><small>Активные питомцы приносят доход. Доход можно забрать здесь.</small></div>'+
      '<article class="stat-card"><strong>'+hourly.toLocaleString("ru-RU")+' LD / час</strong><small>Общий доход активных питомцев</small><button class="action primary" data-action="pet-collect">Забрать доход</button></article>'+
      '<div class="stats-grid">'+(rows.length ? rows.map(p=>'<article class="stat-card"><span>'+esc(p.rarity)+'</span><strong>'+esc(p.name)+'</strong><small>'+Number(p.income_per_hour).toLocaleString("ru-RU")+' LD / час · '+(p.active?'активен':'не активен')+'</small><button class="action" data-action="pet-toggle" data-id="'+esc(p.id)+'">'+(p.active?'Отключить':'Активировать')+'</button></article>').join("") : empty("Питомцев пока нет."))+'</div>';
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
    const selectedTheme = THEME_OPTIONS.some(theme => theme.key === s.theme) ? s.theme : "lavender";
    document.documentElement.dataset.theme = selectedTheme;
    const themeCards = THEME_OPTIONS.map(theme => {
      const selected = theme.key === selectedTheme;
      return '<button class="theme-option'+(selected?' selected':'')+'" data-action="theme-select" data-theme="'+theme.key+'" aria-pressed="'+selected+'">'+
        '<span class="theme-swatch" style="--swatch-bg:'+theme.bg+';--swatch-surface:'+theme.surface+';--swatch-accent:'+theme.accent+'"><i></i><i></i><i></i></span>'+
        '<span class="theme-copy"><strong>'+esc(theme.name)+'</strong><small>'+esc(theme.description)+'</small></span><span class="theme-check">✓</span></button>';
    }).join("");
    const currentTheme = THEME_OPTIONS.find(theme => theme.key === selectedTheme);
    $("content").innerHTML = '<div class="section-head"><div><div class="eyebrow">ПРИЛОЖЕНИЕ</div><h2>Настройки</h2><small>Выбери оформление LDCoin. Изменения сохраняются автоматически.</small></div></div>'+
      '<div class="theme-grid">'+themeCards+'</div>'+
      '<p class="theme-status" id="theme-status">Сейчас выбрана тема: '+esc(currentTheme.name)+'</p>'+
      '<article class="stat-card"><span>Авторизация</span><strong>Telegram Web App</strong><small>Данные аккаунта проверяются по подписи Telegram.</small></article>';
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
  const requests = me?.is_owner ? await api("/admin/catalog-requests") : [];
  const max = Math.max(1,...s.daily_events.map(x=>x.count));
  const bars = s.daily_events.map(x=>'<div class="bar-col"><div class="bar" style="height:'+Math.max(3,x.count/max*100)+'%"></div><small>'+esc(x.date.slice(5))+'</small></div>').join("");
  $("content").innerHTML =
    '<div class="stats-grid">'+card("Всего пользователей",s.total_users,"Зарегистрировано")+card("Активных за сутки",s.active_today,"Уникальные пользователи")+card("Действий за сутки",s.events_today,"События")+'</div>'+
    '<article class="stat-card chart-card"><span>Активность за 7 дней</span><div class="chart">'+bars+'</div></article>'+
    '<div class="section-head"><h2>💰 Управление балансом</h2></div>'+
    '<form id="admin-balance-form" class="actions"><input id="admin-tg" type="number" placeholder="Telegram ID" required><input id="admin-amount" type="number" min="1" placeholder="Количество LDCoin" required><select id="admin-op"><option value="credit">➕ Выдать</option><option value="debit">➖ Забрать</option><option value="set">🔄 Установить баланс</option></select><button class="action primary" type="submit">Выполнить</button></form>'+
    '<div class="section-head"><h2>🛍️ Добавить товар</h2></div>'+
    '<form id="admin-item-form" class="actions"><input id="item-key" placeholder="Ключ товара" required><input id="item-name" placeholder="Название" required><input id="item-category" placeholder="Категория" value="item"><input id="item-price" type="number" min="0" placeholder="Цена" required><button class="action primary" type="submit">Добавить в каталог</button></form>'+
    (me?.is_owner ? '<div class="section-head"><h2>📨 Запросы на услуги</h2><small>Разбан и админка требуют решения владельца.</small></div><div class="stats-grid">'+(requests.length?requests.map(r=>'<article class="stat-card"><span>'+esc(r.status)+'</span><strong>'+esc(r.item_name)+'</strong><small>'+(r.username?'@'+esc(r.username):esc(r.name||r.telegram_id))+' · '+r.telegram_id+'<br>'+Number(r.price).toLocaleString("ru-RU")+' LDCoin</small>'+(r.status==="pending"?'<button class="action primary" data-action="catalog-review" data-id="'+esc(r.id)+'" data-approved="true">Одобрить</button><button class="action" data-action="catalog-review" data-id="'+esc(r.id)+'" data-approved="false">Отклонить</button>':'')+'</article>').join(""):empty("Ожидающих запросов нет."))+'</div>' : '')+    '<div class="section-head"><h2>👥 Пользователи</h2></div><div class="stats-grid">'+users.map(u=>'<article class="stat-card"><strong>'+(u.username?'@'+esc(u.username):esc(u.name))+'</strong><span>ID: '+u.telegram_id+'</span><small>'+Number(u.balance).toLocaleString("ru-RU")+' 🪙 · '+esc(u.status)+'</small><button class="action" data-action="user-balance" data-id="'+u.telegram_id+'">Посмотреть баланс</button><button class="action" data-action="user-status" data-id="'+u.telegram_id+'" data-status="'+esc(u.status)+'">'+(u.status==="active"?"Заблокировать":"Разблокировать")+'</button></article>').join("")+'</div>'+
    '<div class="section-head"><h2>📦 Управление каталогом</h2></div><div class="stats-grid">'+(items.length?items.map(x=>'<article class="stat-card"><strong>'+esc(x.name)+'</strong><small>'+Number(x.price).toLocaleString("ru-RU")+' 🪙 · '+esc(x.category)+'</small><button class="action" data-action="product-edit" data-key="'+esc(x.key)+'" data-name="'+esc(x.name)+'" data-category="'+esc(x.category)+'" data-price="'+x.price+'">Изменить</button><button class="action" data-action="product-delete" data-key="'+esc(x.key)+'">Удалить</button></article>').join(""):empty("В каталоге пока нет товаров."))+'</div>';
}


$("content").addEventListener("click", async e => {
  const button = e.target.closest("button");
  if (!button) return;
  if (button.dataset.catalogTab) { await renderCatalog(button.dataset.catalogTab); return; }
  const id = button.id;
  const action = button.dataset.action;
  if (button.dataset.openSection) { openSection(button.dataset.openSection); return; }
  button.disabled = true;
  try {
    if (id === "bank-btn") { const r=await api("/bank",{method:"POST"}); notice("Банк начислил "+r.amount+" LD Coin.","success"); await home(); }
    else if (id === "work-btn") { const r=await api("/work",{method:"POST"}); notice("За смену начислено "+r.amount+" LD Coin.","success"); await home(); }
    else if (id === "job-btn") { await api("/jobs/select",{method:"POST",body:JSON.stringify({job_key:$("job-select").value})}); notice("Профессия выбрана.","success"); await home(); }
    else if (id === "job-quit") { await api("/jobs/quit",{method:"POST"}); notice("Ты уволился. Сменить профессию можно будет через 12 часов.","success"); await home(); }
    else if (id === "retry-btn") await load();
    else if (action === "job-select") { await api("/jobs/select",{method:"POST",body:JSON.stringify({job_key:button.dataset.key})}); notice("Профессия выбрана.","success"); await openSection("jobs"); }
    else if (action === "pet-toggle") { await api("/pets/"+encodeURIComponent(button.dataset.id)+"/toggle",{method:"POST"}); notice("Состояние питомца обновлено.","success"); await openSection("pets"); }
    else if (action === "pet-collect") { const r=await api("/pets/collect",{method:"POST"}); notice("Питомцы принесли "+Number(r.amount).toLocaleString("ru-RU")+" LDCoin.","success"); await openSection("pets"); }
    else if (action === "shop-buy") { const r=await api("/shop/"+encodeURIComponent(button.dataset.key)+"/buy",{method:"POST"}); notice(r.message || ("Покупка выполнена: "+r.item),"success"); await openSection("catalog"); }
    else if (action === "egg-buy") { const r=await api("/eggs/"+encodeURIComponent(button.dataset.key)+"/buy",{method:"POST"}); notice("Из яйца появился питомец: "+r.pet+"!","success"); await openSection("catalog"); }
    else if (action === "catalog-review") { const approved=button.dataset.approved==="true"; await api("/admin/catalog-requests/"+encodeURIComponent(button.dataset.id)+"/review",{method:"POST",body:JSON.stringify({approved})}); notice(approved?"Запрос одобрен.":"Запрос отклонён.","success"); await showAdmin(); }
    else if (action === "user-balance") { const r=await api("/admin/users/"+button.dataset.id); notice((r.username?"@"+r.username:r.name)+" · "+Number(r.balance).toLocaleString("ru-RU")+" LDCoin · "+r.status,"success"); }
    else if (action === "user-status") { const banned=button.dataset.status!=="active"; await api("/admin/"+(banned?"unban/":"ban/")+button.dataset.id,{method:"POST"}); notice(banned?"Пользователь разблокирован.":"Пользователь заблокирован.","success"); await showAdmin(); }
    else if (action === "product-edit") { const name=prompt("Новое название товара",button.dataset.name); if(name===null)return; const price=Number(prompt("Новая цена",button.dataset.price)); if(!Number.isFinite(price)||price<0)return; await api("/admin/catalog/"+encodeURIComponent(button.dataset.key),{method:"PUT",body:JSON.stringify({item_key:button.dataset.key,name,category:button.dataset.category,price,active:true})}); notice("Товар обновлён.","success"); await showAdmin(); }
    else if (action === "product-delete") { if(!confirm("Убрать товар из каталога?"))return; await api("/admin/catalog/"+encodeURIComponent(button.dataset.key),{method:"DELETE"}); notice("Товар удалён из каталога.","success"); await showAdmin(); }
    else if (action === "game-play") { const game=button.dataset.game; const body={game}; if(game==="guess"){const guess=Number(prompt("Угадай число от 1 до 6")); if(!Number.isInteger(guess)||guess<1||guess>6)return; body.guess=guess;} if(game==="coin"){const choice=prompt("Выбери сторону: орёл или решка"); if(!choice)return; body.choice=/ор[её]л/i.test(choice)?"heads":/решк/i.test(choice)?"tails":null; if(!body.choice){notice("Напиши «орёл» или «решка».");return;}} const r=await api("/games/play",{method:"POST",body:JSON.stringify(body)}); notice(r.result+" · награда: "+r.reward+" LDCoin","success"); await openSection("games"); }
    else if (action === "friend-accept") { await api("/friends/"+encodeURIComponent(button.dataset.id)+"/accept",{method:"POST"}); notice("Заявка принята.","success"); await openSection("friends"); }
    else if (action === "notification-read") { await api("/notifications/"+encodeURIComponent(button.dataset.id)+"/read",{method:"POST"}); await openSection("notifications"); }
    else if (action === "theme-select") {
      const requestedTheme = button.dataset.theme;
      if (!THEME_OPTIONS.some(theme => theme.key === requestedTheme)) throw new Error("Неизвестная тема оформления.");
      const r = await api("/settings/theme",{method:"PUT",body:JSON.stringify({theme:requestedTheme})});
      document.documentElement.dataset.theme = r.theme;
      document.querySelectorAll(".theme-option").forEach(option => {
        const selected = option.dataset.theme === r.theme;
        option.classList.toggle("selected",selected);
        option.setAttribute("aria-pressed",String(selected));
      });
      const selectedTheme = THEME_OPTIONS.find(theme => theme.key === r.theme);
      if ($("theme-status")) $("theme-status").textContent = "Сейчас выбрана тема: "+selectedTheme.name;
      notice("Тема сохранена: "+selectedTheme.name,"success");
    }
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

document.querySelectorAll("#navigation,#mobile-navigation").forEach(nav=>nav.addEventListener("click", e => {
  const button=e.target.closest(".nav");
  if (button) openSection(button.dataset.section||"home");
}));

async function load() {
  if (!initData) {
    $("content").innerHTML = '<article class="stat-card"><strong>Нужен запуск из Telegram</strong><small>Закрой это окно и открой Mini App кнопкой «Открыть LDCoin» в личном чате с ботом.</small></article>';
    notice("Telegram не передал данные авторизации. Открой приложение из личного чата с ботом.");
    return;
  }
  const prefs = await api("/settings");
  document.documentElement.dataset.theme = prefs.theme || "lavender";
  await openSection("home");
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
