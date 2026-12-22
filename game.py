import json
import random
import sqlite3

# Название, закупка, продажа
GOODS = [('Хлеб', 25, 50), ('Молоко', 45, 80), ('Яблоки', 35, 65),
         ('Сыр', 80, 140), ('Сок', 40, 75), ('Кофе', 90, 160)]
START = 3000
COST = [800, 2500]
TRAFFIC = [12, 26, 40]


def shop():
    return dict(cash=START, stock=[5]*6, weights=[1]*6, auto=False, low=2, batch=8)


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.create_function('lower_ru', 1, str.lower)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS game(id INTEGER PRIMARY KEY, data TEXT);
    CREATE TABLE IF NOT EXISTS undo(
      id INTEGER PRIMARY KEY, data TEXT, last_id INTEGER, label TEXT, store INTEGER);
    CREATE TABLE IF NOT EXISTS log(
      id INTEGER PRIMARY KEY, day INTEGER, store INTEGER, kind TEXT,
      item TEXT, qty INTEGER, delta INTEGER, balance INTEGER, stock INTEGER);
    CREATE INDEX IF NOT EXISTS by_shop ON log(store, day);
    """)
    state = dict(day=1, level=0, stores=[shop()], wallet=0)
    db.execute('INSERT OR IGNORE INTO game VALUES(1,?)', (json.dumps(state),))
    db.commit()
    return db


def number(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'Нужно целое число от {low} до {high}')
    return value


def play(db, p):
    with db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT data FROM game').fetchone()[0]
        g = json.loads(previous)
        revision = g.get('revision', 0)
        if 'revision' in p and (type(p['revision']) is not int or p['revision'] < 0):
            raise ValueError('revision должна быть целым неотрицательным числом')
        if p.get('revision', revision) != revision:
            raise ValueError('Игра изменилась в другой вкладке. Обновите страницу.')
        if p['action'] == 'undo':
            saved = db.execute('SELECT * FROM undo').fetchone()
            if not saved:
                raise ValueError('Нет действия для отмены')
            restored = json.loads(saved['data'])
            restored['revision'] = revision + 1
            db.execute('DELETE FROM log WHERE id > ?', (saved['last_id'],))
            db.execute('UPDATE game SET data=?', (json.dumps(restored),))
            db.execute('DELETE FROM undo')
            return {'message': 'Отменено · ' + saved['label'], 'store': saved['store']}

        last_id = db.execute('SELECT coalesce(max(id),0) FROM log').fetchone()[0]
        g['revision'] = revision + 1
        idx = number(p.get('store', 0), 0, len(g['stores'])-1)
        s = g['stores'][idx]
        action = p['action']
        original_store = idx
        label = {'rule': 'Настройка автозаказа', 'reset': 'Сброс спроса',
                 'expand': 'Расширение'}.get(action)
        level = g['level']
        sold = missed = orders = failed = 0

        def record(kind, amount, i=None, qty=0):
            s['cash'] += amount
            item, stock = '', None
            if i is not None:
                s['stock'][i] += qty
                item, stock = GOODS[i][0], s['stock'][i]
            db.execute('INSERT INTO log VALUES(NULL,?,?,?,?,?,?,?,?)',
                       (g['day'], idx, kind, item, qty, amount, s['cash'], stock))

        def buy(i, n, auto=False):
            nonlocal orders, failed
            cost = GOODS[i][1]*n
            if cost > s['cash']:
                if not auto:
                    raise ValueError(f'Нужно {cost} ₽. Партия отменена целиком.')
                failed += 1
                record('Нет средств', 0, i)
                return
            record('Автозаказ' if auto else 'Поставка', -cost, i, n)
            orders += 1

        def sale(i):
            nonlocal sold, missed
            if not s['stock'][i]:
                missed += 1
                record('Нет товара', 0, i)
                return
            record('Продажа', GOODS[i][2], i, -1)
            sold += 1
            s['weights'][i] = min(20, s['weights'][i]+1)
            if s['auto'] and s['stock'][i] <= s['low']:
                buy(i, s['batch'], True)

        msg = 'Сохранено'
        if action in ('buy', 'sell'):
            i = number(p['item'], 0, 5)
            if action == 'buy':
                buy(i, number(p['qty'], 1, 999))
                msg = f"{GOODS[i][0]} · принято {p['qty']} шт."
            elif not s['stock'][i]:
                raise ValueError('Товар закончился. Закажите партию.')
            else:
                sale(i)
                msg = f'{GOODS[i][0]} · продано за {GOODS[i][2]} ₽'
            label = f"{'Закупка' if action == 'buy' else 'Продажа'} · {GOODS[i][0]}"
        elif action == 'days':
            label = f"Торговля за {number(p['days'], 1, 30)} дн. · все точки"
            for _ in range(p['days']):
                for idx, s in enumerate(g['stores']):
                    # Старые сигналы постепенно теряют влияние.
                    s['weights'] = [max(1, w-1) for w in s['weights']]
                    for i in range(6):
                        if s['auto'] and s['stock'][i] <= s['low']:
                            buy(i, s['batch'], True)
                    for _ in range(TRAFFIC[level]):
                        sale(random.choices(range(6), weights=s['weights'])[0])
                g['day'] += 1
            msg = f'Все точки · продаж {sold} · ушли без покупки {missed}'
        elif action == 'rule':
            if type(p['auto']) is not bool:
                raise ValueError('auto должно быть true или false')
            s.update(auto=p['auto'], low=number(p['low'], 0, 99),
                     batch=number(p['batch'], 1, 999))
            msg = 'Правило сохранено'
        elif action == 'reset':
            s['weights'] = [1]*6
            msg = 'Спрос снова равномерный'
        elif action in ('withdraw', 'deposit'):
            deposit = action == 'deposit'
            available = g['wallet'] if deposit else s['cash']
            if not available:
                raise ValueError('Кошелёк пуст' if deposit else 'Касса пуста')
            amount = number(p['qty'], 1, available)
            kind = 'Пополнение' if deposit else 'Вывод'
            delta = amount if deposit else -amount
            record(kind, delta)
            g['wallet'] -= delta
            label = f'{kind} · {amount} ₽'
            msg = f"{label} · в кассе {s['cash']} ₽"
        elif action == 'expand':
            if level == 2 or idx or s['cash'] < COST[level] + 1500*level:
                raise ValueError('Для расширения нужна достаточная сумма в первой кассе')
            record('Развитие', -COST[level])
            g['level'] += 1
            if level == 1:
                branch = shop()
                branch['cash'], branch['stock'] = 0, [0]*6
                g['stores'].append(branch)
                transfer = s["cash"] // 3
                record("Перевод", -transfer)
                idx, s = 1, branch
                record('Перевод', transfer)
            msg = 'Магазин открыт!' if not level else 'Вторая точка открыта. Заполните её склад.'
        else:
            raise ValueError('Неизвестное действие')
        if action != 'days':
            label += f' · точка {original_store+1}'
        db.execute('INSERT OR REPLACE INTO undo VALUES(1,?,?,?,?)',
                   (previous, last_id, label, original_store))
        db.execute('UPDATE game SET data=?', (json.dumps(g),))
        if action in ('sell', 'days') and (orders or failed):
            msg += f' · автозаказов {orders} · без средств {failed}'
        return {'message': msg}


def report(db, p):
    # Reuse a caller-owned transaction without committing its changes.
    if db.in_transaction:
        return _report(db, p)
    with db:
        db.execute('BEGIN')
        return _report(db, p)


class UnknownStore(ValueError):
    pass


def _report(db, p):
    g = json.loads(db.execute('SELECT data FROM game').fetchone()[0])
    idx = int(p.get('store', 0))
    start, end = int(p.get('start') or 1), int(p.get('end') or g['day'])
    page = int(p.get('page', 0))
    if not 0 <= idx < len(g['stores']):
        raise UnknownStore('Точка не существует')
    if start < 1 or end < start or page < 0:
        raise ValueError('Некорректный диапазон, точка или страница')
    args = [idx, start, end, p.get('q', '').strip().lower(), p.get('kind', '')]
    where = """ FROM log WHERE store=?1 AND day BETWEEN ?2 AND ?3
                AND instr(lower_ru(item || ' ' || kind), ?4) > 0 AND (?5='' OR kind=?5)"""
    totals = db.execute("""SELECT count(*) n, coalesce(sum(delta),0) net,
        coalesce(sum(CASE WHEN kind='Продажа' THEN delta ELSE 0 END),0) revenue,
        coalesce(sum(CASE WHEN kind IN ('Поставка','Автозаказ','Развитие')
                     THEN -delta ELSE 0 END),0) costs,
        coalesce(sum(CASE WHEN kind='Вывод' THEN -delta ELSE 0 END),0) taken,
        coalesce(sum(CASE WHEN kind='Пополнение' THEN delta ELSE 0 END),0) deposited,
        coalesce(sum(CASE WHEN kind='Перевод' THEN delta ELSE 0 END),0) transfers""" + where, args)
    rows = db.execute('SELECT *'+where+' ORDER BY id DESC LIMIT 25 OFFSET ?6', args+[25*page])
    saved = db.execute('SELECT label FROM undo').fetchone()
    g.setdefault('revision', 0)
    return dict(**g, undo=saved[0] if saved else None, goods=GOODS, traffic=TRAFFIC, cost=COST,
                totals=dict(totals.fetchone()), rows=list(map(dict, rows)))
