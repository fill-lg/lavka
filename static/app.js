const $ = id => document.getElementById(id)
const html = (id, value) => $(id).innerHTML = value
const money = n => n.toLocaleString('ru-RU')+' ₽'
const icon = ['🍞','🥛','🍎','🧀','🧃','☕']
const filters = ['q','kind','start','end']
let game, shop, page=0, timer, version=0, busy=false
function notify(text){
  const box=document.querySelector('aside')
  box.textContent=text
  box.hidden=false
  clearTimeout(timer)
  timer=setTimeout(()=>box.hidden=true,4200)
}
function tab(i){
  document.querySelectorAll('section').forEach((el,j)=>el.hidden=i!==j)
  document.querySelectorAll('nav button').forEach((el,j)=>el.classList.toggle('active',i===j))
  if(i!==1 && filters.some(k=>$(k).value)){clearFilters();load()}
}
function clearFilters(){
  page=0
  filters.forEach(k=>$(k).value='')
}
function searchLog(){page=0;load()}
async function load(){
  const request=++version
  const params=new URLSearchParams({page,store:$('store').value||0})
  filters.forEach(k=>params.set(k,k==='q'?$(k).value.trim().toLowerCase():$(k).value))
  try{
    const data=await (await fetch('/api?'+params)).json()
    if(request!==version)return
    if(data.error)return notify(data.error)
    game=data
    shop=data.stores[+params.get('store')]
    render()
  }catch(e){console.error(e);notify('Не удалось загрузить данные. Проверьте сервер.')}
}
async function act(action, extra={}){
  if(busy)return
  busy=true
  try{
    const response=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action,store:+$('store').value,...extra})})
    const data=await response.json()
    notify(data.error||data.message)
    if(response.ok)await load()
  }catch(e){notify('Проверьте соединение и обновите страницу')}
  finally{busy=false}
}
function products(){
  const f=$('filter').selectedIndex
  html('goods',game.goods.map(([name,buy,sell],i)=>{
    const stock=shop.stock[i]
    if(!name.toLowerCase().includes($('find').value.trim().toLowerCase()) ||
      (f===1 && stock>shop.low) || (f===2 && stock))return ''
    return `<tr><td><em>${icon[i]}</em><b>${name}</b><td>${money(buy)}<td>${money(sell)}
      <td class="${stock<=shop.low?'bad':'good'}"><b>${stock} шт.</b>
      <td><input aria-label="Партия — ${name}" type="number" min="1" max="999" value="5" id="n${i}">
      <td><button onclick="act('buy',{item:${i},qty:+$('n${i}').value})">Заказать</button>
      <button class="green" ${stock?'':'disabled'} onclick="act('sell',{item:${i}})">Продать 1</button></tr>`
  }).join('')||'<tr><td colspan="6">Товаров по запросу нет</td></tr>')
}
function render(){
  const {level:l,traffic:t,cost,totals:a}=game
  const idx=+$('store').value
  html('store',game.stores.map((_,i)=>`<option value="${i}" ${i===idx?'selected':''}>${i?'Точка 2 · Парк':'Точка 1 · Центр'}</option>`).join(''))
  $('store').hidden=l<2
  html('title',['Мой ларёк','Мой магазин','Моя сеть'][l])
  html('day','☀　День '+game.day)
  const filtered=filters.some(k=>$(k).value)
  html('stats',[['В кассе',shop.cash],['Выручка',a.revenue],['Расходы',a.costs],['Личный кошелёк',game.wallet]]
    .map(([k,v],i)=>`<div class="stat"><small>${k}${filtered&&(i===1||i===2)?' · фильтр':''}</small><b>${money(v)}</b></div>`).join(''))
  html('traffic',`☀　${t[l]} покупателей в день · ${shop.auto?'автозаказ вкл.':'ручной заказ'}`)
  const target=cost[l]+1500*l
  html('growth',`<div class="bar"><h2>Развитие</h2><small>Этап ${l+1} из 3</small></div>
    ${l===2?'<p>Две точки работают одновременно. У каждой свой склад, касса и правила заказа.</p>':
    `<p>${l?'Сеть · 2 точки по 40 покупателей. Нужно 4 000 ₽ с учётом резерва.':'Магазин · поток вырастет с 12 до 26 покупателей в день.'}</p>
    <div class="track"><i style="display:block;width:${Math.min(100,100*shop.cash/target)}%"></i></div>
    <button class="wide green" ${shop.cash<target?'disabled':''} onclick="act('expand')">Открыть ${l?'сеть':'магазин'} · ${money(cost[l])}</button>`}
    <hr><b>Провести торговлю${l===2?' во всей сети':''}</b>
    <div class="filters"><button class="sun" onclick="act('days',{days:1})">Завершить день</button>
    <button onclick="act('days',{days:7})">+7</button><button onclick="act('days',{days:30})">+30</button></div>`)
  products()
  html('summary',`По выборке · ${a.n} записей　 Результат <b>${money(a.revenue-a.costs)}</b>　 Вывод ${money(a.taken)}　 Переводы ${money(a.transfers)}　 Изменение кассы <b>${money(a.net)}</b><br>
    <small>Результат = продажи − поставки − развитие. Изменение кассы = результат − вывод + переводы.</small>`)
  html('rows',game.rows.map(r=>`<tr><td>${r.id}<td>${r.day}<td class="${r.kind==='Автозаказ'?'good':''}">${r.kind}<td>${r.item||'—'}<td>${r.qty>0?'+':''}${r.qty}<td>${r.stock??'—'}<td class="${r.delta<0?'bad':'good'}">${money(r.delta)}<td>${money(r.balance)}</tr>`).join('')||'<tr><td colspan="8">Нет операций</td></tr>')
  html('pages',`<button ${page?'':'disabled'} onclick="page--;load()">← Назад</button> ${page+1} / ${Math.max(1,Math.ceil(a.n/25))}<button ${(page+1)*25>=a.n?'disabled':''} onclick="page++;load()">Далее →</button>`)
  html('rules',`<div class="bar"><h2>Автозаказ</h2><label><input id="auto" type="checkbox" ${shop.auto?'checked':''}> Включить</label></div>
    <p>В начале дня и после продажи заказываем партию, если остаток не выше порога. Если денег мало, пропускаем заказ и пишем об этом в журнал.</p>
    <div class="filters"><label>Порог <input id="low" type="number" value="${shop.low}"></label>
    <label>Партия <input id="batch" type="number" value="${shop.batch}"></label>
    <button class="green" onclick="act('rule',{auto:$('auto').checked,low:+$('low').value,batch:+$('batch').value})">Сохранить</button></div>`)
  html('wallet',`<h2>Личный кошелёк</h2><p>Заберите деньги из кассы этой точки. Вернуть их в бизнес нельзя.</p>
    <div class="filters"><input aria-label="Сумма" id="sum" type="number" value="100"><button class="sun" onclick="act('withdraw',{qty:+$('sum').value})">Забрать ₽</button></div>`)
  const total=shop.weights.reduce((x,y)=>x+y)
  html('weights',`<div class="bar"><h2>Спрос покупателей</h2><button onclick="act('reset')">Сбросить спрос</button></div>
    <p>Каждая продажа добавляет 1 к весу товара до 20. В начале дня вес снижается на 1 до минимума 1. Шанс следующей покупки равен доле веса в общей сумме.</p><div class="grid">`+
    shop.weights.map((w,i)=>`<div><b>${icon[i]} ${game.goods[i][0]}</b> · вес ${w} · ${(100*w/total).toFixed(1)}%<div class="track"><i style="width:${100*w/total}%"></i></div></div>`).join('')+'</div>')
}
tab(0)
load()
