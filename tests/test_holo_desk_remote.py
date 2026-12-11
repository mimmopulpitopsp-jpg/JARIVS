import unittest

from dashboard.server import DashboardServer


class HoloDeskRemoteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dashboard = DashboardServer()
        routes = self.dashboard.app.routes
        self.desk_page = next(
            route.endpoint for route in routes
            if getattr(route, "path", None) == "/holo/desk"
        )
        self.asset = next(
            route.endpoint for route in routes
            if getattr(route, "path", None) == "/holo/{name}"
        )

    async def test_remote_desk_uses_shared_svg_icons_and_mobile_dock(self):
        page = await self.desk_page()
        icons = await self.asset("icons.js")
        html = page.body.decode("utf-8")

        self.assertIn("get('remote')==='1'", html)
        self.assertIn("repeat(8,minmax(0,1fr))", html)
        self.assertIn("const dockApps=Object.keys(apps)", html)
        self.assertEqual(icons.media_type, "text/javascript")
        self.assertIn("export function holoIcon", icons.body.decode("utf-8"))
