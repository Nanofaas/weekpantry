import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import register


class RegisterTest(unittest.TestCase):
    def register(self, *, drift=False, status=200):
        specs = json.loads(Path(register.__file__).with_name("function-specs.json").read_text())
        self.writes = []

        def platform(request):
            name = request.url.path.rsplit("/", 1)[-1]
            if request.method == "GET":
                live = next(s.copy() for s in specs if s["name"] == name)
                live.update(image="test/function:1", effectiveExecutionMode="DEPLOYMENT",
                            deploymentBackend="k8s")
                if drift:
                    live["queueSize"] = 1
                return httpx.Response(200, json=live)
            self.writes.append((request.method, name, json.loads(request.content)))
            return httpx.Response(status, json={"effectiveExecutionMode": "DEPLOYMENT", "deploymentBackend": "k8s"})

        client = httpx.Client(base_url="http://platform", transport=httpx.MockTransport(platform))
        with patch.dict(os.environ, FUNCTION_IMAGE="test/function:2", APP_PASSWORD="test-password"), \
             patch.object(register.httpx, "Client", return_value=client):
            register.register_functions()

    def test_updates_both_managed_functions_without_deletion(self):
        self.register()
        self.assertEqual([method for method, _, _ in self.writes], ["PATCH", "PATCH"])
        for _, name, body in self.writes:
            self.assertEqual(body["image"], "test/function:2")
            self.assertNotIn("queueSize", body)
            if name == "weekpantry-api":
                self.assertEqual(body["env"]["PGPASSWORD"], "test-password")

    def test_refuses_immutable_drift(self):
        with self.assertRaisesRegex(RuntimeError, "immutable"):
            self.register(drift=True)
        self.assertEqual(self.writes, [])

    def test_never_deletes_when_a_rollout_fails(self):
        with self.assertRaisesRegex(RuntimeError, "HTTP 409"):
            self.register(status=409)
        self.assertEqual([method for method, _, _ in self.writes], ["PATCH"])


if __name__ == "__main__":
    unittest.main()
