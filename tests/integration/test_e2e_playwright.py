"""Browser tests against a running stack: every page opens, and the main actions work.

Skipped unless HIVERUNR_BASE_URL is set and Playwright is installed:

    pip install playwright && playwright install chromium
    HIVERUNR_BASE_URL=http://localhost pytest tests/integration/test_e2e_playwright.py -v

HIVERUNR_USER and HIVERUNR_PASS default to admin / adminadmin. The tests create
flows and delete them again, so use a test stack rather than a live install.

A new admin page needs an entry in PAGES; test_every_menu_page_is_covered fails without one.
"""
import hashlib
import hmac
import json
import os
import re
import uuid
from pathlib import Path

import pytest

pytest.importorskip("playwright", reason="run: pip install playwright && playwright install chromium")
from playwright.sync_api import expect, sync_playwright  # noqa: E402

BASE_URL = os.environ.get("HIVERUNR_BASE_URL", "").rstrip("/")
USERNAME = os.environ.get("HIVERUNR_USER", "admin")
PASSWORD = os.environ.get("HIVERUNR_PASS", "adminadmin")

pytestmark = pytest.mark.skipif(not BASE_URL, reason="HIVERUNR_BASE_URL not set")

# Menu path -> page heading
PAGES = {
    "/": "Dashboard",
    "/graphs": "Flows",
    "/templates": "Templates",
    "/metrics": "Metrics",
    "/scripts": "Scripts",
    "/credentials": "Credentials",
    "/schedules": "Schedules",
    "/logs": "Runs",
    "/users": "Users",
    "/audit": "Audit Log",
    "/settings": "Settings",
    "/workspaces": "Workspaces",
    "/system": "System",
}


# ── helpers ───────────────────────────────────────────────────────────────────

def crash_screen(page):
    """The ErrorBoundary fallback, which reads "<page> crashed"."""
    return page.get_by_text(re.compile(r" crashed$"))


def heading(page, path):
    return page.locator("h1", has_text=PAGES[path])


def sign_in(page, password=PASSWORD, username=USERNAME):
    page.goto("/login")
    page.fill("input[name=username]", username)
    page.fill("input[name=password]", password)
    page.click("button[type=submit]")


# ── fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


@pytest.fixture(scope="module")
def session(browser):
    """Cookies of a signed-in user. Signing in once stays clear of the login rate limit."""
    context = browser.new_context(base_url=BASE_URL)
    page = context.new_page()
    sign_in(page)
    expect(heading(page, "/")).to_be_visible()
    state = context.storage_state()
    context.close()
    return state


@pytest.fixture
def page(browser, session):
    """A signed-in page. The test fails if the page logs an error or a request to the API fails."""
    context = browser.new_context(base_url=BASE_URL, storage_state=session, viewport={"width": 1400, "height": 900})
    context.set_default_timeout(10_000)
    page = context.new_page()
    page.problems = []
    page.on("pageerror", lambda e: page.problems.append(f"uncaught: {e}"))
    page.on("console", lambda m: page.problems.append(f"console: {m.text}") if m.type == "error" else None)
    page.on("response", lambda r: page.problems.append(f"HTTP {r.status}: {r.url}") if r.status >= 400 else None)
    yield page
    problems = page.problems
    context.close()
    assert problems == []


@pytest.fixture
def make_flow(page):
    """Create flows through the API and delete them after the test."""
    ids = []

    def make(name, *nodes):
        data = {
            "nodes": [{"id": f"n{i}", "type": t, "position": {"x": 80 + 300 * i, "y": 120},
                       "data": {"type": t, "label": f"step {i}", "config": config}}
                      for i, (t, config) in enumerate(nodes)],
            "edges": [{"id": f"e{i}", "source": f"n{i}", "target": f"n{i + 1}"} for i in range(len(nodes) - 1)],
        }
        r = page.request.post("/api/graphs", data={"name": name, "description": "", "graph_data": data})
        assert r.ok, r.text()
        ids.append(r.json()["id"])
        return ids[-1]

    yield make
    for graph_id in ids:
        page.request.delete(f"/api/graphs/{graph_id}")


@pytest.fixture
def viewer(browser, page):
    """A page signed in as a viewer without access to any flow."""
    name = f"viewer-{uuid.uuid4().hex[:8]}"
    r = page.request.post("/api/users", data={"username": name, "email": f"{name}@ci.local",
                                              "password": "viewer-pass-1", "role": "viewer"})
    assert r.ok, r.text()
    context = browser.new_context(base_url=BASE_URL, viewport={"width": 1400, "height": 900})
    context.set_default_timeout(10_000)
    viewer = context.new_page()
    viewer.problems = []
    viewer.on("response", lambda r: viewer.problems.append(f"HTTP {r.status}: {r.url}") if r.status >= 400 else None)
    sign_in(viewer, "viewer-pass-1", name)
    expect(heading(viewer, "/")).to_be_visible()
    yield viewer
    problems = viewer.problems
    context.close()
    assert page.request.delete(f"/api/users/{r.json()['id']}").ok
    assert problems == []


# ── signing in ────────────────────────────────────────────────────────────────

def test_signed_out_user_is_sent_to_login(browser):
    page = browser.new_page(base_url=BASE_URL)
    page.goto("/graphs")
    expect(page).to_have_url(re.compile("/login"))
    page.close()


def test_wrong_password_shows_an_error(browser):
    page = browser.new_page(base_url=BASE_URL)
    sign_in(page, password="not-the-password")
    expect(page.locator(".auth-msg-error")).to_be_visible()
    expect(page).to_have_url(re.compile("/login"))
    page.close()


def test_sign_out(browser):
    # Uses its own session: signing out would end the shared one.
    page = browser.new_page(base_url=BASE_URL, viewport={"width": 1400, "height": 900})
    sign_in(page)
    page.get_by_role("button", name="Sign out").click()
    expect(page).to_have_url(re.compile("/login"))
    page.goto("/graphs")
    expect(page).to_have_url(re.compile("/login"))
    page.close()


# ── every page ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("path", PAGES)
def test_page_opens(page, make_flow, path):
    make_flow("e2e page flow", ("trigger.manual", {}))  # pages must also cope with data
    page.goto(path)
    expect(heading(page, path)).to_be_visible()
    # A page can still crash once its data arrives. The Dashboard refreshes itself, so it needs longer to go quiet.
    page.wait_for_load_state("networkidle", timeout=30_000)
    expect(crash_screen(page)).to_have_count(0)
    expect(heading(page, path)).to_be_visible()


def test_every_menu_page_is_covered(page):
    page.goto("/")
    links = page.locator("a.nav-item")
    expect(links.first).to_be_visible()
    assert sorted(a.get_attribute("href") for a in links.all()) == sorted(PAGES)


def test_menu_opens_each_page(page):
    page.goto("/")
    for path in PAGES:
        page.locator(f'a.nav-item[href="{path}"]').click()
        expect(heading(page, path)).to_be_visible()


def test_api_docs_open(page):
    page.goto("/docs")
    expect(page.get_by_role("heading", name="HiveRunr")).to_be_visible(timeout=15_000)
    expect(page.locator('.opblock-tag[data-tag="Flows"]')).to_be_visible()
    page.locator('.opblock-tag[data-tag="Templates"]').click()
    page.locator(".opblock-summary-path", has_text=re.compile("templates$")).click()
    page.get_by_role("button", name="Try it out").click()
    page.get_by_role("button", name="Execute").click()
    expect(page.locator(".live-responses-table .response-col_status").last).to_contain_text("200")
    page.goto("/redoc")
    expect(page).to_have_url(re.compile("/docs$"))


def test_dashboard_shows_the_workspace_beside_the_title(page):
    name = page.request.get("/api/workspaces/my/list").json()[0]["name"]
    page.set_viewport_size({"width": 1150, "height": 700})
    page.goto("/")
    chip = page.get_by_title(f"Workspace: {name}")
    expect(chip).to_contain_text(name)
    title, box = heading(page, "/").bounding_box(), chip.bounding_box()
    assert 0 <= box["x"] - (title["x"] + title["width"]) < 40


def test_crash_on_one_page_does_not_block_the_next(page):
    page.route(re.compile(r"/api/graphs\?"), lambda route: route.fulfill(json={"graphs": [None], "pagination": {"pages": 1}}))
    page.goto("/graphs")
    expect(crash_screen(page)).to_be_visible()
    page.locator('a.nav-item[href="/users"]').click()
    expect(heading(page, "/users")).to_be_visible()
    expect(crash_screen(page)).to_have_count(0)
    page.problems.clear()  # the crash was deliberate


# ── monitoring ────────────────────────────────────────────────────────────────

def test_dashboard_row_opens_the_details_of_a_run(page, make_flow):
    graph_id = make_flow("e2e details", ("trigger.manual", {}), ("action.log", {"message": "x"}))
    assert page.request.post(f"/api/graphs/{graph_id}/run", data={}).ok
    page.goto("/")
    row = page.locator("tr.expandable-row", has_text="e2e details").first
    expect(row).to_contain_text("succeeded", timeout=30_000)
    row.click()
    expect(page.locator(".trace-table")).to_contain_text("action.log")

    # The Runs page has the newest run open
    page.goto("/logs")
    expect(page.locator(".trace-table")).to_contain_text("action.log")
    assert page.title() == "Runs — HiveRunr"


def test_run_note_can_be_added_and_cleared(page, make_flow):
    graph_id = make_flow("e2e note", ("trigger.manual", {}))
    assert page.request.post(f"/api/graphs/{graph_id}/run", data={}).ok
    page.goto("/logs")
    page.get_by_role("button", name="Add note").first.click()
    page.get_by_placeholder("Add a note").fill("checked by hand")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_text("checked by hand").first).to_be_visible()
    page.get_by_role("button", name="Edit note").first.click()
    page.get_by_role("button", name="Clear").click()
    expect(page.get_by_text("checked by hand")).to_have_count(0)


def test_metrics_charts_can_be_read_with_the_keyboard(page):
    page.goto("/metrics")
    today = page.get_by_role("group", name="Runs per day").locator(".chart-col").last
    today.focus()
    expect(page.locator(".chart-tip")).to_contain_text("succeeded")
    page.get_by_text("Show as table").first.click()
    expect(page.get_by_role("cell", name=re.compile(r"\d")).first).to_be_visible()


# ── flows ─────────────────────────────────────────────────────────────────────

def test_flow_is_listed_and_found(page, make_flow):
    make_flow("e2e findable", ("trigger.manual", {}))

    page.goto("/graphs")
    expect(page.get_by_text("e2e findable")).to_be_visible()

    page.goto("/schedules")
    page.get_by_role("button", name="New schedule").click()
    page.get_by_placeholder("Search flows & scripts").fill("e2e find")
    expect(page.get_by_text("e2e findable")).to_be_visible()


def test_search_opens_the_matching_page(page):
    page.goto("/")
    expect(heading(page, "/")).to_be_visible()
    page.keyboard.press("Control+k")
    search = page.get_by_placeholder("Search flows, runs")
    search.fill("metrics")
    expect(page.locator("mark, [role=option], [role=dialog]").get_by_text("Metrics").first).to_be_visible()
    page.wait_for_timeout(500)  # results are debounced
    search.press("Enter")
    expect(heading(page, "/metrics")).to_be_visible()


# ── first steps ───────────────────────────────────────────────────────────────

def test_first_steps_are_ticked_and_can_be_hidden(browser, page, make_flow):
    """In a workspace of its own, as hiding the list lasts."""
    ws = page.request.post("/api/workspaces", data={"name": "e2e first steps"}).json()["id"]
    try:
        assert page.request.post(f"/api/workspaces/{ws}/switch").ok
        page.goto("/")
        steps = page.get_by_role("region", name="First steps")
        expect(steps).to_contain_text("0 of 4 done")
        expect(steps.get_by_role("link", name="See templates")).to_be_visible()   # no examples here
        make_flow("e2e first", ("trigger.manual", {}), ("action.log", {"message": "x"}))
        page.request.post("/api/credentials", data={"name": "e2e", "type": "generic", "secret": "x"})
        page.reload()
        expect(steps).to_contain_text("2 of 4 done")
        page.get_by_role("button", name="Run e2e first").click()
        expect(steps).to_contain_text("3 of 4 done", timeout=20000)   # without a reload
        steps.get_by_role("link", name="System").click()
        expect(heading(page, "/system")).to_be_visible()
        page.goto("/")
        steps.get_by_role("button", name="Hide").click()
        expect(steps).to_have_count(0)
        page.reload()
        expect(page.get_by_text("Recent runs")).to_be_visible()
        page.wait_for_load_state("networkidle")
        expect(steps).to_have_count(0)
    finally:
        first = page.request.get("/api/workspaces").json()
        main = next(w["id"] for w in first if w["slug"] == "default")
        page.request.post(f"/api/workspaces/{main}/switch")
        page.request.delete(f"/api/workspaces/{ws}")


# ── templates ─────────────────────────────────────────────────────────────────

def test_template_is_filled_in_and_then_switched_on(page):
    page.goto("/templates")
    page.locator("article", has_text="Daily Health Check").get_by_role("button", name="Use template").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Name of your flow").fill("e2e from template")
    dialog.get_by_label("Address to check").fill("https://example.org/health")
    expect(dialog).to_contain_text("stays switched off")
    dialog.get_by_role("button", name="Create flow").click()

    # It opens in the canvas, which lists what is missing
    expect(page).to_have_url(re.compile("/canvas#flow-"))
    banner = page.locator(".setup-banner")
    expect(banner).to_contain_text('credential "my-slack" does not exist')
    expect(banner).to_contain_text("Switched off")
    flow = next(g for g in page.request.get("/api/graphs").json()["graphs"] if g["name"] == "e2e from template")
    assert not flow["enabled"] and "https://example.org/health" in str(flow["graph_data"])
    cred = page.request.post("/api/credentials", data={"name": "my-slack", "type": "slack", "secret": "{}"}).json()
    try:
        page.evaluate("window.dispatchEvent(new Event('focus'))")   # back from another tab
        banner.get_by_role("button", name="Switch on").click()
        expect(banner).to_have_count(0)
        assert page.request.get(f"/api/graphs/{flow['id']}").json()["enabled"]
    finally:
        page.request.delete(f"/api/graphs/{flow['id']}")
        page.request.delete(f"/api/credentials/{cred['id']}")


def test_dialog_keeps_the_cursor_when_the_page_behind_it_refreshes(page):
    page.goto("/templates")
    page.locator("article", has_text="Daily Health Check").get_by_role("button", name="Use template").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Address to check").focus()
    page.locator("button[title*='theme'], button[aria-label*='theme']").first.dispatch_event("click")   # re-renders the page
    page.wait_for_timeout(200)
    page.keyboard.type("https://example.org")
    expect(dialog.get_by_label("Address to check")).to_have_value("https://example.org")


def test_canvas_offers_templates(page):
    page.goto("/canvas")
    page.get_by_role("button", name="Python Data Transform").click()
    page.get_by_role("dialog").get_by_role("button", name="Create flow").click()
    expect(page.locator(".react-flow__node").first).to_be_visible()
    expect(page.locator(".setup-banner")).to_have_count(0)   # works right away
    page.wait_for_url(re.compile("#flow-"))
    slug = page.url.split("#flow-")[1]
    page.request.delete(f"/api/graphs/{page.request.get(f'/api/graphs/by-slug/{slug}').json()['id']}")


def test_new_install_lists_the_example_flows(page):
    page.goto("/graphs")
    expect(page.get_by_text("Example Flows")).to_contain_text("(11)")
    expect(page.get_by_text("Scheduled Cron Flow")).to_be_visible()


def example(page, name):
    """The ID of an example flow."""
    return next(g["id"] for g in page.request.get("/api/graphs?page_size=100").json()["graphs"] if g["name"].endswith(name))


@pytest.mark.parametrize("name", ["Choose a Path", "Merge Two Results", "When a Step Fails", "Call Another Flow", "Add Tax", "Answer a Webhook"])
def test_example_runs_in_the_canvas(page, name):
    page.goto(f"/canvas#graph-{example(page, name)}")
    expect(page.locator(".setup-banner")).to_have_count(0)
    page.get_by_role("button", name="▶ Run").click()
    expect(page.get_by_text("Run succeeded ✓")).to_be_visible(timeout=20_000)


def test_webhook_example_answers_the_caller(page):
    token = page.request.get(f"/api/graphs/{example(page, 'Answer a Webhook')}").json()["webhook_token"]
    r = page.request.post(f"/webhook/{token}", data={"name": "Ann"})
    assert (r.status, r.json()) == (200, {"message": "Hello Ann!"})


@pytest.mark.parametrize("where, answer, logged", [
    ("canvas", "Approve", "Approved: here the newsletter would go out"),
    ("dashboard", "Reject", "Rejected: nothing was sent"),
])
def test_approval_example_waits_for_an_answer(page, where, answer, logged):
    graph_id = example(page, "Ask Before Going On")
    if where == "canvas":
        page.goto(f"/canvas#graph-{graph_id}")
        page.get_by_role("button", name="▶ Run").click()
    else:
        assert page.request.post(f"/api/graphs/{graph_id}/run", data={}).ok
        page.goto("/")
    box = page.get_by_role("status", name="Waiting for your answer")
    expect(box).to_contain_text("It goes to 120 readers.", timeout=20_000)
    box.get_by_role("button", name=answer).click()
    expect(box).to_have_count(0, timeout=10_000)
    for _ in range(40):
        run = page.request.get(f"/api/runs?flow_id={graph_id}").json()["runs"][0]
        if run["status"] not in ("queued", "running"):
            break
        page.wait_for_timeout(500)
    assert run["status"] == "succeeded"
    assert logged in [(t.get("output") or {}).get("logged") for t in run["traces"]]


def test_flow_list_copies_a_webhook_address_that_works(page, make_flow):
    graph_id = make_flow("e2e webhook address", ("trigger.manual", {}), ("action.log", {"message": "x"}))
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.goto("/graphs")
    row = page.locator(f"xpath=//a[@href='/canvas#graph-{graph_id}']/..")
    row.get_by_role("button", name="More actions").click()
    page.get_by_role("button", name="Copy URL").click()
    expect(page.get_by_text("Webhook URL copied")).to_be_visible()
    url = page.evaluate("navigator.clipboard.readText()")
    r = page.request.post(url, data={"test": True})
    assert r.ok and r.json()["graph"] == "e2e webhook address"


# ── schedules ─────────────────────────────────────────────────────────────────

def test_schedules_page_handles_canvas_and_own_schedules(page, make_flow):
    graph_id = make_flow("e2e scheduled", ("trigger.cron", {"cron": "0 0 1 1 *"}))
    flow = page.request.get(f"/api/graphs/{graph_id}").json()
    r = page.request.post("/api/schedules", data={"name": "e2e own", "graph_id": graph_id,
                                                  "workflow": "e2e scheduled", "cron": "0 5 1 1 *"})
    assert r.ok, r.text()
    page.goto("/schedules")
    canvas_row, own_row = page.locator("tr", has_text="step 0"), page.locator("tr", has_text="e2e own")
    expect(canvas_row.get_by_role("link", name="Open flow")).to_have_attribute("href", f"/canvas#graph-{graph_id}")

    # Saving the flow keeps the other schedule and the paused state
    canvas_row.get_by_role("button", name="Pause").click()
    expect(canvas_row).to_contain_text("paused")
    assert page.request.put(f"/api/graphs/{graph_id}", data={"graph_data": flow["graph_data"]}).ok
    page.reload()
    expect(canvas_row).to_contain_text("paused")

    own_row.get_by_role("button", name="Edit schedule").click()
    page.locator("form input[value='0 5 1 1 *']").fill("0 6 1 1 *")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(own_row).to_contain_text("0 6 1 1 *")
    own_row.get_by_role("button", name="Delete schedule").click()
    page.locator(".modal button", has_text="Delete").click()
    expect(own_row).to_have_count(0)
    expect(canvas_row).to_have_count(1)


def test_disabled_cron_step_has_no_schedule(page, make_flow):
    graph_id = make_flow("e2e cron off", ("trigger.cron", {"cron": "0 0 1 1 *"}), ("action.log", {"message": "x"}))

    def schedules():
        return [s for s in page.request.get("/api/schedules").json() if s["graph_id"] == graph_id]

    assert len(schedules()) == 1
    page.goto(f"/canvas#graph-{graph_id}")
    step = page.locator(".react-flow__node", has_text="step 0")
    for item, count in (("Disable", 0), ("Enable", 1)):
        step.click(button="right")
        page.get_by_text(item, exact=False).first.click()
        with page.expect_response(lambda r: r.request.method == "PUT" and r.url.endswith(f"/api/graphs/{graph_id}")):
            page.keyboard.press("Control+s")
        assert len(schedules()) == count


def test_imported_flow_starts_switched_off(page, tmp_path):
    cron = {"id": "a", "type": "trigger.cron", "position": {"x": 80, "y": 120},
            "data": {"type": "trigger.cron", "label": "Every minute", "config": {"cron": "* * * * *"}}}
    file, other = tmp_path / "e2e.flow.json", tmp_path / "other.json"
    file.write_text(json.dumps({"hiverunr_export": 1, "name": "e2e moved", "graph_data": {"nodes": [cron], "edges": []}}))
    other.write_text('{"name": "something else"}')
    page.goto("/canvas")
    page.locator("input[type=file]").set_input_files(other)
    expect(page.get_by_text("does not contain a flow")).to_be_visible()
    page.locator("input[type=file]").set_input_files(file)
    banner = page.locator(".setup-banner")
    expect(banner).to_contain_text("Switched off")
    flow = next(g for g in page.request.get("/api/graphs").json()["graphs"] if g["name"] == "e2e moved (imported)")
    try:
        assert not flow["enabled"]
        banner.get_by_role("button", name="Switch on").click()
        expect(banner).to_have_count(0)
        assert page.request.get(f"/api/graphs/{flow['id']}").json()["enabled"]
    finally:
        page.request.delete(f"/api/graphs/{flow['id']}")


# ── scripts ───────────────────────────────────────────────────────────────────

def test_script_can_be_edited_and_saved(page):
    page.goto("/scripts")
    editor = page.get_by_role("textbox", name="Script editor")
    item = page.locator(".script-item", has_text="e2e_script")
    page.get_by_placeholder("New script name").fill("e2e_script")
    page.get_by_role("button", name="+ Create").click()
    try:
        expect(editor).to_contain_text("# e2e_script.py")
        editor.press("Control+End")
        editor.press_sequentially("x = 41 + 1")

        # Switching the theme keeps unsaved text
        page.get_by_role("button", name=re.compile("^Switch to")).click()
        expect(editor).to_contain_text("x = 41 + 1")

        page.get_by_role("button", name="Save").click()
        expect(page.get_by_text("✓ Saved")).to_be_visible()
        assert page.request.get("/api/scripts/e2e_script").json()["content"] == "# e2e_script.py\nx = 41 + 1"

        # Clicking the open script again keeps it on screen, and it survives a reload
        item.click()
        expect(editor).to_contain_text("x = 41 + 1")
        page.reload()
        item.click()
        expect(editor).to_contain_text("x = 41 + 1")
    finally:
        page.request.delete("/api/scripts/e2e_script")


def test_invite_someone_new(browser, page, make_flow):
    """They make an account with the link, and see that flow and nothing else."""
    graph_id = make_flow("e2e invited", ("trigger.manual", {}))
    make_flow("e2e not invited", ("trigger.manual", {}))
    name = f"guest-{uuid.uuid4().hex[:8]}"
    r = page.request.post(f"/api/graphs/{graph_id}/invite", data={"email": f"{name}@ci.local", "role": "viewer"})
    assert r.ok, r.text()
    path = "/invite/accept?" + r.json()["invite_url"].split("?")[1]
    context = browser.new_context(base_url=BASE_URL)
    guest = context.new_page()
    guest.goto(path)
    expect(guest.get_by_text("You were given access to e2e invited as viewer")).to_be_visible()
    guest.get_by_label("Username").fill(name)
    guest.get_by_label("Password").fill("guest-pass-1")
    guest.get_by_role("button", name="Create account").click()
    # The canvas replaces #graph-<id> in its address, so look at the flow that is open
    expect(guest.get_by_placeholder("Flow name…")).to_have_value("e2e invited")
    assert "/canvas#" in guest.url
    assert [g["name"] for g in guest.request.get("/api/graphs").json()["graphs"]] == ["e2e invited"]
    assert [m["username"] for m in guest.request.get("/api/workspaces/1/members").json()] == [name]
    assert list(guest.request.get("/api/system/status").json()) == ["system"]
    guest.goto(path)
    expect(guest.get_by_text("This link is not valid, has expired or was used already")).to_be_visible()
    context.close()

    # The owner can manage the new account
    user_id = next(u["id"] for u in page.request.get("/api/users").json() if u["username"] == name)
    assert page.request.patch(f"/api/users/{user_id}/role", data={"role": "admin"}).ok
    assert page.request.post(f"/api/users/{user_id}/reset-password", data={"new_password": "other-pass-1"}).ok
    assert page.request.delete(f"/api/users/{user_id}").ok


def test_sign_up_is_closed_by_default(browser):
    page = browser.new_page(base_url=BASE_URL)
    page.goto("/signup")
    expect(page).to_have_url(re.compile("/login"))
    expect(page.get_by_role("button", name="Sign in")).to_be_visible()
    expect(page.get_by_role("link", name="Create one")).to_have_count(0)
    page.close()


def test_sign_in_only_leads_to_this_site(browser):
    context = browser.new_context(base_url=BASE_URL)
    page = context.new_page()
    page.goto("/login?next=https://example.com/")
    page.fill("input[name=username]", USERNAME)
    page.fill("input[name=password]", PASSWORD)
    page.click("button[type=submit]")
    expect(heading(page, "/")).to_be_visible()
    assert page.url.startswith(BASE_URL)
    context.close()


def test_plan_of_a_workspace(page):
    """The owner is a member, stays in their workspace when they add one, and decides what it may have."""
    main = page.request.get("/api/workspaces/my/list").json()[0]
    ws = None
    try:
        page.goto(f"{BASE_URL}/workspaces")
        expect(page.get_by_role("row", name=re.compile(rf"{USERNAME}.*\(you\)"))).to_be_visible()
        page.get_by_role("button", name="+ New Workspace").click()
        page.get_by_placeholder("e.g. Acme Corp").fill("Aa e2e plan")   # sorts before "Default"
        page.locator("#new-ws-plan").select_option("free")
        page.get_by_role("button", name="Create", exact=True).click()
        row = page.get_by_role("row", name=re.compile("Aa e2e plan"))
        expect(row).to_contain_text("Free")
        ws = next(w["id"] for w in page.request.get("/api/workspaces").json() if w["name"] == "Aa e2e plan")
        page.reload()
        expect(page.get_by_text(f"Current: {main['name']}")).to_be_visible()

        page.get_by_role("row", name=re.compile("Aa e2e plan")).get_by_role("button", name="Switch").click()
        expect(page.get_by_text("Current: Aa e2e plan")).to_be_visible()
        in_ws = {"headers": {"X-Workspace-Id": str(ws)}}
        flow = {"name": "e2e plan", "graph_data": {"nodes": [], "edges": []}}
        for _ in range(5):
            assert page.request.post("/api/graphs", data=flow, **in_ws).ok
        refused = page.request.post("/api/graphs", data=flow, **in_ws)
        assert refused.status == 403 and "allows 5 flows" in refused.json()["detail"]
        page.reload()
        expect(page.get_by_text("5 of 5")).to_be_visible()
        expect(page.get_by_text("Limit reached")).to_have_count(1)

        page.goto(f"{BASE_URL}/canvas")
        expect(page.get_by_title("Switch workspace").locator("option:checked")).to_contain_text("Aa e2e plan")
        page.goto(f"{BASE_URL}/workspaces")

        page.locator("#ws-plan").select_option("enterprise")
        expect(page.get_by_text("Limit reached")).to_have_count(0)
        assert page.request.post("/api/graphs", data=flow, **in_ws).ok
    finally:
        if ws:
            for g in page.request.get("/api/graphs", headers={"X-Workspace-Id": str(ws)}).json()["graphs"]:
                page.request.delete(f"/api/graphs/{g['id']}", headers={"X-Workspace-Id": str(ws)})
        page.request.post(f"/api/workspaces/{main['id']}/switch")
        if ws:
            page.request.delete(f"/api/workspaces/{ws}")


def test_viewer_does_not_see_scripts(page, viewer):
    menu = viewer.get_by_role("navigation")
    expect(menu.get_by_role("link", name="Schedules")).to_be_visible()
    for name in ("Scripts", "Users", "Audit Log", "Workspaces", "Settings", "System"):
        expect(menu.get_by_role("link", name=name)).to_have_count(0)
    viewer.goto("/scripts")
    expect(viewer.get_by_text("Only admins and owners can open scripts.")).to_be_visible()
    viewer.goto("/schedules")
    expect(heading(viewer, "/schedules")).to_be_visible()
    for path in ("/api/scripts", "/api/scripts/example", "/api/workflows"):
        assert viewer.request.get(path).status == 403
        assert page.request.get(path).ok


def test_script_run_has_a_readable_name_in_the_logs(page):
    r = page.request.post("/api/scripts", data={"name": "nightly_e2eReport", "content": "x = 1"})
    assert r.ok, r.text()
    try:
        r = page.request.post("/api/scripts/nightly_e2eReport/run", data={})
        assert r.ok, r.text()
        page.goto("/logs")
        search = page.get_by_placeholder("Search by flow, script or run ID")
        search.fill("nightly e2e report")  # the name as shown, not the file name
        search.press("Enter")
        expect(page.get_by_text("Nightly E2e Report", exact=True).first).to_be_visible()
        expect(page.get_by_title("nightly_e2eReport.py").first).to_have_text("script")
    finally:
        page.request.delete("/api/scripts/nightly_e2eReport")


# ── canvas ────────────────────────────────────────────────────────────────────

def test_canvas_shows_the_status_of_each_step(page, make_flow):
    graph_id = make_flow("e2e run", ("trigger.manual", {}), ("action.delay", {"seconds": 3}),
                         ("action.log", {"message": "x"}))
    page.goto(f"/canvas#graph-{graph_id}")
    expect(page.locator(".react-flow__node")).to_have_count(3)
    badges = page.locator(".node-status-badge")

    page.get_by_role("button", name="▶ Run").click()
    expect(badges).to_have_text([re.compile("✓"), "⟳", "…"])   # while the delay runs
    expect(badges).to_have_text([re.compile("✓")] * 3, timeout=30_000)

    # The run also shows up in the flow's history
    expect(page.locator("select option", has_text=re.compile(r"^#\d+ ✓"))).to_have_count(1)


def test_live_feed_includes_what_happened_before_connecting(page, make_flow):
    graph_id = make_flow("e2e feed", ("trigger.manual", {}), ("action.delay", {"seconds": 2}))
    task_id = page.request.post(f"/api/graphs/{graph_id}/run", data={}).json()["task_id"]
    page.wait_for_timeout(1000)   # the first step is done and the delay is running
    feed = page.request.get(f"/api/runs/{task_id}/stream").text()
    events = [json.loads(line[6:]) for line in feed.splitlines() if line.startswith("data: ")]
    assert [e["type"] for e in events if e["type"] != "log"] == [
        "node_start", "node_done", "node_start", "node_done", "run_done"]


def test_canvas_marks_the_failed_step(page, make_flow):
    graph_id = make_flow("e2e fail", ("trigger.manual", {}), ("action.does_not_exist", {}),
                         ("action.log", {"message": "x"}))
    page.goto(f"/canvas#graph-{graph_id}")
    expect(page.locator(".react-flow__node")).to_have_count(3)
    page.get_by_role("button", name="▶ Run").click()
    expect(page.locator(".node-status-badge")).to_have_text(
        [re.compile("✓"), re.compile("✗"), re.compile("not reached")], timeout=30_000)


def test_run_with_a_failed_step_shows_which_one(page, make_flow):
    name = f"e2e slack {uuid.uuid4().hex[:6]}"
    # Slack addresses must not be internal: the step reports that as an error in its output
    graph_id = make_flow(name, ("trigger.manual", {}), ("action.slack", {"webhook_url": "http://127.0.0.1/x", "message": "hi"}),
                         ("action.log", {"message": "x"}))
    task_id = page.request.post(f"/api/graphs/{graph_id}/run", data={}).json()["task_id"]
    for _ in range(60):
        run = page.request.get(f"/api/runs/by-task/{task_id}").json()
        if run["status"] not in ("queued", "running"):
            break
        page.wait_for_timeout(500)
    assert run["status"] == "failed"
    page.goto("/logs")
    page.get_by_text(name).first.click()
    details = page.locator("table").filter(has_text="step 1")
    expect(details.get_by_text("step 0")).to_be_visible()
    expect(details.get_by_text("Slack SSRF check failed").first).to_be_visible()
    expect(details.get_by_text("step 2")).to_have_count(0)


def test_loop_runs_each_step_once_per_item(page, make_flow):
    name = f"e2e loop {uuid.uuid4().hex[:6]}"
    graph_id = make_flow(name, ("action.transform", {"expression": "['a', 'b', 'c']"}), ("action.loop", {}),
                         ("action.log", {"message": "{{item}}"}), ("action.transform", {"expression": "input"}),
                         ("action.log", {"message": "third"}), ("action.aggregate", {}))
    graph = page.request.get(f"/api/graphs/{graph_id}").json()
    data = graph["graph_data"]
    data["edges"][1]["sourceHandle"] = "body"
    assert page.request.put(f"/api/graphs/{graph_id}", data={"graph_data": data}).ok
    page.goto(f"/canvas#graph-{graph_id}")
    expect(page.locator(".react-flow__node")).to_have_count(6)
    page.get_by_role("button", name="▶ Run").click()
    expect(page.locator(".node-status-badge")).to_have_text([re.compile("✓")] * 6, timeout=30_000)
    page.goto("/logs")
    page.get_by_text(name).first.click()
    expect(page.locator("table").get_by_text("×3")).to_have_count(3)


def test_placeholder_with_a_mistake_is_explained(page, make_flow):
    name = f"e2e mistake {uuid.uuid4().hex[:6]}"
    graph_id = make_flow(name, ("action.transform", {"expression": "{'name': 'Ann'}"}),
                         ("action.log", {"message": "{{input.name}}"}), ("action.log", {"message": "{{n0.nme}}"}))
    page.goto(f"/canvas#graph-{graph_id}")
    expect(page.locator(".react-flow__node")).to_have_count(3)
    page.get_by_role("button", name="▶ Run").click()
    expect(page.locator(".node-status-badge")).to_have_text([re.compile("✓"), re.compile("✓"), re.compile("✗")], timeout=30_000)
    page.goto("/logs")
    page.get_by_text(name).first.click()
    expect(page.locator("table").get_by_text('{{n0.nme}} cannot be filled in: "n0" has no "nme"; it has: name')).to_be_visible()
    # Testing one step uses its input for the step before it
    test = page.request.post(f"/api/graphs/{graph_id}/nodes/n1/test", data={"input": {"name": "Bob"}}).json()
    assert test["output"]["logged"] == "Bob"


def test_extract_to_subflow(page, make_flow):
    """The split-off steps run as a flow of their own, and the result stays the same."""
    name = f"e2e extract {uuid.uuid4().hex[:6]}"
    graph_id = make_flow(name, ("action.transform", {"expression": "{'name': 'Ann'}"}),
                         ("action.transform", {"expression": "{'text': 'Hi ' + input['name']}"}),
                         ("action.transform", {"expression": "{'text': '{{n0.name}}: ' + input['text']}"}),
                         ("action.log", {"message": "{{input.text}} / {{n1.text}}"}))
    page.goto(f"/canvas#graph-{graph_id}")
    nodes = page.locator(".react-flow__node")
    expect(nodes).to_have_count(4)

    def extract(*steps):
        first, last = (nodes.filter(has_text=step).bounding_box() for step in steps)
        page.mouse.move(first["x"] - 8, first["y"] - 30)
        page.mouse.down()
        page.mouse.move(last["x"] + last["width"] / 2, last["y"] + last["height"] + 30, steps=8)
        page.mouse.up()
        page.mouse.click(first["x"] + first["width"] / 2, first["y"] + first["height"] / 2, button="right")
        page.get_by_text(re.compile("Extract .* to subflow")).click()
        dialog = page.get_by_role("dialog", name="Extract to subflow")
        dialog.get_by_placeholder("New Subflow").fill(f"{name} sub")
        dialog.locator("button[type=submit]").click()

    extract("step 2", "step 3")
    expect(page.get_by_text('"step 2" uses the output of "step 0": select that step too')).to_be_visible()
    page.get_by_role("dialog", name="Extract to subflow").get_by_role("button", name="✕").click()
    expect(nodes).to_have_count(4)

    extract("step 1", "step 2")
    expect(nodes).to_have_count(3)
    expect(page.locator(".react-flow__edge")).to_have_count(2)
    page.get_by_role("button", name="💾 Save").click()
    page.get_by_role("button", name="▶ Run").click()
    expect(page.locator(".node-status-badge")).to_have_text([re.compile("✓")] * 3, timeout=30_000)
    flows = page.request.get("/api/graphs?page_size=100").json()["graphs"]
    sub = next(g for g in flows if g["name"] == f"{name} sub")
    try:
        assert [n["type"] for n in sub["graph_data"]["nodes"]] == ["trigger.manual", "action.transform", "action.transform"]
        run = next(r for r in page.request.get("/api/runs").json()["runs"] if r["graph_id"] == graph_id)
        logged = [t["output"]["logged"] for t in run["traces"] if t["type"] == "action.log"]
        assert logged == ["Ann: Hi Ann / Hi Ann"]
    finally:
        page.request.delete(f"/api/graphs/{sub['id']}")


def test_canvas_save_button_saves_changes(page, make_flow):
    graph_id = make_flow("e2e before", ("trigger.manual", {}))
    page.goto(f"/canvas#graph-{graph_id}")
    expect(page.locator(".react-flow__node")).to_have_count(1)
    page.locator("input[value='e2e before']").fill("e2e after")
    page.get_by_role("button", name="💾 Save").click()
    expect(page.get_by_text("Graph saved!")).to_be_visible()
    assert page.request.get(f"/api/graphs/{graph_id}").json()["name"] == "e2e after"


def saved_message(page, graph_id):
    return page.request.get(f"/api/graphs/{graph_id}").json()["graph_data"]["nodes"][1]["data"]["config"]["message"]


def test_autosave_keeps_everything_that_was_typed(page, make_flow):
    graph_id = make_flow("e2e autosave", ("trigger.manual", {}), ("action.log", {"message": ""}))
    page.clock.install()
    open_step(page, graph_id, "step 1")
    message = page.get_by_placeholder("{{input.value}}")
    message.press_sequentially("a")
    page.clock.run_for(20_000)
    message.press_sequentially("bc")
    page.clock.run_for(20_000)                       # 30 s after the first letter, but not after the last
    assert saved_message(page, graph_id) == ""
    page.clock.run_for(15_000)
    expect(page.get_by_text("Graph saved!")).to_be_visible()
    assert saved_message(page, graph_id) == "abc"


def test_run_uses_what_was_just_typed(page, make_flow):
    graph_id = make_flow("e2e unsaved", ("trigger.manual", {}), ("action.log", {"message": "old"}))
    open_step(page, graph_id, "step 1")
    page.get_by_placeholder("{{input.value}}").fill("new")
    page.get_by_role("button", name="✕").last.click()
    expect(page.get_by_role("button", name="💾 Save ●")).to_be_visible()
    page.get_by_role("button", name="▶ Run").click()
    expect(page.locator(".node-status-badge")).to_have_text([re.compile("✓")] * 2, timeout=30_000)
    assert saved_message(page, graph_id) == "new"
    run = page.request.get("/api/runs").json()["runs"][0]
    assert run["graph_id"] == graph_id and "new" in json.dumps(run["traces"])
    expect(page.get_by_role("button", name="💾 Save ●")).to_have_count(0)


def open_step(page, graph_id, label="step 0"):
    page.goto(f"/canvas#graph-{graph_id}")
    page.locator(".react-flow__node", has_text=label).click()


def test_webhook_flow_explains_its_first_run(page, make_flow):
    graph_id = make_flow("e2e webhook hint", ("trigger.webhook", {}), ("action.log", {"message": "x"}))
    open_step(page, graph_id)
    hint = page.get_by_role("note")
    expect(hint).to_contain_text("This flow has never run")

    # The address in the example works, and the hint is gone after that run
    path = re.search(r"/webhook/\w+", hint.inner_text())[0]
    assert page.request.post(path, data={"test": True}).ok
    counters = page.request.get("/api/settings/ratelimit").json()["counters"]
    assert path.split("/")[-1] in [c["token"] for c in counters]
    page.reload()
    with page.expect_response(re.compile(r"/api/runs\?flow_id=")):
        page.locator(".react-flow__node", has_text="step 0").click()
    expect(page.get_by_text("Webhook URL")).to_be_visible()
    expect(hint).to_have_count(0)


def test_webhook_secret_and_disabled_step(page, make_flow):
    graph_id = make_flow("e2e webhook secret", ("trigger.webhook", {"secret": "s3cret"}), ("action.log", {"message": "x"}))
    flow = page.request.get(f"/api/graphs/{graph_id}").json()
    path, body = f"/webhook/{flow['webhook_token']}", '{"test": true}'
    signature = "sha256=" + hmac.new(b"s3cret", body.encode(), hashlib.sha256).hexdigest()

    def call(signature=None):
        headers = {"Content-Type": "application/json", **({"X-Hub-Signature-256": signature} if signature else {})}
        return page.request.post(path, data=body, headers=headers).status

    assert [call(), call("sha256=wrong"), call(signature)] == [401, 401, 200]
    flow["graph_data"]["nodes"][0]["data"]["disabled"] = True
    assert page.request.put(f"/api/graphs/{graph_id}", data={"graph_data": flow["graph_data"]}).ok
    assert call(signature) == 403
    open_step(page, graph_id)
    expect(page.get_by_text("calls to this address are refused")).to_be_visible()


def test_webhook_gets_an_answer_made_with_the_data_steps(page, make_flow):
    def call(graph_id, data):
        token = page.request.get(f"/api/graphs/{graph_id}").json()["webhook_token"]
        r = page.request.post(f"/webhook/{token}", data=data)
        return r.status, r.json()

    graph_id = make_flow(
        "e2e webhook answer", ("trigger.webhook", {}),
        ("action.xml", {"content": "{{input.xml}}"}),
        ("action.group", {"field": "{{n1.data.orders.order}}", "by": "city", "totals": "price"}),
        ("action.sort", {"field": "items", "by": "totals.price", "order": "descending"}),
        ("action.webhook_response", {"status": "201", "body": '{"best": "{{n3.items[0].key}}", "sum": "{{n3.items[0].totals.price}}"}'}),
        ("action.delay", {"seconds": "2"}))
    orders = "".join(f"<order><city>{c}</city><price>{p}</price></order>" for c, p in (("Oslo", 9), ("Rome", 10), ("Oslo", 2.5)))
    assert call(graph_id, {"xml": f"<orders>{orders}</orders>"}) == (201, {"best": "Oslo", "sum": 11.5})
    status, answer = call(graph_id, {"xml": "<orders>"})
    assert status == 500 and answer["error"] == "The flow failed"


def test_copied_flow_starts_switched_off(page, make_flow):
    graph_id = make_flow("e2e original", ("trigger.cron", {"cron": "0 0 1 1 *"}), ("action.log", {"message": "x"}))

    def copies():
        return [g for g in page.request.get("/api/graphs?page_size=100").json()["graphs"]
                if g["name"].startswith("e2e original (copy")]

    try:
        page.goto("/graphs")
        row = page.locator(f"xpath=//a[@href='/canvas#graph-{graph_id}']/..")
        row.get_by_role("button", name="More actions").click()
        page.get_by_role("button", name="Duplicate").first.click()
        expect(page.get_by_text("It is switched off")).to_be_visible()
        page.goto("/canvas")
        page.get_by_role("button", name="Open").first.click()
        page.locator(".graph-row", has=page.get_by_text("e2e original", exact=True)).get_by_title("Duplicate").click()
        expect(page.get_by_text("It is switched off")).to_be_visible()
        made = copies()
        assert len(made) == 2 and not any(g["enabled"] for g in made)
        # Each has its own schedule, which works once the copy is switched on
        scheduled = [s["graph_id"] for s in page.request.get("/api/schedules").json()]
        assert all(g["id"] in scheduled for g in made)
        assert page.request.get(f"/api/graphs/{graph_id}").json()["enabled"]
    finally:
        for g in copies():
            page.request.delete(f"/api/graphs/{g['id']}")


def test_cron_flow_explains_its_first_run(page, make_flow):
    graph_id = make_flow("e2e cron hint", ("trigger.cron", {"cron": "0 0 1 1 *"}), ("action.log", {"message": "x"}))
    open_step(page, graph_id)
    expect(page.get_by_role("note")).to_contain_text("next scheduled time")


def test_step_help(page, make_flow):
    """The step editor explains the step and the chosen operation, and remembers that it was closed."""
    graph_id = make_flow("e2e help", ("trigger.manual", {}), ("action.redis", {"operation": "ttl"}))
    open_step(page, graph_id, "step 1")
    help_ = page.locator("details.step-help")
    expect(help_).to_contain_text("how many seconds a key has left")
    expect(help_).to_contain_text(".ttl}}")
    page.locator("select").filter(has_text="hgetall").select_option("hgetall")
    expect(help_).to_contain_text("Reads a whole hash")
    expect(help_).not_to_contain_text("how many seconds")
    help_.get_by_text("About this step").click()
    expect(help_.get_by_role("link", name="Credentials")).to_be_hidden()
    page.reload()
    open_step(page, graph_id, "step 1")
    expect(help_).to_be_visible()
    expect(help_.get_by_role("link", name="Credentials")).to_be_hidden()


def test_switch_paths(page, make_flow):
    """Each case has a path of its own: connect them, run, rename a case, and take one away."""
    cases = [{"match": "a", "label": "Apple"}, {"match": 3}]
    graph_id = make_flow("e2e switch", ("trigger.manual", {}),
                         ("action.switch", {"value": "3", "cases": json.dumps(cases)}),
                         ("action.log", {"message": "x"}), ("action.log", {"message": "y"}))
    flow = page.request.get(f"/api/graphs/{graph_id}").json()["graph_data"]
    flow["edges"] = flow["edges"][:1]
    for n, y in zip(flow["nodes"], (120, 120, 60, 260)):
        n["position"] = {"x": 60 + 240 * min(int(n["id"][1]), 2), "y": y}
    assert page.request.put(f"/api/graphs/{graph_id}", data={"graph_data": flow}).ok

    page.goto(f"/canvas#graph-{graph_id}")
    paths = page.locator(".switch-paths > div")
    expect(paths).to_have_text(["Apple", "3", "no match"])
    for name, target in (("Apple", "n2"), ("3", "n3")):
        paths.filter(has_text=name).locator(".react-flow__handle").drag_to(
            page.locator(f'.react-flow__node[data-id="{target}"] .react-flow__handle-left'))
    expect(page.locator(".react-flow__edge")).to_have_count(3)
    page.get_by_role("button", name="Save").first.click()
    expect(page.get_by_text("Unsaved")).to_have_count(0)

    def handles():
        edges = page.request.get(f"/api/graphs/{graph_id}").json()["graph_data"]["edges"]
        return {e["target"]: e["sourceHandle"] for e in edges if e["source"] == "n1"}
    assert handles() == {"n2": "case:Apple", "n3": "case:3"}

    page.get_by_role("button", name="Run", exact=False).filter(has_text="▶ Run").first.click()
    status = page.locator('.react-flow__node[data-id="n3"] .node-status-badge')
    expect(status).to_contain_text("✓", timeout=20000)
    expect(page.locator('.react-flow__node[data-id="n2"] .node-status-badge')).to_contain_text("skip")

    page.locator('.react-flow__node[data-id="n1"]').click(position={"x": 40, "y": 15})
    field = page.locator("textarea").filter(has_text="Apple")
    field.press("Home")
    text = field.input_value()
    field.evaluate("(e, i) => e.setSelectionRange(i, i)", text.index("Apple") + 5)
    page.keyboard.type("s!")                      # letter by letter: the connection keeps up
    page.keyboard.press("Escape")
    expect(paths).to_have_text(["Apples!", "3", "no match"])
    expect(page.locator(".react-flow__edge")).to_have_count(3)
    page.locator('.react-flow__node[data-id="n1"]').click(position={"x": 40, "y": 15})
    page.locator("textarea").filter(has_text="Apples!").fill('[{"match": 3}]')
    page.keyboard.press("Escape")
    expect(paths).to_have_text(["3", "no match", "Apples!"])
    expect(page.locator(".switch-paths .lost")).to_have_text("Apples!")
    expect(page.locator(".react-flow__edge")).to_have_count(3)


def test_failed_condition_follows_false(page, make_flow):
    """With On failure set to continue; run by the real worker."""
    graph_id = make_flow("e2e condition", ("trigger.manual", {}), ("action.condition", {"expression": "input['n'] > 1"}),
                         ("action.log", {"message": "x"}), ("action.log", {"message": "y"}))
    flow = page.request.get(f"/api/graphs/{graph_id}").json()["graph_data"]
    flow["nodes"][1]["data"]["fail_mode"] = "continue"
    flow["edges"] = [{"id": "a", "source": "n0", "target": "n1"},
                     {"id": "b", "source": "n1", "target": "n2", "sourceHandle": "true"},
                     {"id": "c", "source": "n1", "target": "n3", "sourceHandle": "false"}]
    assert page.request.put(f"/api/graphs/{graph_id}", data={"graph_data": flow}).ok
    page.goto(f"/canvas#graph-{graph_id}")
    page.get_by_role("button", name="Run", exact=False).filter(has_text="▶ Run").first.click()

    def badge(node):
        return page.locator(f'.react-flow__node[data-id="{node}"] .node-status-badge')
    expect(badge("n3")).to_contain_text("✓", timeout=20000)
    expect(badge("n1")).to_contain_text("err")
    expect(badge("n2")).to_contain_text("skip")


def test_timeline(page, make_flow):
    """The Runs page shows when each step ran, and the canvas how long it took compared with the slowest."""
    graph_id = make_flow("e2e timeline", ("trigger.manual", {}), ("action.delay", {"seconds": "0.5"}),
                         ("action.delay", {"seconds": "1"}))
    page.goto(f"/canvas#graph-{graph_id}")
    page.get_by_role("button", name="Run", exact=False).filter(has_text="▶ Run").first.click()
    bars = page.locator(".node-time > div")
    expect(bars).to_have_count(3, timeout=20000)
    trigger, half, slowest = [bars.nth(i).bounding_box()["width"] for i in range(3)]
    assert trigger < half * 0.2 and 0.4 < half / slowest < 0.6

    page.goto("/logs")
    tracks = page.locator(".time-track")
    expect(tracks).to_have_count(3)
    expect(tracks.nth(2)).to_have_attribute("aria-label", re.compile(r"^Started after \d+ms, took 1\.0s$"))
    _, first, second = [tracks.nth(i).locator(".time-bar").bounding_box() for i in range(3)]
    assert abs(first["x"] + first["width"] - second["x"]) < 5      # one after the other
    assert 0.4 < first["width"] / second["width"] < 0.6


def test_every_step_has_help(page, make_flow):
    types = json.loads((Path(__file__).parents[2] / "frontend/src/pages/canvas/stepHelp.json").read_text())
    types = [t for t in types if t != "note"]
    graph_id = make_flow("e2e all help", *((t, {}) for t in types))
    page.goto(f"/canvas#graph-{graph_id}")
    expect(page.locator(".react-flow__node")).to_have_count(len(types))
    for i, ntype in enumerate(types):
        page.locator(f'.react-flow__node[data-id="n{i}"]').dispatch_event("click")
        text = page.locator("details.step-help").inner_text()
        assert len(text) > 40 and "undefined" not in text and "**" not in text and "`" not in text, ntype
        page.keyboard.press("Escape")


def test_credential_test_button(page):
    """The Test button says whether a credential works, or that it cannot tell."""
    cases = {"e2e-key": ("api_key", '{"key": "k"}', "does not say which service"),
             "e2e-db": ("postgres", '{"host": "127.0.0.1", "database": "d"}', "private network")}
    made = [page.request.post("/api/credentials", data={"name": n, "type": t, "secret": s}).json() for n, (t, s, _) in cases.items()]
    try:
        page.goto("/credentials")
        for name, (_, _, message) in cases.items():
            row = page.get_by_role("row").filter(has=page.get_by_text(name, exact=True))
            row.get_by_role("button", name="Test").click()
            expect(row.get_by_role("status")).to_contain_text(message)
    finally:
        for cred in made:
            page.request.delete(f"/api/credentials/{cred['id']}")
