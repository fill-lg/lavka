// Session state, requests and event handling. Credentials never enter the view model.
import {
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
} from "./retail-view.js";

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
    render({ query, data, provider }, keepTools);
    const notice = reply.notice;
    const text = command.agreement
      ? "Решение записано · " +
        command.agreement.name +
        " · " +
        labels[command.agreement.state]
      : notice?.result || "";
    message(text, notice?.level || "");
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
      render({ query, data, provider }, false);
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
    case "review-updates":
      return reviewUpdates(data.demo_updates);
    case "apply-updates":
      $("modal").close();
      return load(target("overview"), {
        action: "refresh_demo",
        confirm: true,
      });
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
      return editor(data.items[i], i);
    case "restore":
      editor(data.items[i], i, true);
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
