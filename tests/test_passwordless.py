"""Run: python -m unittest discover -s tests -p test_passwordless.py"""
import unittest
from unittest.mock import patch

import app as web


class PasswordlessTest(unittest.TestCase):
    def test_private_access_and_login_fallback(self):
        with patch.object(web, 'init_services', return_value=True), patch.object(web, 'start_background_thread'):
            for disabled in (True, False):
                with self.subTest(disabled=disabled), patch.dict(web.app.config, LOGIN_DISABLED=disabled, TESTING=True):
                    client = web.app.test_client()
                    response = client.get('/status')
                    if disabled:
                        self.assertEqual(response.status_code, 200)
                        self.assertNotIn(b'href="/logout"', response.data)
                        self.assertNotIn(b'href="/change-password"', response.data)
                        self.assertIn(b'navbar-brand', response.data)
                        for route in ('/login', '/logout', '/change-password'):
                            for method in ('get', 'post') if route != '/logout' else ('get',):
                                response = getattr(client, method)(route)
                                self.assertEqual(response.status_code, 302)
                                self.assertEqual(response.headers['Location'], '/saved')
                        with client.session_transaction() as session:
                            self.assertTrue(session['logged_in'])
                    else:
                        self.assertEqual(response.status_code, 302)
                        self.assertTrue(response.headers['Location'].startswith('/login?'))
                        self.assertIn(b'name="password"', client.get('/login').data)


if __name__ == '__main__':
    unittest.main()
