"""Разметка страницы подключений. Одним файлом, без внешних шрифтов и скриптов: страница не обращается никуда, кроме Джарвиса."""
HTML = r"""<!doctype html>
<html lang="ru">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jarvis — подключения</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect width='24' height='24' rx='6'/%3E%3Cg stroke='%23fff' stroke-width='2.4' stroke-linecap='round'%3E%3Cpath d='M6 10v5M10 6.500v11M14 5v11M18 8.500v6'/%3E%3C/g%3E%3C/svg%3E">
<style nonce="NONCE">
:root{--bg:#0A0C0F;--field:#15181D;--control:#20242A;--hover:#2B3038;--edge:#343941;--line:#22262C;--ink:#F3F5F8;--soft:#C7CBD2;--muted:#989FA9;--blue:#92C9FF;--bad:#FFA59C;--good:#8FDDB6;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Segoe UI",-apple-system,BlinkMacSystemFont,sans-serif}
[hidden]{display:none!important}
.app{display:grid;grid-template-columns:232px minmax(0,680px);gap:56px;max-width:1040px;margin:0 auto;padding:40px 28px 80px}
aside{position:sticky;top:40px;align-self:start}
.brand{display:flex;align-items:center;gap:10px;font-weight:600;font-size:18px;margin:0 0 26px 12px}
.brand svg{width:22px;height:22px}
nav{display:grid;gap:2px}
nav button{display:flex;justify-content:space-between;align-items:center;gap:10px;width:100%;min-height:44px;padding:0 12px;border:0;border-radius:9px;background:none;color:var(--soft);text-align:left;font-weight:400}
nav button:hover{background:var(--field)}
nav button[aria-current=true]{background:var(--control);color:var(--ink);font-weight:600}
nav small{color:var(--muted);font-weight:400;font-size:13px}
nav small.on{color:var(--good)}
h1{font-size:28px;line-height:1.2;font-weight:600;letter-spacing:-.01em;margin:0 0 10px;text-wrap:balance}
h2{font-size:18px;font-weight:600;margin:34px 0 12px}
p{margin:0 0 14px;color:var(--soft);text-wrap:pretty}
a{color:var(--blue)}
.state{padding:14px 16px;border-radius:10px;background:var(--field);color:var(--soft);margin:18px 0 24px;overflow-wrap:anywhere;white-space:pre-line}
.state.on{color:var(--good)}
form{display:grid;gap:16px}
label,fieldset{display:grid;gap:6px;border:0;padding:0;margin:0;font-size:14px;color:var(--soft)}
legend{padding:0;margin-bottom:6px}
label small,.hint{color:var(--muted);font-size:13.5px;line-height:1.45}
input,select,textarea{width:100%;min-height:44px;padding:9px 13px;border:1px solid var(--edge);border-radius:9px;background:var(--field);color:var(--ink);font:inherit;font-size:16px}
textarea{min-height:132px;resize:vertical;line-height:1.55}
input::placeholder,textarea::placeholder{color:#7d8590}
:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
button{min-height:44px;padding:0 18px;border:0;border-radius:9px;background:var(--control);color:var(--ink);font:inherit;font-size:15px;font-weight:600;cursor:pointer}
button:hover{background:var(--hover)}
button:disabled{opacity:.5;cursor:default}
button.main{background:var(--ink);color:#0A0C0F}
button.main:hover{background:#d9dde3}
button.plain{background:none;color:var(--soft);font-weight:400;padding:0 10px}
button.plain:hover{color:var(--ink);background:var(--field)}
.row{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.pick{display:flex;flex-wrap:wrap;gap:8px}
.pick label{display:block;cursor:pointer}
.pick input{position:absolute;opacity:0;width:1px;min-height:1px;padding:0}
.pick span{display:inline-flex;align-items:center;min-height:44px;min-width:44px;justify-content:center;padding:0 14px;border:1px solid var(--edge);border-radius:9px;color:var(--soft);font-size:15px}
.pick input:checked+span{border-color:var(--blue);color:var(--ink);background:var(--field)}
.pick input:focus-visible+span{outline:2px solid var(--blue);outline-offset:2px}
.grow{flex:1 1 220px}
.row>.grow+button{align-self:flex-end}
.check{display:flex;align-items:center;gap:10px;min-height:44px;font-size:15px;cursor:pointer}
.check input{width:20px;min-height:20px;height:20px;accent-color:var(--blue)}
.list{list-style:none;margin:0;padding:0}
.list>li{padding:16px 0;border-top:1px solid var(--line)}
.list>li:last-child{border-bottom:1px solid var(--line)}
.top{display:flex;justify-content:space-between;gap:16px;align-items:flex-start}
.top.mid{align-items:center}
.top b{font-weight:600;overflow-wrap:anywhere}
.top p{margin:2px 0 0;font-size:14px;color:var(--muted);overflow-wrap:anywhere}
.steps{margin:8px 0 6px;padding-left:22px;color:var(--soft);font-size:15px}
.way{list-style:none;margin:26px 0 0;padding:0;counter-reset:way}
.way>li{counter-increment:way;position:relative;padding:0 0 34px 52px}
.way>li::before{content:counter(way);position:absolute;left:0;top:0;width:34px;height:34px;display:grid;place-items:center;border-radius:50%;background:var(--control);font-weight:600}
.way>li.done::before{content:"✓";background:var(--good);color:#0A0C0F}
.way>li:not(:last-child)::after{content:"";position:absolute;left:16.500px;top:42px;bottom:8px;width:1px;background:var(--edge)}
.way h2{margin:3px 0 6px}
.do{margin:0 0 16px;padding-left:22px;color:var(--soft)}
.do li{padding:5px 0}
.do button,.do .btn{margin:6px 8px 4px 0}
.btn{display:inline-flex;align-items:center;min-height:44px;padding:0 18px;border-radius:9px;background:var(--control);color:var(--ink);font-size:15px;font-weight:600;text-decoration:none}
.btn:hover{background:var(--hover)}
.btn.main{background:var(--ink);color:#0A0C0F}
.btn.main:hover{background:#d9dde3}
code{padding:2px 7px;border-radius:6px;background:var(--field);color:var(--ink);font:14px Consolas,Menlo,monospace;overflow-wrap:anywhere}
.daily{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 14px;align-items:center;padding:10px 0;border-top:1px solid var(--line)}
.daily small{display:block;color:var(--muted);font-size:13.5px}
.daily .row{flex-wrap:nowrap}
.daily input[type=time]{width:118px}
.daily select{width:auto;max-width:150px}
.empty{color:var(--muted);padding:18px 0;border-top:1px solid var(--line)}
.log time{color:var(--muted);font-size:13px;white-space:nowrap;font-variant-numeric:tabular-nums}
#toast{position:fixed;left:50%;bottom:26px;translate:-50% 0;max-width:min(560px,calc(100vw - 32px));padding:13px 18px;border-radius:10px;background:var(--ink);color:#0A0C0F;font-size:15px;box-shadow:0 8px 30px #000a;overflow-wrap:anywhere}
#toast.bad{background:#4a1f1c;color:#ffd9d5}
@media(max-width:560px){.daily{grid-template-columns:minmax(0,1fr)}.daily>.row{padding-left:30px}}
@media(max-width:820px){.app{grid-template-columns:minmax(0,1fr);gap:24px;padding:22px 18px 80px}aside{position:static}.brand{margin:0 0 14px}nav{display:flex;overflow-x:auto;margin:0 -18px;padding:3px 18px}nav button{width:auto;white-space:nowrap}nav small{display:none}.two{grid-template-columns:1fr}h1{font-size:25px}}
</style>
<div class="app">
<aside>
  <div class="brand"><svg viewBox="0 0 24 24" stroke="currentColor" stroke-width="3.400" stroke-linecap="round" aria-hidden="true"><path d="M3 10.500v4M9 5.500v14M15 2.800v13.500M21 7.500v4"/></svg>Jarvis Core</div>
  <nav aria-label="Разделы">
    <button data-tab="start">Начало<small id="n-start"></small></button>
    <button data-tab="ai">Свой ИИ<small id="n-ai"></small></button>
    <button data-tab="web">Справка<small id="n-web"></small></button>
    <button data-tab="bot">Telegram-бот<small id="n-bot"></small></button>
    <button data-tab="sub">Подписки<small id="n-sub"></small></button>
    <button data-tab="tel">С телефона<small id="n-tel"></small></button>
    <button data-tab="keys" data-win>Горячие клавиши<small id="n-keys"></small></button>
    <button data-tab="con">Коннекторы<small id="n-con"></small></button>
    <button data-tab="sc">Сценарии<small id="n-sc"></small></button>
    <button data-tab="log">Журнал<small id="n-log"></small></button>
  </nav>
</aside>
<main>
<section id="closed" hidden><h1>Страница закрыта</h1><p id="closed-why"></p></section>

<section id="start" hidden>
  <h1>Настроим Jarvis</h1>
  <p id="go-lead">Три шага, около трёх минут. Любой можно пропустить и вернуться позже.</p>
  <ol class="way">
    <li id="go-1"><h2>Ваш город</h2>
      <p>Чтобы погода, курс валют и новости были местными.</p>
      <form id="go-city-form" class="row" autocomplete="off"><label class="grow">Город<input id="go-city" maxlength="60" placeholder="Например, Ташкент" required></label><button class="main">Сохранить</button></form>
    </li>
    <li id="go-2"><h2>Telegram</h2>
      <div id="go-bot-new">
        <p>Jarvis будет писать вам в Telegram, а вы сможете давать ему команды с телефона. Для этого нужен свой бот, он бесплатный и слушает только вас.</p>
        <ol class="do">
          <li>Откройте <b>BotFather</b>, это официальный бот Telegram, который создаёт других ботов.<br><a class="btn" href="https://t.me/BotFather" target="_blank" rel="noreferrer">Открыть BotFather</a></li>
          <li>Отправьте ему команду <code>/newbot</code><br><button type="button" data-copy="/newbot">Скопировать</button></li>
          <li>Он спросит имя. Подойдёт любое, например <code>Мой Jarvis</code></li>
          <li>Потом спросит адрес бота. Можно взять этот: <code id="go-name"></code><br><button type="button" id="go-name-copy">Скопировать</button></li>
          <li>BotFather пришлёт длинное сообщение с ключом. Скопируйте его целиком и вставьте сюда. Другим этот ключ не показывайте.</li>
        </ol>
        <form id="go-bot-form" autocomplete="off"><label>Сообщение от BotFather<input id="go-token" type="password" autocomplete="off" spellcheck="false" placeholder="Вставьте сюда"></label></form>
        <p class="hint">Telegram только на телефоне? Откройте <a href="https://web.telegram.org" target="_blank" rel="noreferrer">web.telegram.org</a> и войдите по QR-коду из телефона.</p>
      </div>
      <div id="go-bot-wait" hidden>
        <p>Бот найден. Осталось показать ему, что хозяин вы: откройте бота и нажмите «Запустить».</p>
        <div class="row"><a class="btn main" id="go-link" target="_blank" rel="noreferrer">Открыть моего бота</a><button type="button" class="plain" id="go-bot-back">Начать заново</button></div>
        <p class="hint" id="go-code"></p>
      </div>
      <div id="go-bot-ok" hidden><p id="go-bot-name"></p><div class="row"><button type="button" data-go="bot">Сменить или отключить бота</button><button type="button" data-go="tel">Как управлять с телефона</button></div></div>
    </li>
    <li id="go-3"><h2>Что присылать каждый день</h2>
      <p id="go-where"></p>
      <div id="go-daily"></div>
      <div class="row"><button type="button" id="go-example">Показать пример сводки</button></div>
      <div class="state" id="go-shown" hidden></div>
    </li>
  </ol>
  <h2>Попробуйте сказать</h2>
  <p>«Джарвис, какие новости?», «Джарвис, курс доллара», «Джарвис, напомни через час позвонить маме», «Джарвис, открой Ютуб», «Джарвис, что ты умеешь?»</p>
  <p class="hint">Настройка всегда под рукой: скажите «настрой Джарвиса» или нажмите «Настроить» в настройках программы. Остальное слева, это не обязательно: свой ИИ, управление с телефона, горячие клавиши, календарь и умный дом.</p>
</section>

<section id="ai" hidden>
  <h1>Свой ИИ</h1>
  <p id="ai-lead">Qwen отвечает прямо на компьютере и бесплатно, но знает не всё. Подключите ИИ по своему ключу, и он поможет там, где Qwen не справится.</p>
  <div class="state" id="ai-state"></div>
  <form id="ai-form" autocomplete="off">
    <label>Сервис<select id="ai-provider"></select></label>
    <label id="ai-base-box" hidden>Адрес API<input id="ai-base" placeholder="https://api.example.com/v1" spellcheck="false"></label>
    <label>Ключ API<input id="ai-key" type="password" autocomplete="off" spellcheck="false"><small id="ai-key-note"></small></label>
    <div class="row"><button type="button" id="ai-models">Показать модели</button><span class="hint">Список придёт от самого сервиса</span></div>
    <label id="ai-model-box" hidden>Модель<select id="ai-model"></select></label>
    <fieldset><legend>Когда спрашивать</legend><div class="pick" id="ai-mode"></div></fieldset>
    <label>Запросов в сутки, не больше<input id="ai-limit" type="number" min="1" max="5000" value="100"><small>Защита от лишних трат. Запросы оплачиваете вы по тарифу сервиса.</small></label>
    <div class="row"><button class="main" id="ai-save">Подключить</button><button type="button" class="plain" id="ai-forget" hidden>Удалить ключ</button></div>
  </form>
  <h2>Что уходит в сервис</h2>
  <p id="ai-what">Ваша фраза и несколько последних реплик беседы. Если вы пользуетесь коннектором MCP, то и ответ его сервиса: свой ИИ его пересказывает. Снимки экрана и файлы остаются на компьютере. Управлять компьютером свой ИИ может только через тот же список действий, что и Qwen: удалять, покупать и отправлять сообщения он не умеет.</p>
</section>

<section id="web" hidden>
  <h1>Погода, курсы и факты</h1>
  <p>ИИ легко ошибается в датах и именах. Поэтому погоду, курсы и ответы на вопросы вроде «кто написал…» Jarvis берёт из открытых источников: Open-Meteo, Центробанка вашей страны, ExchangeRate-API, Coinbase и Википедии. Ключи и аккаунты не нужны.</p>
  <form id="web-form" autocomplete="off">
    <label class="check"><input type="checkbox" id="web-on">Искать точные ответы в интернете</label>
    <label>Ваш город<input id="web-city" maxlength="60" placeholder="Ташкент"><small>Для погоды без уточнений и курса к местной валюте. Сам Jarvis место не определяет.</small></label>
    <div class="row"><button class="main">Сохранить</button></div>
  </form>
  <h2>Что уходит</h2>
  <p>Только текст самого вопроса или название города. Каждый запрос виден в журнале. Если выключить, счёт, даты и единицы продолжат работать: их считает сам компьютер.</p>
</section>

<section id="bot" hidden>
  <h1>Личный Telegram-бот</h1>
  <p>Свой бот управляет только этим компьютером и слушает только вас. Проще всего подключить его в разделе «Начало».</p>
  <div class="state" id="bot-state"></div>
  <form id="bot-form" autocomplete="off">
    <p>Откройте <a href="https://t.me/BotFather" target="_blank" rel="noreferrer">@BotFather</a>, отправьте ему <b>/newbot</b>, придумайте имя и адрес. Его ответ с ключом вставьте сюда целиком. Для уже созданного бота ключ покажет команда <b>/token</b>.</p>
    <label>Сообщение от BotFather или ключ<input id="bot-token" type="password" autocomplete="off" spellcheck="false"></label>
    <div class="row"><button class="main">Подключить</button><button type="button" id="restart" hidden>Перезапустить Jarvis</button><button type="button" class="plain" id="bot-off">Отключить бота</button></div>
  </form>
  <h2>Если ключ увидел кто-то ещё</h2>
  <p>Отправьте BotFather команду <b>/revoke</b> и выберите бота. Старый ключ перестанет работать, новый вставьте сюда.</p>
</section>

<section id="tel" hidden>
  <h1>Управление с телефона</h1>
  <p>Компьютер должен быть включён, с интернетом и не спать. Выберите, что вам нужнее, можно и всё сразу.</p>
  <h2>Команды через Telegram</h2>
  <p id="tel-bot"></p>
  <ol class="do">
    <li>Откройте своего бота на телефоне и нажмите «Запустить».</li>
    <li>Пишите обычными словами или присылайте голосовые: «открой Ютуб», «сделай тише», «какие окна открыты».</li>
    <li>Кнопки управления открывает команда <code>/panel</code>, список возможностей — <code>/help</code></li>
  </ol>
  <div class="row"><button type="button" data-go="bot">Настроить бота</button></div>
  <h2>Весь экран на телефоне</h2>
  <p>Видно рабочий стол, можно нажимать и печатать. Это бесплатная программа Google, она работает отдельно от Jarvis.</p>
  <ol class="do">
    <li>На компьютере откройте страницу удалённого доступа и войдите в свой Google.<br><a class="btn" href="https://remotedesktop.google.com/access" target="_blank" rel="noreferrer">Открыть удалённый доступ</a></li>
    <li>В блоке «Настройка удалённого доступа» нажмите кнопку загрузки и установите программу Google.</li>
    <li>Назовите компьютер и придумайте PIN не короче шести цифр. Он нужен при каждом входе, никому его не говорите.</li>
    <li>На телефоне откройте <code>remotedesktop.google.com/access</code> в браузере и войдите в тот же аккаунт Google.</li>
    <li>Выберите компьютер и введите PIN.</li>
  </ol>
  <p class="hint">Отключить доступ можно на той же странице, на компьютере.</p>
  <div id="tel-app" hidden>
    <h2>Приложение «Джарвис» на Android</h2>
    <p id="tel-app-state"></p>
    <ol class="do">
      <li>Откройте приложение на телефоне. Для первого подключения телефон и компьютер должны быть в одной сети Wi-Fi.</li>
      <li>Получите код и введите его в приложении.<br><button type="button" id="tel-code">Показать код</button> <code id="tel-code-is" hidden></code></li>
      <li>Чтобы увидеть экран компьютера, нажмите значок экрана вверху приложения.</li>
    </ol>
    <p class="hint" id="tel-net"></p>
  </div>
  <h2>Если не подключается</h2>
  <p>Проверьте, что компьютер не уснул: в Windows это «Параметры», «Система», «Питание». Закрытая крышка ноутбука обычно тоже усыпляет его.</p>
</section>

<section id="keys" data-win hidden>
  <h1>Горячие клавиши</h1>
  <p>Работают в любой программе, пока запущен Jarvis.</p>
  <h2>Диктовка</h2>
  <p>Держите клавиши и говорите. Внизу экрана появится живая волна с вашим текстом. Отпустите, и текст вставится туда, где стоит курсор.</p>
  <div class="row"><label class="grow">Сочетание<input id="key-hold" class="combo" readonly></label><button type="button" class="plain" id="key-off">Выключить</button></div>
  <p class="hint">Нажмите на поле, потом нужные клавиши. Новое сочетание сохранится само.</p>
  <h2>Свои сочетания</h2>
  <ul class="list" id="key-list"></ul>
  <form id="key-form" autocomplete="off">
    <label>Клавиши<input id="key-new" class="combo" readonly placeholder="Нажмите сюда, потом клавиши"></label>
    <label>Что сделать<input id="key-do" maxlength="300" placeholder="сверни все окна"><small>Любая фраза, которую вы сказали бы вслух. Название вашего сценария тоже подойдёт.</small></label>
    <div class="row"><button class="main">Добавить</button></div>
  </form>
  <h2>Примеры</h2>
  <div class="row" id="key-examples"></div>
  <p class="hint">Jarvis узнаёт только об этих сочетаниях и не видит, что вы печатаете.</p>
</section>

<section id="sub" hidden>
  <h1>Подписки</h1>
  <p>Jarvis сам пришлёт новости, курс и погоду в ваш Telegram-бот, предупредит о пороге курса и заметит новое на сайте. Без бота он скажет это вслух. Компьютер в это время должен быть включён.</p>
  <ul class="list" id="sub-list"></ul>
  <h2>Добавить</h2>
  <form id="sub-form" autocomplete="off">
    <label>Напишите так, как сказали бы вслух<input id="sub-text" maxlength="400" placeholder="присылай новости каждый день в 9"></label>
    <div class="row"><button class="main">Добавить</button></div>
  </form>
  <h2>Примеры</h2>
  <p class="hint">Нажмите, и фраза появится в поле. Поменяйте в ней что нужно.</p>
  <div class="row" id="sub-examples"></div>
  <h2>Откуда новости</h2>
  <p>Газета.uz, Kun.uz и Spot для Узбекистана, для остальных стран и тем Google Новости. Страну Jarvis берёт из вашего города. Он пересылает заголовок и ссылку, а сам ничего не пересказывает.</p>
</section>

<section id="con" hidden>
  <h1>Коннекторы</h1>
  <p>Свяжите Jarvis с календарём, умным домом и другими сервисами. Ключи хранятся в защищённом хранилище системы.</p>
  <ul class="list" id="con-list"></ul>
  <h2>Добавить</h2>
  <form id="con-form" autocomplete="off">
    <fieldset><legend>Что подключаем</legend><div class="pick" id="con-kind"></div></fieldset>
    <p id="con-help"></p>
    <label>Название<input id="con-name" maxlength="40"></label>
    <label id="con-phrase-box">Фраза<input id="con-phrase" placeholder="запиши расход"><small>Всё, что скажете после неё, уйдёт в сервис.</small></label>
    <label><span id="con-url-name">Адрес</span><input id="con-url" spellcheck="false"></label>
    <label id="con-key-box"><span id="con-key-name">Ключ</span><input id="con-key" type="password" autocomplete="off" spellcheck="false"></label>
    <label class="check" id="con-remind-box"><input type="checkbox" id="con-remind" checked>Напоминать за десять минут до встречи</label>
    <div class="row"><button class="main">Подключить</button></div>
  </form>
</section>

<section id="sc" hidden>
  <h1>Сценарии</h1>
  <p>Одна ваша фраза запускает несколько действий. Можно и по расписанию. Сценарий записан обычными словами, поэтому его легко прочитать и переслать другу.</p>
  <ul class="list" id="sc-list"></ul>
  <h2 id="sc-title">Новый сценарий</h2>
  <form id="sc-form" autocomplete="off">
    <label>Фраза<input id="sc-name" maxlength="60" placeholder="начинаем работу"></label>
    <label>Действия, каждое с новой строки<textarea id="sc-steps" placeholder="открой хром&#10;сделай громкость 30&#10;включи видео музыка для работы&#10;скажи хорошего дня"></textarea><small>Подходят любые команды Jarvis. «Скажи …» произнесёт ваши слова, «подожди 5 секунд» сделает паузу.</small></label>
    <div class="two"><label>Время, если нужно само<input id="sc-at" type="time"></label></div>
    <fieldset id="sc-days-box" hidden><legend>По каким дням (не выбрано — каждый день)</legend><div class="pick" id="sc-days"></div></fieldset>
    <div class="row"><button class="main">Сохранить</button><button type="button" class="plain" id="sc-cancel" hidden>Отменить правку</button></div>
  </form>
  <h2>Вставить присланный</h2>
  <form id="sc-paste"><label>Сообщение со сценарием<textarea id="sc-text" placeholder="Сценарий Jarvis «Вечер»&#10;1. сделай экран темнее"></textarea><small>Сначала вы увидите все шаги. Сохранится он только после вашего нажатия.</small></label>
    <div class="row"><button>Прочитать</button></div></form>
</section>

<section id="log" hidden>
  <h1>Журнал: что ушло с компьютера</h1>
  <p>Здесь каждый запрос к справке, своему ИИ и коннекторам: куда и с какими словами. Журнал лежит только на этом компьютере. Сайты, которые вы открываете, и сообщения Telegram-бота в него не входят.</p>
  <ul class="list log" id="log-list"></ul>
  <div class="row"><button class="plain" id="log-clear" hidden>Очистить журнал</button></div>
</section>
</main>
</div>
<div id="toast" role="status" aria-live="polite" hidden></div>
<script nonce="NONCE">
const $=id=>document.getElementById(id), DAYS=['пн','вт','ср','чт','пт','сб','вс'];
let session=sessionStorage.getItem('jarvis')||'', data=null, old='', timer=0, botWait=0;
const HELP={
 calendar:['Скажите «что у меня сегодня» или «когда следующая встреча». Только чтение.\nGoogle: настройки календаря → «Закрытый адрес в формате iCal». Outlook: «Опубликовать календарь» → ссылка ICS. iCloud: «Общий календарь».','Закрытая ссылка iCal','https://calendar.google.com/calendar/ical/…/basic.ics','','Мой календарь'],
 home:['«Включи свет на кухне», «выключи вентилятор», «какая температура в спальне». Замки и сигнализация не управляются.\nТокен: Home Assistant → ваш профиль → «Безопасность» → «Долгосрочные токены».','Адрес Home Assistant','http://homeassistant.local:8123','Долгосрочный токен','Дом'],
 webhook:['Ваша фраза отправляет текст в n8n, Make, Zapier или свой сервер, а оттуда куда угодно: в таблицу, Notion, CRM. Если сервис вернёт JSON с полем reply, Jarvis его прочитает.','Адрес вебхука','https://hook.example.com/…','Ключ, если нужен','Расходы'],
 mcp:['MCP — общий стандарт коннекторов для ИИ. Скажите «через», название и просьбу. Перед действием, которое может что-то изменить, Jarvis спросит разрешения. Лучше работает со своим ИИ. Вход через браузер пока не поддерживается.','Адрес сервера MCP','https://example.com/mcp','Ключ доступа, если нужен','Справочник']};

function toast(text,bad){const t=$('toast');t.textContent=text;t.className=bad?'bad':'';t.hidden=false;clearTimeout(timer);timer=setTimeout(()=>t.hidden=true,bad?9000:5000)}
function el(tag,text,cls){const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e}
function act(name,fn,cls='plain'){const b=el('button',name,cls);b.type='button';b.onclick=()=>busy(b,fn);return b}
async function api(name,body={}){
  let r;try{r=await fetch('/api/'+name,{method:'POST',headers:{'Content-Type':'application/json','X-Jarvis':session},body:JSON.stringify(body)})}
  catch{throw Error('Jarvis не отвечает. Проверьте, что он запущен.')}
  const j=await r.json();
  if(r.status===403){closed(j.error);throw Error(j.error)}
  if(j.error)throw Error(j.error);
  return j}
async function busy(button,fn){
  if(button&&button.disabled)return;const name=button&&button.textContent;
  if(button){button.disabled=true;button.textContent='Подождите…'}
  try{const r=await fn();if(r&&r.text)toast(r.text)}catch(e){toast(e.message,true)}
  finally{if(button){button.disabled=false;button.textContent=name}}}
function closed(why){document.querySelectorAll('main section').forEach(s=>s.hidden=s.id!=='closed');$('closed-why').textContent=why;document.querySelector('nav').hidden=true}
function tab(id){document.querySelectorAll('main section').forEach(s=>s.hidden=s.id!==id);document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-current',b.dataset.tab===id));sessionStorage.setItem('tab',id);scrollTo(0,0)}
function radios(box,name,items,checked,type='radio'){box.replaceChildren(...items.map(([v,t])=>{const l=el('label'),i=el('input');i.type=type;i.name=name;i.value=v;i.checked=checked.includes(v);l.append(i,el('span',t));return l}))}
const chosen=name=>[...document.querySelectorAll(`input[name=${name}]:checked`)].map(i=>i.value);
function badge(id,text,on){$(id).textContent=text;$(id).className=on?'on':''}

const DAILY=[['brief','Утренняя сводка','Погода, курс, планы и главные новости','08:00'],['news','Новости','Свежие заголовки со ссылками','09:00'],['rates','Курс валют','Курс Центробанка и изменение за день','10:00'],['rain','Предупреждать о дожде','Только если дождь вероятен','08:00']],
 TOPICS=[['','главные'],['мир','мир'],['спорт','спорт'],['экономика','экономика'],['технологии','технологии'],['наука','наука'],['культура','культура'],['здоровье','здоровье']];
function start(){
  const city=data.facts.online&&data.facts.city,bot=/^@/.test(data.bot),any=Object.keys(data.daily).length||data.subs.some(s=>s.kind==='send'),done=[city,bot,any];
  done.forEach((d,i)=>$('go-'+(i+1)).classList.toggle('done',!!d));const n=done.filter(Boolean).length;
  badge('n-start',n===3?'готово':n+' из 3',n===3);
  $('go-lead').textContent=n===3?'Всё настроено. Здесь можно поменять город и рассылки.':'Три шага, около трёх минут. Любой можно пропустить и вернуться позже.';
  if(document.activeElement!==$('go-city'))$('go-city').value=data.facts.city;
  $('go-bot-new').hidden=bot||!!data.link;$('go-bot-wait').hidden=!data.link;$('go-bot-ok').hidden=!bot&&!data.fixed;$('go-bot-new').hidden=$('go-bot-new').hidden||!!data.fixed;
  if(data.link){$('go-link').href=data.link;$('go-code').textContent='Кнопка не открыла Telegram? Найдите в нём '+data.bot.split(' ')[1]+' и отправьте: /start '+data.link.split('start=')[1]+'. Код действует пять минут.'}
  if(bot)$('go-bot-name').textContent='Подключён '+data.bot.split(' ')[0]+'. Пишите ему обычными словами или голосом.';
  else if(data.fixed)$('go-bot-name').textContent=data.bot;
  $('go-where').textContent=bot?'Придёт в Telegram, если компьютер включён.':'Пока Telegram не подключён, Jarvis скажет это вслух.';
  if($('go-daily').contains(document.activeElement)&&document.activeElement.type==='time')return;
  $('go-daily').replaceChildren(...DAILY.map(([kind,name,about,at])=>{const now=data.daily[kind],row=el('div',null,'daily'),l=el('label',null,'check'),c=el('input'),t=el('span',name),side=el('div',null,'row'),time=el('input');
    c.type='checkbox';c.checked=!!now;t.append(el('small',about));l.append(c,t);time.type='time';time.value=now?now.at:at;time.setAttribute('aria-label',name+': время');
    let topic=null;if(kind==='news'){topic=el('select');topic.setAttribute('aria-label','Тема новостей');topic.append(...TOPICS.map(([v,n])=>new Option(n,v)));const own=now&&now.about;if(own&&!TOPICS.some(x=>x[0]===own))topic.append(new Option(own,own));topic.value=own||'';side.append(topic)}
    side.append(time);row.append(l,side);
    const save=()=>busy(null,async()=>{const r=await api('daily',{kind,on:c.checked,at:time.value,about:topic?topic.value:''});await refresh();return r});
    c.onchange=save;time.onchange=()=>{if(c.checked&&time.value)save()};time.onblur=()=>setTimeout(start,0);if(topic)topic.onchange=()=>{if(c.checked)save()};return row}))}
const CODES={Space:'space',Insert:'insert',Home:'home',End:'end',PageUp:'pageup',PageDown:'pagedown',Pause:'pause',ScrollLock:'scrolllock',ArrowLeft:'left',ArrowUp:'up',ArrowRight:'right',ArrowDown:'down',Backquote:'`',Minus:'-',Equal:'=',BracketLeft:'[',BracketRight:']',Backslash:'\\',Semicolon:';',Quote:"'",Comma:',',Period:'.',Slash:'/'};
const nice=c=>c.split('+').map(p=>({space:'Пробел',pageup:'Page Up',pagedown:'Page Down',scrolllock:'Scroll Lock',left:'←',up:'↑',right:'→',down:'↓'})[p]||(p.length>1&&!/^(f|num)\d/.test(p)?p[0].toUpperCase()+p.slice(1):p.toUpperCase())).join(' + ');
function combo(input,done){
  let was='';
  input.onfocus=()=>{was=input.value;input.value='Нажмите клавиши…'};
  input.onblur=()=>{if(/…$/.test(input.value))input.value=was};
  input.onkeydown=e=>{
    if(e.key==='Tab')return;e.preventDefault();if(e.key==='Escape'){input.blur();return}
    const mods=[e.ctrlKey&&'ctrl',e.altKey&&'alt',e.shiftKey&&'shift',e.metaKey&&'win'].filter(Boolean);
    const m=/^(?:Key([A-Z])|Digit(\d)|(F\d+)|Numpad(\d))$/.exec(e.code),key=m?(m[1]||m[2]||m[3]||'num'+m[4]).toLowerCase():CODES[e.code];
    if(!key){input.value=mods.length?nice(mods.join('+'))+' + …':'Нажмите клавиши…';return}
    const keys=[...mods,key].join('+');input.dataset.keys=keys;input.value=nice(keys);was=input.value;input.blur();if(done)done(keys)}}
function more(){
  const paired=/^@/.test(data.bot),k=data.keys;
  $('tel-bot').textContent=paired?'Подключён '+data.bot.split(' ')[0]+'.':'Сначала подключите своего бота, это пара минут.';badge('n-tel',paired?'готово':'',paired);
  $('restart').hidden=!data.restart;
  if(data.ai_note){$('ai-lead').textContent=data.ai_note;$('ai-what').textContent='Ваша фраза и несколько последних реплик беседы. Снимки экрана и файлы туда не уходят. Компьютером управляет основной ИИ, а этот только отвечает словами.'}
  if(data.help_mode)data.ai.modes.help=data.help_mode;
  if(data.phone){$('tel-app').hidden=false;$('tel-app-state').textContent=data.phone.name?'Подключён телефон: '+data.phone.name+'. Новый телефон заменит его.':'Телефон ещё не подключён.';
    $('tel-net').textContent=data.phone.remote?'Вне дома приложение находит компьютер через Tailscale, он уже работает. Адрес, если спросит: '+data.phone.remote:'Чтобы приложение работало и вне дома, установите Tailscale на компьютер и телефон и войдите в один аккаунт.'}
  if(!k.available)return;
  if(document.activeElement!==$('key-hold'))$('key-hold').value=k.dictation.label||'Выключено';$('key-off').hidden=!k.dictation.keys;
  badge('n-keys',(k.items.length+(k.dictation.keys?1:0))||'');
  $('key-list').replaceChildren(...k.items.map(i=>{const li=el('li'),top=el('div',null,'top mid'),t=el('div');t.append(el('b',i.label),el('p',i.do+(i.busy?' · занято другой программой, выберите другие клавиши':'')));
    top.append(t,act('Убрать',async()=>{const r=await api('key_remove',{id:i.id});await refresh();return r}));li.append(top);return li}));
  if(!k.items.length)$('key-list').append(el('li','Своих сочетаний пока нет.','empty'))}
async function refresh(){data=await api('state');draw()}
function draw(){
  start();lists();extra();more()}
function extra(){
  const a=data.ai,s=$('ai-state');
  s.className='state'+(a.ready&&!a.problem?' on':'');
  s.textContent=a.ready?`${a.providers[a.provider].name}, модель ${a.model}. Сегодня запросов: ${a.used} из ${a.limit}.`+(a.problem?`\nПоследний запрос не удался: ${a.problem}`:''):'Не подключён. Отвечает Qwen, а точные факты берутся из раздела «Справка».';
  $('ai-forget').hidden=!a.ready;badge('n-ai',a.ready?'подключён':'',a.ready);
  const paired=/^@/.test(data.bot);badge('n-bot',paired?'подключён':'',paired);
  $('bot-state').textContent=data.bot;$('bot-state').className='state'+(paired?' on':'');
  badge('n-web',data.facts.online?'включена':'выключена',data.facts.online);
  badge('n-con',data.connectors.length||'');badge('n-sc',data.scenes.length||'');
  $('con-list').replaceChildren(...data.connectors.map(c=>{const li=el('li'),top=el('div',null,'top'),t=el('div');
    t.append(el('b',c.name),el('p',`${c.kind_name} · ${c.host}`),el('p',c.info));
    top.append(t,act('Удалить',async()=>{if(!confirm(`Удалить коннектор «${c.name}»?`))return;const r=await api('connector_remove',{id:c.id});await refresh();return r}));li.append(top);return li}));
  if(!data.connectors.length)$('con-list').append(el('li','Пока ничего не подключено.','empty'));
  $('sc-list').replaceChildren(...data.scenes.map(scene));
  if(!data.scenes.length)$('sc-list').append(el('li','Сценариев пока нет. Создайте первый ниже или скажите «создай сценарий».','empty'));}
function lists(){
  badge('n-sub',data.subs.length||'');
  $('sub-list').replaceChildren(...data.subs.map(i=>{const li=el('li'),top=el('div',null,'top mid');top.append(el('b',i.text[0].toUpperCase()+i.text.slice(1)),act('Убрать',async()=>{const r=await api('sub_remove',{id:i.id});await refresh();return r}));li.append(top);return li}));
  if(!data.subs.length)$('sub-list').append(el('li','Подписок пока нет.','empty'));
  badge('n-log',data.journal.length||'');
  $('log-list').replaceChildren(...data.journal.map(j=>{const li=el('li'),top=el('div',null,'top'),t=el('div');
    t.append(el('b',j.to+(j.n>1?` · ${j.n} раз за день`:'')),el('p',`${j.kind}: ${j.text}`));const at=el('time',new Date(j.t*1000).toLocaleString('ru',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}));top.append(t,at);li.append(top);return li}));
  if(!data.journal.length)$('log-list').append(el('li','Пусто: с компьютера ничего не уходило.','empty'));
  $('log-clear').hidden=!data.journal.length}
function scene(s){const li=el('li'),top=el('div',null,'top'),t=el('div'),steps=el('ol',null,'steps'),row=el('div',null,'row');
  t.append(el('b','«'+s.name+'»'));if(s.at)t.append(el('p',`Сам в ${s.at}, `+(s.days.length?s.days.map(d=>DAYS[d]).join(', '):'каждый день')));
  top.append(t);steps.append(...s.steps.map(x=>el('li',x)));
  row.append(act('Запустить',()=>api('scene_run',{name:s.name}),''),act('Изменить',()=>edit(s,s.name)),
    act('Поделиться',async()=>{await navigator.clipboard.writeText(s.share);return{text:'Сценарий скопирован. Вставьте его в сообщение другу.'}}),
    act('Удалить',async()=>{if(!confirm(`Удалить сценарий «${s.name}»?`))return;const r=await api('scene_delete',{name:s.name});await refresh();return r}));
  li.append(top,steps,row);return li}
function edit(s,name){old=name||'';$('sc-title').textContent=old?'Изменить «'+old+'»':'Новый сценарий';$('sc-name').value=s.name||'';$('sc-steps').value=(s.steps||[]).join('\n');$('sc-at').value=s.at||'';
  radios($('sc-days'),'day',DAYS.map((d,i)=>[String(i),d]),(s.days||[]).map(String),'checkbox');$('sc-days-box').hidden=!s.at;$('sc-cancel').hidden=!old;
  if(s.name){$('sc-title').scrollIntoView({block:'start'});$('sc-name').focus({preventScroll:true})}}
function provider(){const p=$('ai-provider').value,i=data.ai.providers[p],same=data.ai.ready&&data.ai.provider===p,n=$('ai-key-note');
  $('ai-base-box').hidden=p!=='custom';$('ai-model-box').hidden=!same;$('ai-model').replaceChildren();if(same)$('ai-model').append(new Option(data.ai.model,data.ai.model));
  $('ai-key').placeholder=same?'Сохранён. Вставьте новый, чтобы заменить':'';n.replaceChildren();
  if(i.keys){const a=el('a','Получить ключ');a.href=i.keys;a.target='_blank';a.rel='noreferrer';n.append(a)}
  else n.textContent='Подходит и программа на этом компьютере, например LM Studio: http://127.0.0.1:1234/v1. Тогда ключ не нужен.'}
function kind(){const k=chosen('kind')[0],h=HELP[k];$('con-help').textContent=h[0];$('con-help').style.whiteSpace='pre-line';$('con-url-name').textContent=h[1];$('con-url').placeholder=h[2];$('con-key-box').hidden=!h[3];$('con-key-name').textContent=h[3];$('con-name').placeholder=h[4];$('con-phrase-box').hidden=k!=='webhook';$('con-remind-box').hidden=k!=='calendar'}
const aiBody=()=>({provider:$('ai-provider').value,key:$('ai-key').value,base:$('ai-base').value});
const submit=(id,fn)=>$(id).onsubmit=e=>{e.preventDefault();busy(e.submitter,fn)};

$('ai-provider').onchange=provider;
$('ai-models').onclick=e=>busy(e.target,async()=>{const r=await api('ai_models',aiBody()),was=$('ai-model').value;$('ai-model').replaceChildren(...r.models.map(m=>new Option(m,m)));if(r.models.includes(was))$('ai-model').value=was;$('ai-model-box').hidden=false;$('ai-model').focus();return{text:`Моделей: ${r.models.length}. Выберите одну и нажмите «Подключить»: ключ проверится настоящим запросом.`}});
submit('ai-form',async()=>{if(!$('ai-model').value)throw Error('Сначала нажмите «Показать модели» и выберите одну.');const r=await api('ai_connect',{...aiBody(),model:$('ai-model').value,mode:chosen('mode')[0],limit:Number($('ai-limit').value)});$('ai-key').value='';await refresh();provider();return r});
$('ai-forget').onclick=e=>busy(e.target,async()=>{if(!confirm('Удалить ключ своего ИИ?'))return;const r=await api('ai_forget');await refresh();provider();return r});
submit('web-form',async()=>{const r=await api('facts',{online:$('web-on').checked,city:$('web-city').value});await refresh();$('web-city').value=data.facts.city;return r});
async function bot(action){const r=await api('bot',{action,token:$('bot-token').value.trim()});$('bot-token').value='';await refresh();clearInterval(botWait);
  if(/\/start /.test(r.text))botWait=setInterval(()=>refresh().then(()=>{if(!/\/start /.test(data.bot))clearInterval(botWait)}).catch(()=>clearInterval(botWait)),3000);return r}
submit('bot-form',()=>bot('connect'));
submit('go-city-form',async()=>{const r=await api('facts',{online:true,city:$('go-city').value});await refresh();$('web-on').checked=true;$('web-city').value=data.facts.city;return r});
async function pair(){const v=$('go-token').value;if(!v.trim())return;$('go-token').value='';const r=await api('bot',{action:'connect',token:v.slice(0,3000)});await refresh();clearInterval(botWait);
  if(!data.link)return r;$('go-link').focus();
  botWait=setInterval(()=>refresh().then(()=>{if(!data.link){clearInterval(botWait);if(/^@/.test(data.bot))toast('Telegram подключён')}}).catch(()=>clearInterval(botWait)),3000)}
submit('go-bot-form',pair);$('go-token').oninput=()=>setTimeout(()=>{if(/\d{5,}:[\w-]{30,}/.test($('go-token').value))busy(null,pair)},0);
$('go-bot-back').onclick=e=>busy(e.target,()=>bot('disconnect').then(()=>null));
$('go-example').onclick=e=>busy(e.target,async()=>{const r=await api('example');$('go-shown').textContent=r.example;$('go-shown').hidden=false;return r});
async function copy(b,text){await navigator.clipboard.writeText(text);const was=b.textContent;b.textContent='Скопировано';setTimeout(()=>b.textContent=was,1500)}
document.querySelectorAll('[data-copy]').forEach(b=>b.onclick=()=>copy(b,b.dataset.copy).catch(()=>toast('Не получилось скопировать',true)));
$('go-name').textContent='jarvis_'+Array.from(crypto.getRandomValues(new Uint8Array(6)),x=>x%10).join('')+'_bot';
$('go-name-copy').onclick=e=>copy(e.target,$('go-name').textContent).catch(()=>toast('Не получилось скопировать',true));
$('bot-off').onclick=e=>busy(e.target,async()=>confirm('Отключить бота и удалить его токен?')?bot('disconnect'):null);
$('con-kind').onchange=()=>{['con-name','con-url','con-key','con-phrase'].forEach(i=>$(i).value='');kind()};
submit('con-form',async()=>{const k=chosen('kind')[0],r=await api('connector_add',{kind:k,name:$('con-name').value||HELP[k][4],url:$('con-url').value,key:$('con-key-box').hidden?'':$('con-key').value,phrase:$('con-phrase').value,remind:$('con-remind').checked});['con-name','con-url','con-key','con-phrase'].forEach(i=>$(i).value='');await refresh();return r});
document.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>{tab(b.dataset.go);scrollTo(0,0)});
$('restart').onclick=e=>busy(e.target,()=>api('restart'));
$('tel-code').onclick=e=>busy(e.target,async()=>{const r=await api('phone_code');$('tel-code-is').textContent=r.code;$('tel-code-is').hidden=false;return r});
const holdKeys=keys=>busy(null,async()=>{try{return await api('key_dictation',{keys})}finally{await refresh()}});
combo($('key-hold'),holdKeys);combo($('key-new'),()=>$('key-do').focus());$('key-off').onclick=()=>holdKeys('');
submit('key-form',async()=>{const r=await api('key_add',{keys:$('key-new').dataset.keys||'',do:$('key-do').value});$('key-new').value=$('key-do').value=$('key-new').dataset.keys='';await refresh();return r});
$('key-examples').append(...['сверни все окна','какие новости','курс доллара','планы на сегодня','пауза','выключи микрофон'].map(t=>act(t,()=>{$('key-do').value=t},'')));
submit('sub-form',async()=>{const r=await api('sub_add',{text:$('sub-text').value});if(r.added)$('sub-text').value='';await refresh();return r});
$('sub-examples').append(...['присылай новости спорта каждый день в 9','присылай сводку каждое утро в 8','присылай курс валют по будням в 10','сообщи, когда доллар станет ниже 12000','следи за https://www.youtube.com/@канал','предупреждай о дожде','напоминай каждые 2 часа размяться','запомни день рождения мамы 5 мая'].map(t=>{const b=el('button',t,'plain');b.type='button';b.onclick=()=>{$('sub-text').value=t;$('sub-text').focus()};return b}));
$('sc-at').oninput=()=>$('sc-days-box').hidden=!$('sc-at').value;
$('sc-cancel').onclick=()=>edit({});
submit('sc-form',async()=>{const r=await api('scene_save',{name:$('sc-name').value,steps:$('sc-steps').value,at:$('sc-at').value,days:chosen('day').map(Number),old});edit({});await refresh();return r});
submit('sc-paste',async()=>{const r=await api('scene_read',{text:$('sc-text').value});$('sc-text').value='';edit(r.scene,'');return{text:'Проверьте шаги и нажмите «Сохранить».'}});
$('log-clear').onclick=e=>busy(e.target,async()=>{const r=await api('journal_clear');await refresh();return r});
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{tab(b.dataset.tab);if(session)refresh().catch(()=>{})});

(async()=>{
  const [code,want]=location.hash.slice(1).split('.');if(want)sessionStorage.setItem('tab',want);
  if(code){history.replaceState(null,'','/');
    try{session=(await api('login',{code})).session;sessionStorage.setItem('jarvis',session)}catch{return}}
  if(!session)return closed('Откройте её из Jarvis: «Настройки», кнопка «Настроить». Или скажите «настрой Джарвиса».');
  try{await refresh()}catch(e){return closed(e.message)}
  if(!data.keys.available)document.querySelectorAll('[data-win]').forEach(e=>e.remove());
  $('ai-provider').append(...Object.entries(data.ai.providers).map(([k,v])=>new Option(v.name,k)));
  if(data.ai.provider)$('ai-provider').value=data.ai.provider;$('ai-base').value=data.ai.base;$('ai-limit').value=data.ai.limit;
  $('web-on').checked=data.facts.online;$('web-city').value=data.facts.city;
  radios($('ai-mode'),'mode',Object.entries(data.ai.modes),[data.ai.mode]);provider();
  radios($('con-kind'),'kind',Object.entries({calendar:'Календарь',home:'Умный дом',webhook:'Вебхук',mcp:'MCP'}),['calendar']);kind();edit({});
  const last=sessionStorage.getItem('tab')||'start';tab(document.querySelector(`nav [data-tab="${last}"]`)?last:'start')})();
</script>
</html>
"""
