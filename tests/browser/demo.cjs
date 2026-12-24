const { run, assert, capture, by, click, idle } = require("./common.cjs");
async function demo({ page, url }) {
  await page.goto(url);
  await page.locator('a[href="/retail"]').click();
  await idle(page);
  await by(page, "Запустить демо →").waitFor();
  await capture(page, "01-start");
  await click(page, "Запустить демо →");
  await click(page, "Импорт");
  await page.getByRole("button", { name: "Посмотреть отчёт" }).last().click();
  await page.locator("#modal table").waitFor();
  assert.match(await page.locator("#modal table").innerText(), /W00/);
  await capture(page, "01b-prices");
  await click(page, "Закрыть");
  await click(page, "Поставщики");
  const first = page.locator(".supplier").first();
  await first.locator("[name=state]").selectOption("approved");
  assert.match(await first.innerText(), /Снежная линия/);
  await click(page, "Записать решение");
  await first.locator(".badge.approved").waitFor();
  await capture(page, "02-supplier");
  await click(page, "Ассортимент");
  await page.locator(".product summary").first().click();
  await page
    .locator(".product")
    .first()
    .evaluate((element) => element.scrollIntoView({ block: "start" }));
  await capture(page, "03-items");
  await page.locator(".product summary").first().click();
  await click(page, "Создать карточку");
  await capture(page, "04-card");
  await click(page, "Проверить QA");
  await capture(page, "05-qa");
  await click(page, "Одобрить");
  await capture(page, "06-approved");
  await click(page, "Опубликовать");
  await page.locator(".store-item").waitFor();
  assert.match(await page.locator(".store-item").innerText(), /Шапка Лёд/);
  await capture(page, "07-store");
  await click(page, "Журнал");
  await capture(page, "08-journal");
  await click(page, "Обзор");
  await capture(page, "09-summary");
  console.log("PASS demo: approval, QA, storefront, journal");
}
run(demo).catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
