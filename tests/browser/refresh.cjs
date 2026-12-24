const { run, assert, capture, by, click, idle, root } = require("./common.cjs");
const path = require("node:path");

async function scenario({ page: p, context, url, restart }) {
  await p.goto(url + "/retail");
  await idle(p);
  assert.equal(await by(p, "Сверить изменения").count(), 0);
  await click(p, "Импорт");
  await p
    .locator("#file")
    .setInputFiles(path.join(root, "fixtures/archive/previous.json"));
  await click(p, "Импортировать");
  await p.locator("#modal table").waitFor();
  await click(p, "Закрыть");
  await click(p, "Поставщики");
  await p.locator("[name=state]").first().selectOption("approved");
  await click(p, "Записать решение");
  await click(p, "Ассортимент");
  const heater = p.locator(".product").filter({ hasText: "W06" });
  assert.match(await heater.innerText(), /Характеристики не указаны/);
  const umbrella = p.locator(".product").filter({ hasText: "W08" });
  assert.match(await umbrella.innerText(), /нет остатка/);
  await heater
    .getByRole("button", { name: "Создать карточку", exact: true })
    .click();
  await idle(p);
  for (const action of ["Проверить QA", "Одобрить", "Опубликовать"])
    await click(p, action);
  assert.match(await p.locator(".store-item").innerText(), /Грелка Лёд/);

  await click(p, "Обзор");
  await click(p, "Сверить изменения");
  const modal = p.locator("#modal");
  await modal.locator(".revisions").waitFor();
  assert.equal(await modal.locator("li").count(), 6);
  assert.match(await modal.innerText(), /0 → 12 шт/);
  assert.match(await modal.innerText(), /на витрине не будет\s+карточки\s+W06/);
  await capture(p, "refresh");
  for (const width of [320, 390, 768, 1024]) {
    await p.setViewportSize({ width, height: 844 });
    assert.ok(await modal.evaluate((e) => e.scrollWidth <= e.clientWidth));
    assert.ok(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
  }
  await p.setViewportSize({ width: 1180, height: 800 });
  await click(p, "Отмена");
  await click(p, "Витрина");
  assert.equal(await p.locator(".store-item").count(), 1);
  await click(p, "Обзор");
  await click(p, "Сверить изменения");
  const other = await context.newPage();
  await other.goto(url + "/retail");
  await idle(other);
  await click(other, "Поставщики");
  await other.locator("[name=state]").nth(1).selectOption("approved");
  await other
    .locator(".supplier")
    .nth(1)
    .getByRole("button", { name: "Записать решение" })
    .click();
  await idle(other);
  await other.close();
  await click(p, "Обновить демопрайсы");
  assert.match(await p.locator("#status").innerText(), /в другой вкладке/);
  await click(p, "Обновить список");
  await click(p, "Сверить изменения");
  await click(p, "Обновить демопрайсы");
  assert.match(await p.locator("#status").innerText(), /Обновлено позиций — 6/);
  assert.equal(await by(p, "Сверить изменения").count(), 0);
  await click(p, "Витрина");
  assert.equal(await p.locator(".store-item").count(), 0);
  await p.goto((await restart()) + "/retail");
  await idle(p);
  await click(p, "Журнал");
  await p.locator("#search [name=filter]").selectOption("refresh_demo");
  await idle(p);
  await click(p, "Открыть прайс");
  await modal.locator("table").waitFor();
  assert.equal(await modal.locator("tbody tr").count(), 6);
  await modal.getByText("Предыдущие версии").click();
  await modal.getByText("W06 · Опубликовано").click();
  assert.match(await modal.innerText(), /Нет характеристик/);
  await click(p, "Закрыть");
  await click(p, "Карточки");
  assert.equal(await p.locator(".product .draft").count(), 1);
  assert.equal(await p.locator(".product .issue").count(), 0);
  assert.match(await p.locator(".product").innerText(), /Цвет — синий/);
  assert.equal(await by(p, "Опубликовать").count(), 0);
  for (const action of ["Проверить QA", "Одобрить", "Опубликовать"])
    await click(p, action);
  assert.match(await p.locator(".store-item").innerText(), /Цвет — синий/);
  await click(p, "Ассортимент");
  assert.equal(await umbrella.locator(".issue").count(), 0);
  assert.match(await umbrella.innerText(), /12 шт/);
  console.log(
    "PASS demo refresh: six source changes, cancellation, stale tab, archived publication, review, restart, four widths",
  );
}
run(scenario).catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
