"""Admin shell controls remain present and point at the correct panel targets."""
import re


def _admin_csrf(client):
    login_page = client.get("/admin/login")
    csrf = re.search(r'name="_csrf" value="([^"]+)"', login_page.text)
    assert csrf
    login = client.post(
        "/admin/login",
        data={
            "phone": "9000000001",
            "password": "Admin@12345",
            "_csrf": csrf.group(1),
        },
        follow_redirects=False,
    )
    assert login.status_code == 302


def test_patient_add_button_targets_existing_collapsible_form(client):
    _admin_csrf(client)
    page = client.get("/admin/patients")
    assert page.status_code == 200
    assert 'data-panel-toggle="create-record"' in page.text
    assert 'id="create-record"' in page.text
    assert 'aria-controls="create-record"' in page.text
    assert "/static/admin.js?v=admin-ui-20261215" in page.text


def test_sidebar_controls_include_desktop_and_responsive_accessibility(client):
    _admin_csrf(client)
    page = client.get("/admin/")
    assert page.status_code == 200
    assert 'data-rail-toggle' in page.text
    assert 'aria-pressed="false"' in page.text
    assert 'data-nav-toggle' in page.text
    assert 'aria-controls="main-navigation"' in page.text
    assert 'id="main-navigation"' in page.text
    assert "/static/css/layout.css?v=admin-nav-20261215" in page.text


def test_admin_interaction_script_serves_panel_and_navigation_handlers(client):
    response = client.get("/static/admin.js?v=admin-ui-20261215")
    assert response.status_code == 200
    assert "data-panel-toggle" in response.text
    assert "data-nav-toggle" in response.text
    assert "aria-expanded" in response.text
