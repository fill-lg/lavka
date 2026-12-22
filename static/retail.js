"use strict";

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
const productIcon = (s) =>
  icon(
    s.startsWith("Шапка")
      ? "hat"
      : s.startsWith("Варежки")
        ? "mitten"
        : s.startsWith("Термос")
          ? "flask"
          : "bag",
  );
let token = "",
  query = { view: "overview" },
  data = null,
  provider = { mode: "off" },
  busy = false,
  active = 0,
  timer;
function target(view, extra = {}) {
  return { view, page: 1, page_size: 6, ...extra };
}
function nav(view, label, filter = "") {
  return html`<button data-view="${view}" data-filter="${filter}">
    ${label}
  </button>`;
}
function message(text = "", kind = "", refresh = false) {
  $("status").className = kind;
  put(
    "status",
    html`${text}${refresh
      ? html`<button data-do="refresh">Обновить список</button>`
      : ""}`,
  );
}
async function request(payload, path = "workflow") {
  const response = await fetch("/api/retail/" + path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: "Bearer " + token } : {}),
    },
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok)
    throw Object.assign(new Error(result.error || result.code), {
      reply: result,
    });
  return result;
}
function signIn(reason = "") {
  token = "";
  data = null;
  query = target("overview");
  active++;
  clearTimeout(timer);
  $("modal").close();
  put("modal", "");
  put("nav", "");
  put("intro", "");
  put("tools", "");
  $("logout").hidden = true;
  document.querySelector("footer").hidden = true;
  put(
    "results",
    html`<form id="login" method="post" class="panel login">
      <h1>Вход в панель</h1>
      <p>Введите пароль оператора, заданный при запуске Лавки.</p>
      <label
        >Пароль<input
          required
          name="password"
          type="password"
          maxlength="512"
          autocomplete="current-password"
      /></label>
      <button class="primary">Войти</button>
    </form>`,
  );
  $("results").setAttribute("aria-busy", "false");
  $("login").elements.password.focus();
  message(reason, "danger");
}
function failure(err) {
  if (err.reply?.code === "login_required") return signIn();
  const reason =
    err.reply?.error || "Нет соединения с Лавкой. Проверьте локальный сервер.";
  if ($("modal").open) {
    $("modal-msg").textContent = reason;
    return;
  }
  message(
    reason + (err.reply?.event_id ? " · Событие №" + err.reply.event_id : ""),
    "danger",
    !!data,
  );
}
async function load(next = query, command = {}, keepTools = false) {
  if (busy) return;
  clearTimeout(timer);
  const sequence = ++active;
  const writing = !!command.action;
  busy = writing;
  $("results").setAttribute("aria-busy", "true");
  if (writing) {
    $("tools").inert = true;
    $("nav").inert = true;
  }
  message(
    command.action === "llm"
      ? "Ждём ответ модели…"
      : writing
        ? "Сохраняем…"
        : "Загрузка…",
  );
  try {
    const reply = await request({
      action: "read",
      ...next,
      ...command,
      ...(writing ? { revision: data.revision } : {}),
    });
    if (sequence !== active) return;
    data = reply;
    query = next;
    provider = reply.provider || provider;
    render(keepTools);
    const notice = reply.notice;
    message(notice?.result || "", notice?.level || "");
    if (!keepTools) window.scrollTo(0, 0);
    return true;
  } catch (err) {
    if (sequence !== active) return;
    if (
      err.reply?.revision !== undefined &&
      err.reply?.code !== "stale_revision"
    ) {
      data = err.reply;
      query = next;
      provider = data.provider || provider;
      render(false);
    }
    failure(err);
  } finally {
    if (writing) {
      busy = false;
      $("tools").inert = false;
      $("nav").inert = false;
    }
    if (sequence === active) $("results").setAttribute("aria-busy", "false");
  }
}
function dashboard() {
  const c = data.counts;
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
        ${c.imported
          ? html`<button class="link" data-do="demo">
              Загрузить демо-прайсы
            </button>`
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
        ? html`<button class="link" data-view="items" data-filter="pending">
            Ждут только соглашения · ${c.pending} →
          </button>`
        : ""}
    </section>`;
}
function toolbar(view) {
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
function search() {
  if (!$("search") || !$("search").reportValidity()) return;
  const fields = new FormData($("search"));
  const next = target(query.view, {
    page_size: Number(fields.get("size")),
    q: fields.get("q"),
    filter: fields.get("filter") || "",
  });
  if (fields.get("budget")) next.budget = Number(fields.get("budget"));
  if (query.view === "history") next.supplier = query.supplier;
  load(next, {}, true);
}
function paging() {
  const p = data.pagination;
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
      <p>
        Добавлено ${r.added} · Повторы ${r.repeats} · Конфликты ${r.conflicts} ·
        Ошибки ${r.failed}
      </p>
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
      ${e.action === "import" &&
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
function generation(hasCard = false) {
  return html`<button data-do="generate" class="${hasCard ? "" : "primary"}">
      ${hasCard ? "Создать заново" : "Создать карточку"}
    </button>
    ${provider.mode !== "off"
      ? html`<button data-do="llm" ${provider.remaining ? "" : "disabled"}>
          С LLM · ${provider.remaining}
        </button>`
      : ""}`;
}
function itemRow(x, i) {
  const o = x.offer;
  return html`<article class="panel product" data-index="${i}">
    <div class="bar">
      <div class="row">
        <div class="tile">${productIcon(o.name)}</div>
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
          ? generation()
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
function cardRow(x, i) {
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
            <div class="tile">${productIcon(o.name)}</div>
            <div>
              <h3>${c.short}</h3>
              <p>${c.description}</p>
              <small
                >${Array.isArray(c.features)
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
        : generation(!!c)}
    </div>
  </article>`;
}
function shelf({ card: c }) {
  return html`<article class="panel store-item">
    <div class="tile">${productIcon(c.title)}</div>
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
function render(keepTools) {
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
    put("results", dashboard());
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
    put("tools", toolbar(view));
  }
  const results = data[key];
  const hasFilter = query.q || query.filter || query.budget != null;
  put(
    "results",
    html`${paging()}
    ${results.length
      ? html`<div class="${view === "store" ? "shelf" : "stack"}">
          ${results.map(renderer)}
        </div>`
      : html`<article class="panel empty">
          ${hasFilter ? "Измените запрос или сбросьте фильтры." : empty}
        </article>`}
    ${data.pagination.pages > 1 && results.length > 2 ? paging() : ""}`,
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
function editor(i, defaults = false) {
  const item = data.items[i],
    card = defaults ? item.template : item.card;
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
function report(r) {
  modal(
    "Прайс №" + r.id,
    html`<p>
        Добавлено ${r.added} · Повторы ${r.repeats} · Конфликты ${r.conflicts} ·
        Ошибки ${r.failed}
      </p>
      <details>
        <summary>Исходный прайс</summary>
        <pre>${r.raw}</pre>
      </details>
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
async function upload(input) {
  const file = input.files[0];
  input.value = "";
  if (!file) return;
  if (file.size > 256000)
    return message("Прайс превышает лимит 256 КБ.", "danger");
  try {
    const raw = new TextDecoder("utf-8", {
      fatal: true,
      ignoreBOM: true,
    }).decode(await file.arrayBuffer());
    modal(
      "Проверить прайс",
      html`<p>${file.name} · ${file.size} байт</p>
        <pre>${raw.slice(0, 1200)}${raw.length > 1200 ? "…" : ""}</pre>
        <p>
          Совпадающие SKU останутся без изменений. Конфликты попадут в отчёт.
        </p>
        <button id="submit-import" class="primary">Импортировать</button>`,
    );
    $("submit-import").onclick = async () => {
      $("modal").close();
      const ok = await load(target("imports"), { action: "import", raw });
      if (ok && query.view === "imports" && data.imports[0])
        await detail(data.imports[0].id);
    };
  } catch {
    message("Не удалось прочитать файл. Используйте UTF-8.", "danger");
  }
}
async function detail(id) {
  const seq = active;
  try {
    const response = await request({
      action: "read",
      view: "imports",
      import_id: id,
    });
    if (seq === active) report(response.detail);
  } catch (err) {
    failure(err);
  }
}
function editPayload(form) {
  const fields = new FormData(form);
  if ($("raw").open) return JSON.parse(fields.get("json"));
  fields.delete("json");
  const item = data.items[form.dataset.index];
  return {
    ...(form.dataset.defaults ? item.template : item.card),
    ...Object.fromEntries(fields),
  };
}
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target;
  if (busy) return;
  if (form.id === "search") return search();
  if (form.id === "login") {
    const password = form.elements.password.value;
    form.reset();
    try {
      token = (await request({ action: "login", password }, "session")).token;
      await load(target("overview"));
    } catch (err) {
      failure(err);
    }
    return;
  }
  if (form.hasAttribute("data-deal")) {
    const name = data.suppliers[form.dataset.deal].name;
    const agreement = { name, ...Object.fromEntries(new FormData(form)) };
    if (agreement.terms === "Выбранные SKU") {
      agreement.skus = agreement.codes
        .split(/\r?\n/)
        .map((x) => x.trim())
        .filter(Boolean);
    }
    delete agreement.codes;
    if (
      confirm(
        "Записать решение для «" +
          name +
          "»?\n" +
          labels[agreement.state] +
          " · " +
          (agreement.skus?.join(", ") || agreement.terms) +
          " · до " +
          dateText(agreement.until),
      )
    )
      load(
        target("suppliers", {
          page: query.page,
          page_size: query.page_size,
          q: query.q || "",
        }),
        { action: "agreement", agreement },
      );
  }
  if (form.id === "edit") {
    let card;
    try {
      card = editPayload(form);
    } catch {
      $("modal-msg").textContent = "Исправьте JSON карточки.";
      return;
    }
    if (
      !card ||
      Array.isArray(card) ||
      typeof card !== "object" ||
      !Object.keys(card).length ||
      JSON.stringify(card).length > 6000
    ) {
      $("modal-msg").textContent =
        "Нужен непустой объект JSON до 6000 символов.";
      return;
    }
    $("modal").close();
    const sku = data.items[form.dataset.index].offer.sku;
    load(target("cards", { focus: sku }), { action: "edit", sku, card });
  }
});
document.addEventListener(
  "toggle",
  (e) => {
    if (e.target.id !== "raw") return;
    const form = $("edit");
    if (!form) return;
    if (e.target.open) {
      const fields = new FormData(form);
      fields.delete("json");
      const item = data.items[form.dataset.index];
      form.elements.json.value = JSON.stringify(
        {
          ...(form.dataset.defaults ? item.template : item.card),
          ...Object.fromEntries(fields),
        },
        null,
        2,
      );
    }
    for (const field of form.querySelectorAll("input,select"))
      field.disabled = e.target.open;
  },
  true,
);
document.addEventListener("input", (e) => {
  if (e.target.closest("#search") && e.target.tagName === "INPUT") {
    clearTimeout(timer);
    timer = setTimeout(search, 240);
  }
});
document.addEventListener("change", (e) => {
  if (e.target.name === "terms") {
    const input = e.target.form.elements.codes;
    input.disabled = e.target.value !== "Выбранные SKU";
    input.required = !input.disabled;
    input.closest("label").hidden = input.disabled;
    if (!input.disabled) input.focus();
  }
  if (e.target.id === "file") upload(e.target);
  if (e.target.closest("#search") && e.target.tagName === "SELECT") search();
});
const prompts = {
  approve: "Одобрить карточку",
  reject: "Отклонить карточку",
  publish: "Опубликовать на демовитрине",
  generate: "Заменить текущую карточку шаблоном",
  llm: "Создать новый черновик с помощью модели",
};
document.addEventListener("click", async (e) => {
  const button = e.target.closest("button");
  if (!button || busy) return;
  if (button.dataset.view)
    return load(
      target(button.dataset.view, { filter: button.dataset.filter || "" }),
    );
  const action = button.dataset.do;
  if (!action) return;
  const i = button.closest("[data-index]")?.dataset.index;
  switch (action) {
    case "logout":
      try {
        await request({ action: "logout" }, "session");
        signIn();
      } catch (err) {
        failure(err);
      }
      return;
    case "close":
      return $("modal").close();
    case "demo":
      return load(target("suppliers"), { action: "demo" });
    case "reset":
      if (
        confirm(
          "Удалить все прайсы, соглашения, карточки и журнал панели? Игра сохранится. Лимит LLM не сбросится.",
        )
      )
        load(target("overview"), { action: "reset", confirm: true });
      return;
    case "refresh":
      return load(query);
    case "prev":
    case "next":
      return load({
        ...query,
        page: query.page + (action === "next" ? 1 : -1),
      });
    case "clear":
      return load(
        target(
          query.view,
          query.view === "history" ? { supplier: query.supplier } : {},
        ),
      );
    case "audit-report":
      return detail(Number(data.events[i].target));
    case "report":
      return detail(data.imports[i].id);
    case "history":
      return load(target("history", { supplier: data.suppliers[i].name }));
    case "draft":
      return modal(
        "Черновик запроса",
        html`<p>Здравствуйте, команда «${data.suppliers[i].name}»!</p>
          <p>
            Просим подтвердить условия размещения позиций вашего прайса на
            демонстрационной витрине «Лавки» и указать срок соглашения.
          </p>
          <small>Демо · Сообщение не отправляется.</small>`,
      );
    case "inspect":
      return load(
        target("items", {
          q: data.events[i].target,
          focus: data.events[i].target,
        }),
      );
    case "edit":
      return editor(i);
    case "restore":
      editor(i, true);
      $("edit").dataset.defaults = "true";
      return;
  }
  const item = data.items[i],
    sku = item.offer.sku;
  if (action === "contract")
    return load(target("suppliers", { q: item.offer.supplier }));
  if (action === "open-card") return load(target("cards", { focus: sku }));
  if (prompts[action] && (action !== "generate" || item.card)) {
    const extra =
      action === "llm"
        ? provider.mode === "local"
          ? "\nДанные получит локальная модель."
          : "\nДанные получит внешний провайдер. Возможна оплата."
        : "";
    if (!confirm(prompts[action] + " · " + sku + "?" + extra)) return;
  }
  load(target(action === "publish" ? "store" : "cards", { focus: sku }), {
    action,
    sku,
    ...(action === "llm" ? { confirm: true } : {}),
  });
});
load(target("overview"));
