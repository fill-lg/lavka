const { run, assert, capture, by, idle, click, root } = require("./common.cjs");
const path = require("node:path");
const sources = require(path.join(root, "fixtures/home.json"));
async function choose(page, field, value) {
  await page
    .locator('#search [name="' + field + '"]')
    .selectOption(String(value));
  await idle(page);
}
async function assertWidth(p, name) {
  const widths = await p.evaluate(() => [
    document.documentElement.scrollWidth,
    innerWidth,
  ]);
  assert.equal(widths[0], widths[1], name + " overflow " + widths);
}
async function search(p, value, text) {
  await p.getByPlaceholder("Поиск", { exact: true }).fill(value);
  await p.locator(".pager").first().getByText(text).waitFor();
  await idle(p);
}
async function pages({ page: p, url, context, restart }) {
  const requests = [];
  p.on("request", (r) => {
    if (r.url().endsWith("/workflow")) requests.push(r.postDataJSON());
  });
  await p.goto(url + "/retail");
  await idle(p);
  await click(p, "Запустить демо →");
  await click(p, "Ассортимент");
  await choose(p, "size", 3);
  await click(p, "Далее →");
  assert.equal(requests.at(-1).page, 2);
  assert.equal(requests.at(-1).page_size, 3);
  assert.equal(await p.locator(".product").count(), 3);
  await search(p, "ШАПКА", "1–3 из 3");
  assert.equal(requests.at(-1).page, 1);
  await p.getByLabel("Бюджет на 1 шт.").fill("200");
  await p.getByText("Нет совпадений").waitFor();
  await click(p, "Сбросить фильтры");
  await choose(p, "filter", "pending");
  assert.equal(requests.at(-1).filter, "pending");
  await click(p, "Создать карточку");
  await click(p, "Проверить QA");
  assert.equal(await by(p, "Одобрить").count(), 0);
  await click(p, "К соглашению →");
  await p.locator("select[name=terms]").first().selectOption("Выбранные SKU");
  await p.locator("textarea[name=codes]").first().fill("W00");
  await p.locator("select[name=state]").first().selectOption("approved");
  await click(p, "Записать решение");
  assert.equal(
    await p.locator("textarea[name=codes]").first().inputValue(),
    "W00",
  );
  await click(p, "История решений");
  assert.match(await p.locator("#results").innerText(), /Одобрено/);
  await click(p, "Карточки");
  await click(p, "Редактировать");
  await p.locator("input[name=title]").fill("");
  await click(p, "Сохранить черновик");
  await click(p, "Проверить QA");
  assert.equal(await by(p, "Одобрить").count(), 0);
  assert.match(await p.locator("#results").innerText(), /обязательное поле/);
  await click(p, "Редактировать");
  await click(p, "Восстановить по прайсу");
  await click(p, "Сохранить черновик");
  await click(p, "Проверить QA");
  await by(p, "Одобрить").waitFor();
  const other = await context.newPage();
  await other.goto(url + "/retail");
  await idle(other);
  await click(other, "Карточки");
  await click(p, "Одобрить");
  await click(other, "Отклонить");
  assert.match(await other.locator("#status").innerText(), /в другой вкладке/);
  await capture(other, "stale");
  await click(other, "Обновить список");
  await by(other, "Опубликовать").waitFor();
  await click(p, "Опубликовать");
  await p.locator(".store-item").waitFor();
  await other.close();
  const reloaded = await restart();
  await p.goto(reloaded + "/retail");
  await idle(p);
  await click(p, "Витрина");
  assert.equal(await p.locator(".store-item").count(), 1);
  await click(p, "Журнал");
  await choose(p, "filter", "error");
  assert.match(await p.locator("#results").innerText(), /stale_revision/);
  assert.match(await p.locator("#results").innerText(), /qa_failed/);
  await capture(p, "errors");
  await click(p, "Поставщики");
  await p.locator("select[name=state]").first().selectOption("rejected");
  await click(p, "Записать решение");
  await click(p, "Витрина");
  assert.equal(await p.locator(".store-item").count(), 0);
  await click(p, "Импорт");
  await p.locator("#file").setInputFiles({
    name: "sample.json",
    mimeType: "application/json",
    buffer: Buffer.from(
      JSON.stringify([
        { ...sources[0], sku: "ZZ", name: '<img onerror="alert(1)" src=x>' },
        {},
      ]),
    ),
  });
  await click(p, "Импортировать");
  await p.locator("#modal table").waitFor();
  assert.match(await p.locator("#modal").innerText(), /Ошибка/);
  assert.equal(await p.locator("img").count(), 0);
  await click(p, "Закрыть");
  await p
    .locator("#file")
    .setInputFiles({
      name: "broken.json",
      mimeType: "application/json",
      buffer: Buffer.from("["),
    });
  await click(p, "Импортировать");
  await p
    .locator("#status")
    .getByText(/Неверный JSON/)
    .waitFor();
  assert.equal(await p.locator("dialog[open]").count(), 0);
  await click(p, "Журнал");
  await click(p, "Открыть прайс");
  await p.locator("#modal table").waitFor();
  assert.match(await p.locator("#modal").innerText(), /ZZ/);
  await click(p, "Закрыть");
  await click(p, "Ассортимент");
  await search(p, "ZZ", "1–1 из 1");
  assert.match(await p.locator("#results").innerText(), /<img onerror/);
  assert.equal(await p.locator("img").count(), 0);
  await click(p, "Сброс демо");
  await p.locator(".hero").waitFor();
  assert.match(await p.locator(".stats").innerText(), /Импортировано\s*0/);
  console.log(
    "PASS browser: SQL pages, search, price cap, gating, editor, stale tab, restart, error history, recall, XSS, reset",
  );
}
async function login({ page: p, url }) {
  await p.goto(url + "/retail");
  await p.getByLabel("Пароль").waitFor();
  await p.getByLabel("Пароль").fill("not-valid");
  await by(p, "Войти").click();
  await p.getByText("Пароль не подходит").waitFor();
  await p.getByLabel("Пароль").fill("test-access-browser");
  await by(p, "Войти").click();
  await by(p, "Запустить демо →").waitFor();
  await click(p, "Запустить демо →");
  assert.equal(await p.locator(".supplier").count(), 3);
  await by(p, "Выйти").click();
  await p.getByLabel("Пароль").waitFor();
  assert.equal(await p.locator(".supplier").count(), 0);
  console.log("PASS browser: password login and logout");
}
async function mobile({ page: p, url }) {
  await p.setViewportSize({ width: 390, height: 844 });
  await p.goto(url + "/retail");
  await idle(p);
  await capture(p, "mobile-landing");
  await click(p, "Запустить демо →");
  await p.locator("select[name=state]").first().selectOption("approved");
  await click(p, "Записать решение");
  await click(p, "Ассортимент");
  await click(p, "Создать карточку");
  await capture(p, "mobile-card");
  for (const name of ["Проверить QA", "Одобрить", "Опубликовать"])
    await click(p, name);
  await capture(p, "mobile-store");
  for (const width of [320, 390, 768, 1024]) {
    await p.setViewportSize({ width, height: 844 });
    for (const name of [
      "Обзор",
      "Поставщики",
      "Импорт",
      "Ассортимент",
      "Карточки",
      "Витрина",
      "Журнал",
    ]) {
      await click(p, name);
      await assertWidth(p, name);
    }
  }
  console.log("PASS responsive: 7 sections × 4 widths");
}
async function game({ page: p, url, restart }) {
  await p.goto(url);
  await by(p, "Управление").click();
  await p.locator("#auto").check();
  await p.locator("#low").fill("5");
  await p.locator("#batch").fill("5");
  await by(p, "Сохранить").click();
  await p
    .locator("#traffic")
    .getByText(/автозаказ вкл/)
    .waitFor({ state: "attached" });
  await by(p, "Магазин").click();
  await by(p, "Продать 1").click();
  await p
    .locator("aside")
    .getByText(/автозаказов 1/)
    .waitFor();
  await by(p, "Операции").click();
  await p.locator("#rows").getByText("Автозаказ", { exact: true }).waitFor();
  await by(p, "Магазин").click();
  const before = await p.locator("#stats").innerText();
  const stock = await p.locator("#goods").innerText();
  await by(p, "+30").click();
  await p
    .locator("#day")
    .getByText(/День 31/)
    .waitFor();
  await p.goto(await restart());
  await p
    .locator("#day")
    .getByText(/День 31/)
    .waitFor();
  await p.locator("#undo").click();
  await p
    .locator("#day")
    .getByText(/День 1$/)
    .waitFor();
  assert.equal(await p.locator("#stats").innerText(), before);
  assert.equal(await p.locator("#goods").innerText(), stock);
  console.log(
    "PASS game in Chromium: sale, automatic reorder, 30 days, restart and undo",
  );
}
async function all() {
  await run(game);
  await run(pages);
  await run(login, { RETAIL_PASSWORD: "test-access-browser" });
  await run(mobile);
}
all().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
