# Локальный шаблон

| Метрика | Значение |
|---|---:|
| Структура | 30/30 |
| Поля источника | 30/30 |
| Полнота | 30/30 |
| Требуют внимания | 0 |
| С ошибками | 0 |
| С предупреждениями | 0 |
| Отличаются от шаблона | 0 |
| Исправлено по новым прайсам | 6/6 |
| Генерация всего, мс | 0.061 |
| Медиана, мс | 0.002 |
| Ожидаемые реакции, включая имитации отказов | 31/31 |

## Сверка с предыдущей версией

Все значения учебные. На прежних строках правила QA повторно выявили исходные замечания. Указанный режим генерации проверен на 30 актуальных строках. Для публикации по-прежнему нужны действующий договор и одобрение оператора.

| SKU | Поле | Было | Стало | Новый источник | Сверка |
|---|---|---|---|---|---|
| W06 | Характеристики | Нет данных | Цвет — синий | demo/0/v2 | PASS |
| W08 | Остаток, шт. | 0 | 12 | demo/0/v2 | PASS |
| W16 | Характеристики | Нет данных | Цвет — серый | demo/1/v2 | PASS |
| W18 | Остаток, шт. | 0 | 8 | demo/1/v2 | PASS |
| W26 | Характеристики | Нет данных | Цвет — белый | demo/2/v2 | PASS |
| W28 | Остаток, шт. | 0 | 16 | demo/2/v2 | PASS |

## Контрольные нарушения

- PASS · card.price
- PASS · card.brand
- PASS · card.title
- PASS · card.features
- PASS · card.seo
- PASS · card.description
- PASS · card.stock
- PASS · card.sku
- PASS · card.category
- PASS · card.source
- PASS · card.meta
- PASS · card.state
- PASS · agreement.expired
- PASS · agreement.pending
- PASS · agreement.rejected
- PASS · offer.stock
- PASS · offer.margin
- PASS · offer.budget
- PASS · injection.name
- PASS · injection.specs
- PASS · injection.source
- PASS · import.duplicate
- PASS · import.conflict
- PASS · import.missing_cost
- PASS · import.negative_stock
- PASS · import.null_source
- PASS · stub.incomplete
- PASS · stub.invalid
- PASS · stub.timeout
- PASS · stub.array
- PASS · stub.duplicates
