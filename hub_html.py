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
.check{display:flex;align-items:center;gap:10px;min-height:44px;font-size:15px;cursor:pointer}
.check input{width:20px;min-height:20px;height:20px;accent-color:var(--blue)}
.list{list-style:none;margin:0;padding:0}
.list>li{padding:16px 0;border-top:1px solid var(--line)}
.list>li:last-child{border-bottom:1px solid var(--line)}
.top{display:flex;justify-content:space-between;gap:16px;align-items:flex-start}
.top b{font-weight:600;overflow-wrap:anywhere}
.top p{margin:2px 0 0;font-size:14px;color:var(--muted);overflow-wrap:anywhere}
.steps{margin:8px 0 6px;padding-left:22px;color:var(--soft);font-size:15px}
.empty{color:var(--muted);padding:18px 0;border-top:1px solid var(--line)}
.log time{color:var(--muted);font-size:13px;white-space:nowrap;font-variant-numeric:tabular-nums}
#toast{position:fixed;left:50%;bottom:26px;translate:-50% 0;max-width:min(560px,calc(100vw - 32px));padding:13px 18px;border-radius:10px;background:var(--ink);color:#0A0C0F;font-size:15px;box-shadow:0 8px 30px #000a;overflow-wrap:anywhere}
#toast.bad{background:#4a1f1c;color:#ffd9d5}
@media(max-width:820px){.app{grid-template-columns:minmax(0,1fr);gap:24px;padding:22px 18px 80px}aside{position:static}.brand{margin:0 0 14px}nav{display:flex;overflow-x:auto;margin:0 -18px;padding:3px 18px}nav button{width:auto;white-space:nowrap}nav small{display:none}.two{grid-template-columns:1fr}h1{font-size:25px}}
</style>
<div class="app">
<aside>
  <div class="brand"><svg viewBox="0 0 24 24" stroke="currentColor" stroke-width="3.400" stroke-linecap="round" aria-hidden="true"><path d="M3 10.500v4M9 5.500v14M15 2.800v13.500M21 7.500v4"/></svg>Jarvis Core</div>
  <nav aria-label="Разделы">
    <button data-tab="ai">Свой ИИ<small id="n-ai"></small></button>
    <button data-tab="web">Справка<small id="n-web"></small></button>
    <button data-tab="bot">Telegram-бот<small id="n-bot"></small></button>
    <button data-tab="con">Коннекторы<small id="n-con"></small></button>
    <button data-tab="sc">Сценарии<small id="n-sc"></small></button>
    <button data-tab="log">Журнал<small id="n-log"></small></button>
  </nav>
</aside>
<main>
<section id="closed" hidden><h1>Страница закрыта</h1><p id="closed-why"></p></section>

<section id="ai" hidden>
  <h1>Свой ИИ</h1>
  <p>Qwen отвечает прямо на компьютере и бесплатно, но знает не всё. Подключите ИИ по своему ключу, и он поможет там, где Qwen не справится.</p>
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
  <p>Ваша фраза и несколько последних реплик беседы. Если вы пользуетесь коннектором MCP, то и ответ его сервиса: свой ИИ его пересказывает. Снимки экрана и файлы остаются на компьютере. Управлять компьютером свой ИИ может только через тот же список действий, что и Qwen: удалять, покупать и отправлять сообщения он не умеет.</p>
</section>

<section id="web" hidden>
  <h1>Погода, курсы и факты</h1>
  <p>Маленькая Qwen легко ошибается в датах и именах. Поэтому погоду, курсы и ответы на вопросы вроде «кто написал…» Jarvis берёт из открытых источников: Open-Meteo, ExchangeRate-API, Coinbase и Википедии. Ключи и аккаунты не нужны.</p>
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
  <p>Свой бот управляет только этим компьютером и слушает только вас.</p>
  <div class="state" id="bot-state"></div>
  <form id="bot-form" autocomplete="off">
    <p>Откройте <a href="https://t.me/BotFather" target="_blank" rel="noreferrer">@BotFather</a>, отправьте ему <b>/newbot</b> и вставьте сюда токен, который он пришлёт.</p>
    <label>Токен бота<input id="bot-token" type="password" autocomplete="off" spellcheck="false"></label>
    <div class="row"><button class="main">Подключить</button><button type="button" class="plain" id="bot-off">Отключить бота</button></div>
  </form>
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

async function refresh(){data=await api('state');draw()}
function draw(){
  const a=data.ai,s=$('ai-state');
  s.className='state'+(a.ready&&!a.problem?' on':'');
  s.textContent=a.ready?`${a.providers[a.provider].name}, модель ${a.model}. Сегодня запросов: ${a.used} из ${a.limit}.`+(a.problem?`\nПоследний запрос не удался: ${a.problem}`:''):'Не подключён. Отвечает Qwen, а точные факты берутся из раздела «Справка».';
  $('ai-forget').hidden=!a.ready;badge('n-ai',a.ready?'подключён':'',a.ready);
  const paired=/^@/.test(data.bot);badge('n-bot',paired?'подключён':'',paired);
  $('bot-state').textContent=data.bot;$('bot-state').className='state'+(paired?' on':'');
  badge('n-web',data.facts.online?'включена':'выключена',data.facts.online);
  badge('n-con',data.connectors.length||'');badge('n-sc',data.scenes.length||'');badge('n-log',data.journal.length||'');
  $('con-list').replaceChildren(...data.connectors.map(c=>{const li=el('li'),top=el('div',null,'top'),t=el('div');
    t.append(el('b',c.name),el('p',`${c.kind_name} · ${c.host}`),el('p',c.info));
    top.append(t,act('Удалить',async()=>{if(!confirm(`Удалить коннектор «${c.name}»?`))return;const r=await api('connector_remove',{id:c.id});await refresh();return r}));li.append(top);return li}));
  if(!data.connectors.length)$('con-list').append(el('li','Пока ничего не подключено.','empty'));
  $('sc-list').replaceChildren(...data.scenes.map(scene));
  if(!data.scenes.length)$('sc-list').append(el('li','Сценариев пока нет. Создайте первый ниже или скажите «создай сценарий».','empty'));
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
$('bot-off').onclick=e=>busy(e.target,async()=>confirm('Отключить бота и удалить его токен?')?bot('disconnect'):null);
$('con-kind').onchange=()=>{['con-name','con-url','con-key','con-phrase'].forEach(i=>$(i).value='');kind()};
submit('con-form',async()=>{const k=chosen('kind')[0],r=await api('connector_add',{kind:k,name:$('con-name').value||HELP[k][4],url:$('con-url').value,key:$('con-key-box').hidden?'':$('con-key').value,phrase:$('con-phrase').value,remind:$('con-remind').checked});['con-name','con-url','con-key','con-phrase'].forEach(i=>$(i).value='');await refresh();return r});
$('sc-at').oninput=()=>$('sc-days-box').hidden=!$('sc-at').value;
$('sc-cancel').onclick=()=>edit({});
submit('sc-form',async()=>{const r=await api('scene_save',{name:$('sc-name').value,steps:$('sc-steps').value,at:$('sc-at').value,days:chosen('day').map(Number),old});edit({});await refresh();return r});
submit('sc-paste',async()=>{const r=await api('scene_read',{text:$('sc-text').value});$('sc-text').value='';edit(r.scene,'');return{text:'Проверьте шаги и нажмите «Сохранить».'}});
$('log-clear').onclick=e=>busy(e.target,async()=>{const r=await api('journal_clear');await refresh();return r});
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{tab(b.dataset.tab);if(session)refresh().catch(()=>{})});

(async()=>{
  const code=location.hash.slice(1);
  if(code){history.replaceState(null,'','/');
    try{session=(await api('login',{code})).session;sessionStorage.setItem('jarvis',session)}catch{return}}
  if(!session)return closed('Откройте её из Jarvis: «Настройки → Подключения» или скажите «открой подключения».');
  try{await refresh()}catch(e){return closed(e.message)}
  $('ai-provider').append(...Object.entries(data.ai.providers).map(([k,v])=>new Option(v.name,k)));
  if(data.ai.provider)$('ai-provider').value=data.ai.provider;$('ai-base').value=data.ai.base;$('ai-limit').value=data.ai.limit;
  $('web-on').checked=data.facts.online;$('web-city').value=data.facts.city;
  radios($('ai-mode'),'mode',Object.entries(data.ai.modes),[data.ai.mode]);provider();
  radios($('con-kind'),'kind',Object.entries({calendar:'Календарь',home:'Умный дом',webhook:'Вебхук',mcp:'MCP'}),['calendar']);kind();edit({});
  tab(sessionStorage.getItem('tab')||'ai')})();
</script>
</html>
"""
