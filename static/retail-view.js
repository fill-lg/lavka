// Only our template literals are markup. Every interpolated value is escaped.
class Fragment {
  constructor(value) {
    this.value = value;
  }
}
function escaped(v) {
  if (v instanceof Fragment) return v.value;
  if (Array.isArray(v)) return v.map(escaped).join("");
  return String(
    typeof v === "object" && v !== null ? JSON.stringify(v) : (v ?? ""),
  )
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}
function html(parts, ...values) {
  return new Fragment(
    parts.reduce(
      (s, part, i) => s + (i ? escaped(values[i - 1]) : "") + part,
      "",
    ),
  );
}
const $ = (id) => document.getElementById(id);
function put(id, content) {
  $(id).innerHTML = escaped(content);
}
const titles = {
  overview: "Обзор",
  suppliers: "Поставщики",
  imports: "Импорт",
  items: "Ассортимент",
  cards: "Карточки",
  store: "Витрина",
  events: "Журнал",
};
const labels = {
  new: "Новый",
  draft: "Черновик",
  pending: "На согласовании",
  expired: "Истёк",
  review: "На ревью",
  approved: "Одобрено",
  rejected: "Отклонено",
  published: "Опубликовано",
  error: "Ошибка",
  info: "Успешно",
  warning: "Внимание",
};
const actions = {
  generate: "Генерация",
  check: "Проверка QA",
  llm: "Запрос LLM",
  agreement: "Соглашение",
  demo: "Демо",
  refresh_demo: "Обновление демопрайсов",
  reset: "Сброс",
  read: "Чтение",
  edit: "Правка",
  approve: "Одобрение",
  reject: "Отклонение",
  publish: "Публикация",
  import: "Импорт",
  http: "Запрос API",
  session: "Доступ",
};
const filterLabels = {
  prospects: "Ждут только соглашения",
  blocked: "Заблокировано",
  ready: "Допущено",
  issues: "Есть ошибки",
  ...actions,
  ...labels,
};
const filters = {
  suppliers: ["new", "pending", "draft", "approved", "rejected", "expired"],
  imports: ["issues"],
  items: [
    "ready",
    "blocked",
    "pending",
    "prospects",
    "new",
    "draft",
    "review",
    "approved",
    "published",
  ],
  cards: [
    "draft",
    "review",
    "approved",
    "rejected",
    "published",
    "blocked",
    "error",
  ],
  events: [
    "error",
    "warning",
    "info",
    "llm",
    "agreement",
    "import",
    "refresh_demo",
    "check",
    "publish",
  ],
};
const fields = {
  title: "Название",
  price: "Цена",
  brand: "Бренд",
  sku: "SKU",
  features: "Характеристики",
  source: "Источник",
  category: "Категория",
  stock: "Остаток",
  short: "Короткое описание",
  description: "Подробное описание",
  seo: "SEO title",
  meta: "Meta description",
  supplier: "Поставщик",
  specs: "Характеристики",
  season: "Сезон",
  provider: "Генерация",
  schema: "Схема",
  name: "Название",
};
const money = (n) => Number(n).toLocaleString("ru-RU") + " ₽";
const dateText = (s) => (s ? s.split("-").reverse().join(".") : "—");
const timeText = (s) =>
  s
    ? new Date(s.replace(" ", "T") + "Z").toLocaleString("ru-RU")
    : "Из старой базы";
const options = (variants, current) =>
  variants.map(
    ([value, name]) =>
      html`<option value="${value}" ${value === current ? "selected" : ""}>
        ${name}
      </option>`,
  );
const badge = (state, label) =>
  html`<span class="badge ${state}">${label || labels[state] || state}</span>`;
const icon = (name) =>
  html`<svg class="icon" aria-hidden="true" viewBox="0 0 100 100">
    <use href="/retail-icons.svg#${name}"></use>
  </svg>`;
const productTones = new Map([
  ["Цвет — синий", "blue"],
  ["Цвет — белый", "white"],
  ["Цвет — серый", "gray"],
]);
const productSymbols = new Map([
  ["Шапка", "hat"],
  ["Варежки", "mitten"],
  ["Термос", "flask"],
  ["Грелка", "warmer"],
  ["Зонт", "umbrella"],
]);
const productIcon = (s, specs) => {
  const tone = productTones.get(specs) || "default";
  const symbol = productSymbols.get(s.split(" ", 1)[0]) || "bag";
  return html`<span class="swatch ${tone}">${icon(symbol)}</span>`;
};

function nav(view, label, filter = "") {
  return html`<button data-view="${view}" data-filter="${filter}">
    ${label}
  </button>`;
}

function dashboard(c, updates = []) {
  const stats = [
    ["Импортировано", c.imported, "items"],
    ["На ревью", c.review, "cards", "review"],
    ["Одобрено", c.approved, "cards", "approved"],
    ["На витрине", c.published, "store"],
    ["Заблокировано", c.blocked, "items", "blocked"],
  ];
  const next = c.approved
    ? ["cards", "К публикации →", "approved"]
    : c.review
      ? ["cards", "К проверке →", "review"]
      : c.published
        ? ["store", "Открыть витрину →"]
        : c.imported === c.blocked
          ? ["suppliers", "К поставщикам →"]
          : ["items", "Выбрать товары →", "ready"];
  return html`<section class="hero">
      <div>
        <small>НОЯБРЬ · ДЕМО НА СИНТЕТИЧЕСКИХ ДАННЫХ</small>
        <h1>Зимняя полка</h1>
        <p>
          ${c.imported
            ? "Проверяйте условия поставки, выбирайте товары и публикуйте одобренные карточки."
            : "В магазинах мало зимних товаров. Сравните три прайса и подготовьте первую карточку для витрины."}
        </p>
        <div class="row">
          ${c.imported
            ? nav(...next)
            : html`<button data-do="demo">Запустить демо →</button>`}${nav(
            "imports",
            "Загрузить прайс",
          )}
        </div>
      </div>
      <div class="illustration" aria-hidden="true">
        ${icon("mitten")}${icon("hat")}${icon("flask")}
      </div>
    </section>
    ${updates.length
      ? html`<section class="panel bar revision-banner">
          <div>
            <h2>В демопрайсах есть изменения</h2>
            <p>
              Позиций для сверки — ${updates.length}. Проверьте новые данные
              перед обновлением.
            </p>
          </div>
          <button class="primary" data-do="review-updates">
            Сверить изменения
          </button>
        </section>`
      : ""}
    <div class="stats">
      ${stats.map(
        ([label, value, view, filter]) =>
          html`<button data-view="${view}" data-filter="${filter || ""}">
            ${label}<strong>${value}</strong>
          </button>`,
      )}
    </div>
    <section class="panel">
      <div class="bar">
        <h2>Путь товара</h2>
        ${c.imported && !updates.length
          ? html`<button class="link" data-do="demo">
              Загрузить демо-прайсы
            </button>`
          : c.imported
            ? ""
            : html`<small>3 поставщика · 30 товаров</small>`}
      </div>
      <div class="steps">
        ${[
          [
            "suppliers",
            "Соглашение",
            "Одобрите размещение для «Снежной линии».",
          ],
          ["items", "Ассортимент", "Сверьте маржу и выберите зимний товар."],
          ["cards", "Проверка", "Проверьте карточку и одобрите её вручную."],
          ["store", "Витрина", "Опубликуйте товар и проверьте результат."],
        ].map(
          ([view, label, text], i) =>
            html`<button data-view="${view}">
              <b>0${i + 1} · ${label}</b><span>${text}</span>
            </button>`,
        )}
      </div>
      ${c.pending
        ? html`<button class="link" data-view="items" data-filter="prospects">
            Ждут только соглашения · ${c.pending} →
          </button>`
        : ""}
    </section>`;
}
function toolbar(query) {
  const view = query.view;
  const kinds = (filters[view] || []).map((k) => [
    k,
    k === "pending" && view === "items" ? "Без соглашения" : filterLabels[k],
  ]);
  return html`<form id="search" class="row">
    <input
      type="search"
      placeholder="Поиск"
      aria-label="Поиск"
      name="q"
      maxlength="160"
      value="${query.q || ""}"
    />
    ${kinds.length
      ? html`<select name="filter" aria-label="Фильтр">
          ${options([["", "Все"], ...kinds], query.filter)}
        </select>`
      : ""}
    ${view === "items"
      ? html`<input
          name="budget"
          type="number"
          min="0"
          max="99999999"
          placeholder="Бюджет на 1 шт., ₽"
          aria-label="Бюджет на 1 шт."
          value="${query.budget ?? ""}"
        />`
      : ""}
    <select name="size" class="right" aria-label="На странице">
      ${options(
        [3, 6, 12, 24, 50].map((n) => [n, "По " + n]),
        query.page_size,
      )}
    </select>
    <button type="button" class="link" data-do="clear">Сбросить фильтры</button>
  </form>`;
}

function paging(p) {
  return html`<div class="bar pager">
    <small
      >${p.total
        ? (p.page - 1) * p.page_size +
          1 +
          "–" +
          Math.min(p.page * p.page_size, p.total) +
          " из " +
          p.total
        : "Нет совпадений"}</small
    >
    ${p.pages > 1 || p.page > 1
      ? html`<div class="row">
          <button data-do="prev" ${p.has_previous ? "" : "disabled"}>
            ← Назад
          </button>
          <span>${p.page} / ${Math.max(p.pages, 1)}</span>
          <button data-do="next" ${p.has_next ? "" : "disabled"}>
            Далее →
          </button>
        </div>`
      : ""}
  </div>`;
}
function supplier(s, i) {
  const until = s.until_date || new Date().getFullYear() + 1 + "-12-31";
  const choices = ["pending", "approved", "draft", "rejected", "expired"].map(
    (k) => [k, labels[k]],
  );
  return html`<article class="panel supplier" data-index="${i}">
    <div class="bar">
      <h2>${s.name}</h2>
      ${badge(s.effective)}
    </div>
    <form data-deal="${i}">
      <div class="row">
        <label
          >Условия<select name="terms">
            ${options(
              ["Все SKU поставщика", "Выбранные SKU"].map((v) => [v, v]),
              s.terms,
            )}
          </select></label
        >
        <label
          >Основание<input
            required
            maxlength="300"
            name="proof"
            value="${s.proof || "Демо-протокол №" + s.seq}"
        /></label>
        <label
          >До включительно<input
            type="date"
            required
            name="until"
            value="${until}"
        /></label>
        <label
          >Решение<select name="state">
            ${options(choices, s.state)}
          </select></label
        >
        <button class="primary">Записать решение</button>
      </div>
      <label class="scope" ${s.terms === "Выбранные SKU" ? "" : "hidden"}
        >Разрешённые SKU · по одному в строке, до 100
        <textarea
          name="codes"
          rows="3"
          ${s.terms === "Выбранные SKU" ? "required" : "disabled"}
        >
${s.skus.join("\n")}</textarea
        >
      </label>
    </form>
    <div class="row">
      <button class="link" data-do="draft">Черновик запроса</button>
      <button class="link" data-do="history">История решений</button>
      ${s.effective === "approved"
        ? html`<button class="right" data-view="items" data-filter="ready">
            Выбрать товары →
          </button>`
        : ""}
    </div>
  </article>`;
}
function importRow(r, i) {
  return html`<article class="panel bar">
    <div>
      <h3>Прайс №${r.id} · ${timeText(r.created)}</h3>
      <p>${importSummary(r)}</p>
    </div>
    <button data-do="report" data-index="${i}">Посмотреть отчёт</button>
  </article>`;
}
function eventRow(e, i) {
  let result = e.result;
  if (e.action === "agreement" && e.code === "ok") {
    const record = JSON.parse(e.result);
    result = [
      labels[record.state],
      record.terms,
      record.skus?.join(", "),
      record.proof,
      dateText(record.until),
    ]
      .filter(Boolean)
      .join(" · ");
  }
  return html`<article class="panel event ${e.level}" data-index="${i}">
    <div>
      <small>№${e.id} · ${timeText(e.created)}</small>
      <h3>
        ${actions[e.action] || e.action} ${e.target ? "· " + e.target : ""}
      </h3>
    </div>
    <div>
      <p>${result}</p>
      <small>HTTP ${e.status} · ${e.code} · Ревизия ${e.revision}</small>
    </div>
    <div>
      ${badge(e.level, e.code === "started" ? "Запрос" : null)}
      ${["import", "refresh_demo"].includes(e.action) &&
      e.status === 200 &&
      /^[1-9][0-9]*$/.test(e.target)
        ? html`<button class="link" data-do="audit-report">
            Открыть прайс
          </button>`
        : ""}
      ${e.level === "error" &&
      e.target &&
      ["generate", "llm", "edit", "approve", "check", "publish"].includes(
        e.action,
      )
        ? html`<button class="link" data-do="inspect">К товару →</button>`
        : ""}
    </div>
  </article>`;
}
function generation(provider, hasCard = false) {
  return html`<button data-do="generate" class="${hasCard ? "" : "primary"}">
      ${hasCard ? "Создать заново" : "Создать карточку"}
    </button>
    ${provider.mode !== "off"
      ? html`<button data-do="llm" ${provider.remaining ? "" : "disabled"}>
          С LLM · ${provider.remaining}
        </button>`
      : ""}`;
}
function itemRow(x, i, provider) {
  const o = x.offer;
  return html`<article class="panel product" data-index="${i}">
    <div class="bar">
      <div class="row">
        <div class="tile">${productIcon(o.name, o.specs)}</div>
        <div>
          <small>${o.supplier} · ${o.sku} · ${o.season}</small>
          <h2>${o.name}</h2>
        </div>
      </div>
      <div class="row">
        ${x.blocked
          ? badge("warning", "Есть ограничения")
          : badge("approved", "Допущено")}<strong class="score"
          >${x.score} <small>/ 100</small></strong
        >
      </div>
    </div>
    <div class="facts">
      ${[
        ["Закупка", money(o.cost)],
        ["Розница", money(o.price)],
        ["Маржа", x.margin + "%"],
        ["Остаток", o.stock + " шт."],
        ["Доставка", o.days + " дн."],
      ].map(([k, v]) => html`<div><small>${k}</small><b>${v}</b></div>`)}
    </div>
    <div class="bar">
      <details>
        <summary>Расчёт рейтинга и источник</summary>
        <p>
          ${Object.entries(x.weights)
            .map(([k, v]) => k + " +" + v)
            .join(" · ")}
        </p>
        <p>Маржа = (розница − закупка) / розница × 100%</p>
        <pre>${JSON.stringify(o, null, 2)}</pre>
      </details>
      <div class="row">
        ${x.state === "new"
          ? generation(provider)
          : html`<button class="primary" data-do="open-card">
              К карточке →
            </button>`}
      </div>
    </div>
    ${issues(x)}
  </article>`;
}
function issues(x) {
  return x.issues.map(
    (issue) =>
      html`<div class="issue ${issue.level}">
        <b>${labels[issue.level]} · ${fields[issue.field] || issue.field}</b> —
        ${issue.message}
        ${["supplier", "scope"].includes(issue.field)
          ? html`<button class="link" data-do="contract">
              К соглашению →
            </button>`
          : ""}
        ${issue.field === "provider"
          ? nav("events", "Журнал ошибок", "error")
          : ""}
      </div>`,
  );
}
function cardRow(x, i, provider) {
  const c = x.card,
    o = x.offer;
  return html`<article class="panel product" data-index="${i}">
    <div class="bar">
      <div>
        <small>${o.supplier} · ${o.sku} · ${o.category}</small>
        <h2>${c?.title || o.name}</h2>
      </div>
      ${badge(x.state)}
    </div>
    ${c
      ? html`<div class="preview">
            <div class="tile">${productIcon(o.name, o.specs)}</div>
            <div>
              <h3>${c.short}</h3>
              <p>${c.description}</p>
              <small
                >${Array.isArray(c.features) &&
                c.features.every((v) => typeof v === "string")
                  ? c.features.join(" · ")
                  : "Нет характеристик"}</small
              >
            </div>
            <div>
              <strong
                >${Number.isSafeInteger(c.price) ? money(c.price) : "—"}</strong
              ><small>${c.stock} шт.</small>
            </div>
          </div>
          <details>
            <summary>SEO и сверка с прайсом</summary>
            <p><b>SEO title</b> · ${c.seo}</p>
            <p><b>Meta description</b> · ${c.meta}</p>
            <div class="compare">
              <div>
                <h3>Прайс</h3>
                <pre>${JSON.stringify(o, null, 2)}</pre>
              </div>
              <div>
                <h3>Карточка</h3>
                <pre>${JSON.stringify(c, null, 2)}</pre>
              </div>
            </div>
          </details>`
      : ""}
    ${issues(x)}
    <div class="row controls">
      ${x.state === "review"
        ? html`<button
              class="primary"
              data-do="approve"
              ${x.blocked ? "disabled" : ""}
            >
              Одобрить</button
            ><button data-do="reject">Отклонить</button>`
        : ""}
      ${x.state === "approved"
        ? html`<button
            class="primary"
            data-do="publish"
            ${x.blocked ? "disabled" : ""}
          >
            Опубликовать
          </button>`
        : ""}
      ${c && ["draft", "rejected"].includes(x.state)
        ? html`<button class="primary" data-do="check">Проверить QA</button>`
        : ""}
      ${c && x.state !== "published"
        ? html`<button data-do="edit">Редактировать</button>`
        : ""}
      ${x.state === "published"
        ? x.blocked
          ? "Карточка скрыта с витрины"
          : nav("store", "На витрину →")
        : generation(provider, !!c)}
    </div>
  </article>`;
}
function shelf({ card: c }) {
  return html`<article class="panel store-item">
    <div class="tile">${productIcon(c.title, c.features[0])}</div>
    <small>${c.brand} · ${c.category} · ${c.sku}</small>
    <h2>${c.title}</h2>
    <p>${c.description}</p>
    <p>${c.features.join(" · ")}</p>
    <div class="bar">
      <strong>${money(c.price)}</strong>${badge(
        "approved",
        "В наличии · " + c.stock + " шт.",
      )}
    </div>
  </article>`;
}
const pages = {
  suppliers: ["suppliers", supplier, "Поставщиков пока нет. Загрузите прайс."],
  imports: [
    "imports",
    importRow,
    "Загрузите прайс или запустите демо на экране обзора.",
  ],
  cards: ["items", cardRow, "Создайте первую карточку в ассортименте."],
  items: [
    "items",
    itemRow,
    "Загрузите прайсы или запустите демо на экране обзора.",
  ],
  store: [
    "items",
    shelf,
    "Здесь появятся опубликованные карточки с действующим соглашением.",
  ],
  events: ["events", eventRow, "Журнал пока пуст."],
  history: ["events", eventRow, "Решения пока не записаны."],
};
function render({ query, data, provider }, keepTools) {
  const view = query.view;
  $("logout").hidden = !data.protected;
  document.querySelector("footer").hidden = false;
  $("mode").textContent =
    provider.mode === "off"
      ? "Локальный шаблон · Без ключа"
      : (provider.mode === "local" ? "Локальная LLM" : "Внешняя LLM") +
        " · Осталось запросов " +
        provider.remaining;
  put(
    "nav",
    Object.entries(titles).map(
      ([v, name]) =>
        html`<button
          data-view="${v}"
          class="${(view === "history" ? "suppliers" : view) === v ? "on" : ""}"
        >
          ${name}
        </button>`,
    ),
  );
  if (view === "overview") {
    put("intro", "");
    put("tools", "");
    put("results", dashboard(data.counts, data.demo_updates));
    return;
  }
  const [key, renderer, empty] = pages[view];
  if (!keepTools) {
    put(
      "intro",
      html`<div class="bar heading">
        <h1>
          ${view === "history" ? "Решения · " + query.supplier : titles[view]}
        </h1>
        ${view === "history" ? nav("suppliers", "← К поставщикам") : ""}
        ${view === "suppliers" ? nav("items", "Открыть ассортимент →") : ""}
        ${view === "imports"
          ? html`<label class="upload"
              >CSV или JSON · UTF-8 · до 256 КБ<input
                id="file"
                type="file"
                accept=".csv,.json"
            /></label>`
          : ""}
        ${view === "cards" ? nav("items", "К ассортименту →") : ""}
        ${view === "items" ? nav("items", "Без соглашения", "pending") : ""}
        ${view === "store"
          ? html`<small>Только одобренные товары · Иллюстрации условные</small>`
          : ""}
      </div>`,
    );
    put("tools", toolbar(query));
  }
  const results = data[key];
  const hasFilter = query.q || query.filter || query.budget != null;
  put(
    "results",
    html`${paging(data.pagination)}
    ${results.length
      ? html`<div class="${view === "store" ? "shelf" : "stack"}">
          ${results.map((r, i) => renderer(r, i, provider))}
        </div>`
      : html`<article class="panel empty">
          ${hasFilter ? "Измените запрос или сбросьте фильтры." : empty}
        </article>`}
    ${data.pagination.pages > 1 && results.length > 2
      ? paging(data.pagination)
      : ""}`,
  );
}
function modal(title, body) {
  put(
    "modal",
    html`<div class="bar">
        <h2 id="modal-title">${title}</h2>
        <button data-do="close" aria-label="Закрыть">×</button>
      </div>
      <div class="danger" id="modal-msg" role="alert"></div>
      ${body}`,
  );
  if (!$("modal").open) $("modal").showModal();
  $("modal").scrollTop = 0;
}
function editor(item, i, defaults = false) {
  const card = defaults ? item.template : item.card;
  modal(
    "Карточка · " + item.offer.sku,
    html`<form id="edit" data-index="${i}">
      <p>
        Поля сверяются с прайсом. После сохранения нужно снова пройти QA и
        одобрение.
      </p>
      <label>Название<input name="title" value="${card.title}" /></label>
      ${Object.entries(item.options).map(
        ([field, variants]) =>
          html`<label
            >${fields[field]}
            <select name="${field}">
              ${options(
                (variants.includes(card[field])
                  ? variants
                  : [card[field] || "", ...variants]
                ).map((v) => [v, v]),
                card[field],
              )}
            </select></label
          >`,
      )}
      <details id="raw">
        <summary>Все поля в JSON</summary>
        <p>В этом режиме сохраняется текст из поля ниже.</p>
        <textarea name="json" rows="12" aria-label="JSON карточки">
${JSON.stringify(card, null, 2)}</textarea
        >
      </details>
      <div class="row controls">
        <button class="primary">Сохранить черновик</button
        ><button type="button" data-do="restore">Восстановить по прайсу</button>
      </div>
    </form>`,
  );
}
function reviewUpdates(updates) {
  const published = updates
    .filter((row) => row.state === "published")
    .map((row) => row.sku);
  const cards = updates.filter(
    (row) => !["new", "error"].includes(row.state),
  ).length;
  modal(
    "Сверка демопрайсов",
    html`<p>
        Учебные данные · версия 2. Обновятся только перечисленные позиции.
      </p>
      <ul class="revisions">
        ${updates.map(
          (r) =>
            html`<li>
              <div>
                <b>${r.sku} · ${r.name}</b>
                <small>${r.supplier} · ${r.source}</small>
              </div>
              <div>
                <small>${fields[r.field]}</small>
                ${r.field === "stock"
                  ? html`${r.previous} → <b>${r.current} шт.</b>`
                  : html`Нет данных → <b>${r.current}</b>`}
              </div>
            </li>`,
        )}
      </ul>
      ${cards
        ? html`<p>
            Вернём в черновики для повторной проверки и одобрения
            ${cards === 1 ? "одну карточку" : "карточки (" + cards + ")"}.
            Предыдущие версии сохранятся в отчёте импорта.
          </p>`
        : ""}
      ${published.length
        ? html`<p class="danger">
            До повторной публикации на витрине не будет
            ${published.length === 1 ? "карточки" : "карточек"}
            ${published.join(", ")}.
          </p>`
        : ""}
      <div class="row controls">
        <button class="primary" data-do="apply-updates">
          Обновить демопрайсы
        </button>
        <button data-do="close">Отмена</button>
      </div>`,
  );
}
function importSummary(r) {
  return r.updated
    ? html`Обновлено позиций — ${r.updated} · Демо`
    : html`Добавлено ${r.added} · Повторы ${r.repeats} · Конфликты
      ${r.conflicts} · Ошибки ${r.failed}`;
}
function report(r) {
  modal(
    "Прайс №" + r.id,
    html`<p>${importSummary(r)}</p>
      <details>
        <summary>
          ${r.updated ? "Обновлённые строки" : "Исходный прайс"}
        </summary>
        <pre>${r.raw}</pre>
      </details>
      ${r.history
        ? html`<details>
            <summary>Предыдущие версии</summary>
            ${r.history.map(
              (row) =>
                html`<details>
                  <summary>
                    ${row.sku} ·
                    ${row.previous_state === "new"
                      ? "Без карточки"
                      : labels[row.previous_state]}
                  </summary>
                  <pre>
${JSON.stringify(
                      {
                        Прайс: JSON.parse(row.previous_offer),
                        Карточка: JSON.parse(row.previous_card || "null"),
                        Замечания: JSON.parse(row.previous_issues || "[]"),
                      },
                      null,
                      2,
                    )}</pre
                  >
                </details>`,
            )}
          </details>`
        : ""}
      <table>
        <thead>
          <tr>
            <th>Строка</th>
            <th>Результат</th>
            <th>SKU или причина</th>
          </tr>
        </thead>
        <tbody>
          ${JSON.parse(r.report).map(
            ([idx, status, detail]) =>
              html`<tr>
                <td>${idx}</td>
                <td>${status}</td>
                <td>${detail}</td>
              </tr>`,
          )}
        </tbody>
      </table>`,
  );
}

export {
  $,
  html,
  put,
  labels,
  dateText,
  render,
  modal,
  editor,
  report,
  reviewUpdates,
};
