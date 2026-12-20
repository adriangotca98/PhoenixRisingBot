import os
import unittest

from settings import Settings


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.original = {
            key: os.environ.get(key)
            for key in ("MONGO_URI", "MONGO_USERNAME", "MONGO_PASSWORD", "DISCORD_BOT_TOKEN")
        }

    def tearDown(self):
        for key, value in self.original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_environment_mongo_uri_takes_precedence(self):
        os.environ["MONGO_URI"] = "mongodb://localhost/test"
        settings = Settings.from_environment()
        self.assertEqual("mongodb://localhost/test", settings.mongo_connection_uri())

    def test_environment_credentials_build_mongo_uri(self):
        os.environ.pop("MONGO_URI", None)
        os.environ["MONGO_USERNAME"] = "test-user"
        os.environ["MONGO_PASSWORD"] = "test-password"
        settings = Settings.from_environment()
        self.assertIn("test-user:test-password", settings.mongo_connection_uri())

    def test_missing_configuration_has_clear_error(self):
        for key in ("MONGO_URI", "MONGO_USERNAME", "MONGO_PASSWORD"):
            os.environ.pop(key, None)
        settings = Settings.from_environment()
        with self.assertRaisesRegex(RuntimeError, "MongoDB configuration missing"):
            settings.mongo_connection_uri()


if __name__ == "__main__":
    unittest.main()
