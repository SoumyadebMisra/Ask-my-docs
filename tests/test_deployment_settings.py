from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from askmydocs.service.api import create_app
from askmydocs.settings import workspace_origin


class DeploymentSettingsTests(TestCase):
    def test_prefers_explicit_origin_and_uses_render_origin_as_fallback(self):
        with patch.dict("os.environ", {"WORKSPACE_ORIGIN": "", "RENDER_EXTERNAL_URL": "https://test.onrender.com/"}):
            self.assertEqual(workspace_origin(), "https://test.onrender.com")
            self.assertEqual(workspace_origin("https://docs.example"), "https://docs.example")
        with self.assertRaisesRegex(ValueError, "WORKSPACE_ORIGIN"):
            workspace_origin("https://docs.example/workspace")

    def test_hosted_guest_cookie_and_origin_check(self):
        origin = "https://test.onrender.com"
        with TestClient(create_app(origin=origin, oidc=False), base_url=origin) as client:
            self.assertEqual(client.post("/api/session/guest", headers={"Origin": "https://other.example"}).status_code, 403)
            response = client.post("/api/session/guest", headers={"Origin": origin})
            self.assertEqual(response.status_code, 200)
            cookie = response.headers["set-cookie"].lower()
            self.assertIn("secure", cookie)
            self.assertIn("httponly", cookie)
            self.assertEqual(client.get("/api/session").json()["actor"]["name"], "Guest")

    def test_auth0_uses_the_hosted_callback_and_server_environment(self):
        origin = "https://test.onrender.com"
        values = {
            "AUTH0_DOMAIN": "tenant.auth0.com",
            "AUTH0_CLIENT_ID": "test-client",
            "AUTH0_CLIENT_SECRET": "test-secret",
            "WORKSPACE_OIDC_SECRET": "test-state-secret",
        }
        with patch.dict("os.environ", values), patch(
            "authlib.integrations.starlette_client.StarletteOAuth2App.load_server_metadata",
            return_value={"authorization_endpoint": "https://tenant.auth0.com/authorize"},
        ):
            with TestClient(create_app(origin=origin), base_url=origin) as client:
                response = client.get("/auth/login?signup=true", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlsplit(response.headers["location"]).query)
        self.assertEqual(query["redirect_uri"], [origin + "/auth/callback"])
        self.assertEqual(query["screen_hint"], ["signup"])
        self.assertIn("state", query)
        self.assertIn("code_challenge", query)
        self.assertNotIn("test-secret", response.headers["location"])

    def test_partial_auth_settings_fail_at_startup(self):
        with patch.dict("os.environ", {"AUTH0_DOMAIN": "tenant.auth0.com", "AUTH0_CLIENT_ID": "", "AUTH0_CLIENT_SECRET": ""}):
            with self.assertRaisesRegex(ValueError, "Set AUTH0_DOMAIN"):
                create_app()
