import os
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[3]
BASE_URL = "http://127.0.0.1:8011"
SERVER_SCRIPT = Path(__file__).with_name("server.py")


@pytest.fixture(scope="session")
def e2e_server(tmp_path_factory):
    temp_dir = tmp_path_factory.mktemp("yadro-e2e")
    env = os.environ.copy()
    db_path = temp_dir / "e2e.sqlite"
    control = temp_dir / "provider-mode.txt"
    control.write_text("normal", encoding="utf-8")
    env["E2E_DB_PATH"] = str(db_path)
    env["E2E_CONTROL_PATH"] = str(control)
    env["E2E_PORT"] = "8011"
    process = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT)],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 40
    ready = False
    while time.monotonic() < deadline:
        if process.poll() is not None:
            stdout, stderr = process.communicate()
            pytest.fail(f"E2E server exited before startup.\n{stdout}\n{stderr}")
        try:
            with urllib.request.urlopen(f"{BASE_URL}/api/meta/options", timeout=1) as response:
                ready = response.status == 200
            if ready:
                break
        except (urllib.error.URLError, TimeoutError):
            time.sleep(0.25)
    if not ready:
        process.terminate()
        stdout, stderr = process.communicate(timeout=10)
        pytest.fail(f"E2E server did not become ready.\n{stdout}\n{stderr}")

    yield db_path, control

    process.terminate()
    process.wait(timeout=10)
    process.stdout.close()
    process.stderr.close()


@pytest.fixture(scope="session")
def browser(e2e_server):
    with sync_playwright() as playwright:
        browser_instance = playwright.chromium.launch(headless=True)
        yield browser_instance
        browser_instance.close()


@pytest.fixture
def page(browser, request):
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.tracing.start(screenshots=True, snapshots=True)
    try:
        yield context.new_page()
    finally:
        if getattr(request.node, "rep_call", None) and request.node.rep_call.failed:
            folder = ROOT / "playwright-artifacts"
            folder.mkdir(exist_ok=True)
            context.tracing.stop(path=folder / f"{request.node.name}.zip")
        else:
            context.tracing.stop()
        context.close()


@pytest.mark.e2e
def test_signup_quiz_ai_plan_and_chat_persist(page):
    email = f"e2e-{time.time_ns()}@example.test"
    page.goto(f"{BASE_URL}/login.html")
    page.get_by_role("button", name="Регистрация").click()
    page.locator("#email").fill(email)
    page.locator("#password").fill("secret123")
    page.locator("#submitBtn").click()

    expect(page).to_have_url(f"{BASE_URL}/quiz.html")
    next_button = page.locator("#nextBtn")
    expect(next_button).to_be_disabled()
    page.locator('#skinTypeOptions .option-card[data-id="normal"]').click()
    expect(next_button).to_be_enabled()
    next_button.click()
    expect(page.locator("#stepLabel")).to_have_text("Шаг 2 из 2")
    next_button.click()

    expect(page).to_have_url(f"{BASE_URL}/budget.html")
    expect(page.locator("#presets .preset").first).to_be_visible()
    page.locator("#budgetSlider").evaluate(
        "(slider) => { slider.value = '20000'; slider.dispatchEvent(new Event('input', { bubbles: true })); }"
    )
    page.locator("#submitBtn").click()
    expect(page).to_have_url(f"{BASE_URL}/plan.html")
    expect(page.locator("#planOrigin")).to_have_text("Базовый подбор")

    page.locator("#generatePlan").click()
    expect(page.locator("#aiDraft")).to_be_visible(timeout=15000)
    expect(page.locator("#draftSummary")).to_have_text("Deterministic test proposal")
    page.locator("#applyDraft").click()
    expect(page.locator("#planOrigin")).to_have_text("Подобрано с ИИ")
    page.reload()
    expect(page.locator("#planOrigin")).to_have_text("Подобрано с ИИ")
    first_link = page.locator('[data-drop-list][data-tod="morning"] .product-name').first
    expect(first_link).to_be_visible()
    product_href = first_link.get_attribute("href")
    page.goto(f"{BASE_URL}/calendar.html")
    expect(page.locator(f'.calendar-product[href="{product_href}"]')).to_be_visible()

    page.goto(f"{BASE_URL}/chat.html")
    expect(page.locator("#chatStatus")).to_have_text("История сохраняется")
    page.locator("#chatInput").fill("Как наносить средства?")
    page.locator("#sendBtn").click()
    expect(page.locator("#chatArea")).to_contain_text("Deterministic E2E answer")

    page.reload()
    expect(page.locator("#chatArea")).to_contain_text("Как наносить средства?")
    expect(page.locator("#chatArea")).to_contain_text("Deterministic E2E answer")


@pytest.mark.e2e
def test_browser_context_does_not_inherit_another_users_profile(browser, e2e_server):
    context = browser.new_context()
    page_instance = context.new_page()

    page_instance.goto(f"{BASE_URL}/plan.html")

    expect(page_instance).to_have_url(f"{BASE_URL}/login.html")
    assert page_instance.evaluate("localStorage.getItem('yadro_profile_id')") is None
    context.close()


@pytest.mark.e2e
def test_browser_native_validation_blocks_invalid_registration(page):
    page.goto(f"{BASE_URL}/login.html")
    page.get_by_role("button", name="Регистрация").click()
    page.locator("#email").fill("not-an-email")
    page.locator("#password").fill("12345")

    assert page.locator("#email").evaluate("(input) => input.checkValidity()") is False
    assert page.locator("#password").evaluate("(input) => input.checkValidity()") is False
    page.locator("#submitBtn").click()
    expect(page).to_have_url(f"{BASE_URL}/login.html")

def signup_and_build(page, skins=("normal",), concerns=(), budget=20000):
    email = f"e2e-{time.time_ns()}@example.test"
    page.goto(f"{BASE_URL}/login.html")
    page.get_by_role("button", name="Регистрация").click()
    submit_credentials(page, email)
    expect(page).to_have_url(f"{BASE_URL}/quiz.html")
    fill_quiz(page, skins, concerns)
    submit_budget(page, budget)
    return email


def submit_credentials(page, email):
    page.locator("#email").fill(email)
    page.locator("#password").fill("secret123")
    page.locator("#submitBtn").click()


def fill_quiz(page, skins, concerns):
    for skin in skins:
        page.locator(f'#skinTypeOptions [data-id="{skin}"]').click()
    page.locator("#nextBtn").click()
    for concern in concerns:
        page.locator(f'#concernOptions [data-id="{concern}"]').click()
    page.locator("#nextBtn").click()


def submit_budget(page, budget):
    expect(page.locator("#presets .preset").first).to_be_visible()
    page.locator("#budgetSlider").evaluate(
        "(slider, value) => { slider.value = value; slider.dispatchEvent(new Event('input')); }",
        str(budget),
    )
    page.locator("#submitBtn").click()
    expect(page).to_have_url(f"{BASE_URL}/plan.html")
    expect(page.locator("#planOrigin")).to_have_text("Базовый подбор")


def saved_plan(page):
    pid = page.evaluate("localStorage.getItem('yadro_profile_id')")
    response = page.request.get(f"{BASE_URL}/api/plan/{pid}")
    assert response.ok
    return response.json()


@pytest.mark.e2e
def test_login_logout_and_multiple_quiz_choices(page):
    email = signup_and_build(page, ("sensitive", "combination"), ("pores",), 11000)
    page.goto(f"{BASE_URL}/profile.html")
    expect(page.locator(".skin-types")).to_contain_text("Чувствительная")
    expect(page.locator(".skin-types")).to_contain_text("Комбинированная")
    expect(page.locator(".concern-list")).to_contain_text("Расширенные поры")
    expect(page.locator("#ownerPanel")).to_have_count(0)
    page.locator("#logoutAccount").click()
    expect(page).to_have_url(f"{BASE_URL}/login.html")
    page.goto(f"{BASE_URL}/calendar.html")
    expect(page).to_have_url(f"{BASE_URL}/login.html")
    submit_credentials(page, email)
    expect(page).to_have_url(f"{BASE_URL}/plan.html")
    assert saved_plan(page)["budget"] == 11000


@pytest.mark.e2e
def test_diagnostics_visible_only_in_owner_profile(page):
    page.goto(f"{BASE_URL}/login.html")
    submit_credentials(page, "e2e-owner@example.test")
    expect(page).to_have_url(f"{BASE_URL}/quiz.html")
    fill_quiz(page, ("normal",), ())
    submit_budget(page, 5000)
    page.goto(f"{BASE_URL}/profile.html")
    expect(page.locator("#ownerPanel > summary")).to_be_visible()
    expect(page.locator("#logoutAccount")).to_be_visible()


@pytest.mark.e2e
def test_catalog_filters_favorite_and_manual_plan_edit(page):
    signup_and_build(page, budget=1000)
    page.goto(f"{BASE_URL}/catalog.html")
    page.locator("#searchInput").fill("CeraVe")
    page.locator('[data-key="cleanser"]').click()
    expect(page.locator('[data-fav="cleanser-cerave-foaming"]')).to_be_visible()
    expect(page.locator('[data-fav="cleanser-cerave-hydrating"]')).to_have_count(0)
    page.locator('[data-key="__budget"]').click()
    favorite = page.locator('[data-fav="cleanser-cerave-hydrating"]')
    expect(favorite).to_be_visible()
    favorite.click()
    expect(favorite).to_have_attribute("aria-pressed", "true")
    page.reload()
    page.locator('[data-key="__budget"]').click()
    expect(favorite).to_have_attribute("aria-pressed", "true")
    page.locator("#searchInput").fill("zz-no-such-product")
    expect(page.locator("#results")).to_contain_text("Ничего не нашлось")
    page.locator("#searchInput").fill("CeraVe")
    page.locator('a[href="product.html?id=cleanser-cerave-hydrating"]').click()
    expect(page.locator(".compare-row")).not_to_have_count(0)
    expect(page.locator(".compare-price.src-seed").first).to_have_attribute("title", "Ориентировочная цена по рынку, не live-данные")

    before = saved_plan(page)
    page.goto(f"{BASE_URL}/plan.html")
    page.locator('#todTabs [data-tod="evening"]').click()
    add = page.locator('[data-add="cleanser-cerave-hydrating"]')
    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/items")) as added:
        add.click()
    assert added.value.ok
    evening = page.locator('[data-drop-list][data-tod="evening"] .plan-item')
    added_item = evening.filter(has=page.locator('a[href="product.html?id=cleanser-cerave-hydrating"]'))
    expect(added_item).to_have_count(1)
    after = saved_plan(page)
    assert after["spent"] > before["spent"]
    assert after["plan"]["morning"] == before["plan"]["morning"]

    if evening.count() < 2:
        # Keep the same scenario deterministic if the base catalog changes.
        page.goto(f"{BASE_URL}/product.html?id=cleanser-cerave-foaming")
        with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/items")) as response:
            page.locator('[data-add-tod="evening"]').click()
        assert response.value.ok
        page.goto(f"{BASE_URL}/plan.html")
    expect(evening.nth(1)).to_be_visible()
    reordered_id = evening.last.get_attribute("data-item-id")
    handle = evening.last.locator("[data-drag-handle]")
    handle.scroll_into_view_if_needed()
    source = handle.bounding_box()
    target = evening.first.bounding_box()
    assert source and target
    page.mouse.move(source["x"] + source["width"] / 2, source["y"] + source["height"] / 2)
    page.mouse.down()
    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/reorder")) as reorder:
        page.mouse.move(target["x"] + 20, target["y"] + 3, steps=20)
        page.mouse.up()
    assert reorder.value.ok
    page.reload()
    expect(evening.first).to_have_attribute("data-item-id", reordered_id)
    with page.expect_response(lambda r: r.request.method == "DELETE" and "/items/" in r.url) as removed:
        added_item.locator("[data-remove-item]").click()
    assert removed.value.ok
    expect(added_item).to_have_count(0)
    page.reload()
    expect(added_item).to_have_count(0)
    remaining = saved_plan(page)
    unique_prices = {
        row["product"]["id"]: row["price"]["price"]
        for block in remaining["plan"].values() for row in block
    }
    assert remaining["spent"] == sum(unique_prices.values())

    page.goto(f"{BASE_URL}/catalog.html")
    page.locator('[data-key="__budget"]').click()
    favorite.click()
    expect(favorite).to_have_attribute("aria-pressed", "false")


@pytest.mark.e2e
@pytest.mark.parametrize("width", [390, 1440])
def test_calendar_marks_survive_profile_edits_and_fit_viewport(page, width):
    page.set_viewport_size({"width": width, "height": 900})
    signup_and_build(page, concerns=("pores",), budget=10000)
    page.goto(f"{BASE_URL}/catalog.html")
    page.locator('[data-fav="cleanser-cerave-foaming"]').click()
    expect(page.locator('[data-fav="cleanser-cerave-foaming"]')).to_have_attribute("aria-pressed", "true")
    page.goto(f"{BASE_URL}/calendar.html")
    mark = page.get_by_role("checkbox").first
    expect(mark).to_have_attribute("aria-checked", "false")
    name = mark.get_attribute("aria-label")
    mark.click()
    expect(mark).to_have_attribute("aria-checked", "true")
    page.reload()
    expect(page.get_by_role("checkbox", name=name, exact=True)).to_have_attribute("aria-checked", "true")
    today = page.locator("[data-date].is-current")
    date = today.get_attribute("data-date")
    page.locator(f'[data-date]:not([data-date="{date}"])').first.click()
    expect(page.locator("#checklist")).to_have_attribute("aria-busy", "false")
    expect(page.get_by_role("checkbox", checked=True)).to_have_count(0)
    today.click()
    page.locator('[data-tod="evening"]').click()
    expect(page.locator("#checklist")).to_have_attribute("aria-busy", "false")
    expect(page.get_by_role("checkbox", checked=True)).to_have_count(0)
    for path, anchor in (
        ("calendar", "#checklist"),
        ("plan", "#generatePlan"),
        ("catalog", ".catalog-card"),
        ("chat", "#chatInput"),
        ("profile", "#editBudget"),
    ):
        page.goto(f"{BASE_URL}/{path}.html")
        expect(page.locator(anchor).first).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), path

    page.goto(f"{BASE_URL}/profile.html")
    page.locator("#editBudget").click()
    submit_budget(page, 11000)
    assert saved_plan(page)["budget"] == 11000
    page.goto(f"{BASE_URL}/profile.html")
    page.locator("#redoQuiz").click()
    fill_quiz(page, ("combination",), ())
    submit_budget(page, 11000)
    assert saved_plan(page)["profile"]["skin_types"] == ["normal", "combination"]
    pid = page.evaluate("localStorage.getItem('yadro_profile_id')")
    favorites = page.request.get(f"{BASE_URL}/api/favorites/{pid}").json()
    assert "cleanser-cerave-foaming" in favorites["ids"]
    page.goto(f"{BASE_URL}/calendar.html")
    expect(page.get_by_role("checkbox", name=name, exact=True)).to_have_attribute("aria-checked", "true")
    page.get_by_role("checkbox", name=name, exact=True).click()
    expect(page.get_by_role("checkbox", name=name, exact=True)).to_have_attribute("aria-checked", "false")


@pytest.mark.e2e
def test_ai_preview_reopens_and_dismissal_preserves_plan(page):
    signup_and_build(page)
    before = saved_plan(page)
    page.locator("#generatePlan").click()
    expect(page.locator("#draftRoutines section")).to_have_count(2)
    expect(page.locator("#draftPrice")).to_contain_text("₽")
    assert saved_plan(page) == before
    page.reload()
    expect(page.locator("#aiDraft")).to_be_visible()
    page.locator("#dismissDraft").click()
    expect(page.locator("#plannerStatus")).to_contain_text("остался без изменений")
    page.reload()
    expect(page.locator("#planOrigin")).to_have_text("Базовый подбор")
    expect(page.locator("#aiDraft")).to_be_hidden()
    assert saved_plan(page) == before


@pytest.mark.e2e
@pytest.mark.parametrize(("mode", "status"), [("offline", 503), ("invalid", 422)])
def test_bad_ai_reply_keeps_current_plan(page, e2e_server, mode, status):
    signup_and_build(page)
    before = saved_plan(page)
    _, control = e2e_server
    control.write_text(mode, encoding="utf-8")
    try:
        with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/ai-draft")) as response:
            page.locator("#generatePlan").click()
        assert response.value.status == status
        expect(page.locator("#plannerStatus.error-text")).to_be_visible()
        expect(page.locator("#aiDraft")).to_be_hidden()
        assert saved_plan(page) == before
    finally:
        control.write_text("normal", encoding="utf-8")


@pytest.mark.e2e
@pytest.mark.parametrize("stale_by", ["expiry", "budget_change"])
def test_stale_preview_preserves_user_data(page, e2e_server, stale_by):
    signup_and_build(page)
    before = saved_plan(page)
    page.locator("#generatePlan").click()
    expect(page.locator("#aiDraft")).to_be_visible()
    db_path, _ = e2e_server
    profile_id = before["profile"]["id"]
    if stale_by == "expiry":
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "UPDATE plan_drafts SET created_at=? WHERE profile_id=?",
                ("2000-01-01T00:00:00+00:00", profile_id),
            )
        error = "устарело"
    else:
        response = page.request.put(f"{BASE_URL}/api/profile/{profile_id}", data={
            "skin_types": ["normal"],
            "concerns": [],
            "budget_month": 15000,
        })
        assert response.ok
        before = saved_plan(page)
        assert before["budget"] == 15000
        error = "изменились"
    page.locator("#applyDraft").click()
    expect(page.locator("#plannerStatus.error-text")).to_contain_text(error)
    assert saved_plan(page) == before


@pytest.mark.e2e
def test_chat_enter_sends_once_and_keeps_history_on_model_error(page, e2e_server):
    signup_and_build(page)
    _, control = e2e_server
    page.goto(f"{BASE_URL}/chat.html")
    expect(page.locator("#chatStatus")).to_have_text("История сохраняется")
    page.locator("#chatInput").fill("Проверь порядок ухода")
    page.locator("#chatInput").press("Enter")
    expect(page.locator("#chatArea")).to_contain_text("Deterministic E2E answer")
    page.reload()
    expect(page.locator(".msg.me")).to_have_count(1)
    control.write_text("offline", encoding="utf-8")
    try:
        page.locator("#chatInput").fill("Повторная проверка")
        page.locator("#chatInput").press("Enter")
        expect(page.locator("#chatError")).to_have_text("Тестовая модель недоступна")
        expect(page.locator("#chatInput")).to_have_value("Повторная проверка")
        page.reload()
        expect(page.locator(".msg.me")).to_have_count(1)
    finally:
        control.write_text("normal", encoding="utf-8")
