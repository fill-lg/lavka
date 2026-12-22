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
    if(data.code==='unknown_store' && params.get('store')!=='0'){
      $('store').value='0'
      clearFilters()
      return load()
    }
    if(data.error)return notify(data.error)
    game=data
    if(!data.stores[+params.get('store')]){
      $('store').value='0'
      return load()
    }
    shop=data.stores[+params.get('store')]
    render()
  }catch(e){console.error(e);notify('Не удалось загрузить данные. Проверьте сервер.')}
}
function approve(action, {qty,days,item}){
  const cash=shop.cash
  const point=$('store').selectedOptions[0].text
  if(action==='undo')
    return confirm('Отменить последнее действие?\n'+game.undo+'\nИгра вернётся к предыдущему состоянию. Повторить отмену нельзя.')
  if(action==='reset')return confirm(point+' · Сбросить веса всех товаров до 1?')
  if(action==='days' && days>1)
    return confirm('Провести '+days+' дней сразу? За это время во всех точках ожидается '+days*game.traffic[game.level]*game.stores.length+' покупателей. Автозаказы будут оплачены из касс.')
  if(action==='expand'){
    const left=cash-game.cost[game.level]
    const transfer=Math.floor(left/3)
    return confirm(game.level===0 ? 'Открыть магазин за 800 ₽? В кассе останется '+money(left)
      : 'Открыть сеть за 2 500 ₽? В Центре останется '+money(left-transfer)+', в Парк перейдёт '+money(transfer)+'.')
  }
  if(action==='buy'){
    const cost=qty*game.goods[item][1]
    if(cost>=cash/3 && cost<=cash)
      return confirm(point+' · Заказать '+game.goods[item][0]+' × '+qty+' за '+money(cost)+'? Останется '+money(cash-cost)+'.')
  }
  if(action==='withdraw' || action==='deposit'){
    const deposit=action==='deposit'
    const limit=deposit?game.wallet:cash
    if(!Number.isInteger(qty)||qty<1||qty>limit){
      notify(limit?'Укажите целую сумму от 1 до '+money(limit):'Нет доступных средств')
      return false
    }
    const change=deposit?qty:-qty
    return confirm(point+' · '+(deposit?'Внести в кассу ':'Забрать в кошелёк ')+money(qty)+'?\nПосле перевода в кассе '+money(cash+change)+', в кошельке '+money(game.wallet-change)+'.')
  }
  return true
}
async function act(action, extra={}){
  if(busy || !approve(action,extra))return
  busy=true
  try{
    const response=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action,revision:game.revision,store:+$('store').value,...extra})})
    const data=await response.json()
    notify(data.error||data.message)
    if(response.ok){
      if(action==='undo'){
        clearFilters()
        $('store').value=String(data.store)
      }
      await load()
    }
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
  $('undo').hidden=!game.undo
  $('undo').title=game.undo||''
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
  html('summary',`По выборке · ${a.n} записей　 Результат <b>${money(a.revenue-a.costs)}</b>　 Вывод ${money(a.taken)}　 Пополнение ${money(a.deposited)}　 Переводы ${money(a.transfers)}　 Изменение кассы <b>${money(a.net)}</b><br>
    <small>Результат = продажи − поставки − развитие. Изменение кассы = результат − вывод + пополнение + переводы.</small>`)
  html('rows',game.rows.map(r=>`<tr><td>${r.id}<td>${r.day}<td class="${r.kind==='Автозаказ'?'good':''}">${r.kind}<td>${r.item||'—'}<td>${r.qty>0?'+':''}${r.qty}<td>${r.stock??'—'}<td class="${r.delta<0?'bad':'good'}">${money(r.delta)}<td>${money(r.balance)}</tr>`).join('')||'<tr><td colspan="8">Нет операций</td></tr>')
  html('pages',`<button ${page?'':'disabled'} onclick="page--;load()">← Назад</button> ${page+1} / ${Math.max(1,Math.ceil(a.n/25))}<button ${(page+1)*25>=a.n?'disabled':''} onclick="page++;load()">Далее →</button>`)
  html('rules',`<div class="bar"><h2>Автозаказ</h2><label><input id="auto" type="checkbox" ${shop.auto?'checked':''}> Включить</label></div>
    <p>В начале дня и после продажи заказываем партию, если остаток не выше порога. Если денег мало, пропускаем заказ и пишем об этом в журнал.</p>
    <div class="filters"><label>Порог <input id="low" type="number" value="${shop.low}"></label>
    <label>Партия <input id="batch" type="number" value="${shop.batch}"></label>
    <button class="green" onclick="act('rule',{auto:$('auto').checked,low:+$('low').value,batch:+$('batch').value})">Сохранить</button></div>`)
  html('wallet',`<h2>Личный кошелёк</h2><p>Доступно <b>${money(game.wallet)}</b>. Деньги можно внести в любую выбранную точку.</p>
    <label>Сумма, ₽ <input id="sum" type="number" min="1" value="${Math.min(100,game.wallet||shop.cash)}"></label>
    <div class="filters"><button ${shop.cash?'':'disabled'} onclick="act('withdraw',{qty:+$('sum').value})">В кошелёк</button>
    <button class="green" ${game.wallet?'':'disabled'} onclick="act('deposit',{qty:+$('sum').value})">В кассу</button></div>`)
  const total=shop.weights.reduce((x,y)=>x+y)
  html('weights',`<div class="bar"><h2>Спрос покупателей</h2><button onclick="act('reset')">Сбросить спрос</button></div>
    <p>Каждая продажа добавляет 1 к весу товара до 20. В начале дня вес снижается на 1 до минимума 1. Шанс следующей покупки равен доле веса в общей сумме.</p><div class="grid">`+
    shop.weights.map((w,i)=>`<div><b>${icon[i]} ${game.goods[i][0]}</b> · вес ${w} · ${(100*w/total).toFixed(1)}%<div class="track"><i style="width:${100*w/total}%"></i></div></div>`).join('')+'</div>')
}
tab(0)
load()
