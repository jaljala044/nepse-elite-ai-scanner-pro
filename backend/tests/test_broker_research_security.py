import unittest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.broker_research_security import BrokerResearchSecurity
import os

class SecurityTests(unittest.TestCase):
    def setUp(self):
        app=FastAPI()
        @app.post("/v1/research/broker-context")
        def echo(body:dict): return body
        @app.post("/v1/research/horizon-screen")
        def horizon_echo(body:dict): return body
        app.add_middleware(BrokerResearchSecurity)
        self.client=TestClient(app)
        self.path="/v1/research/broker-context"
        self.auth={"Authorization":"Bearer test-only-secret"}
    def test_missing_configuration(self):
        with patch.dict(os.environ,{"NEPSE_BROKER_RESEARCH_TOKEN":""}):
            response=self.client.post(self.path,json={})
            self.assertEqual(response.status_code,503)
            self.assertEqual(response.headers.get("cache-control"),"private, no-store, max-age=0")
            self.assertEqual(response.headers.get("pragma"),"no-cache")
    def test_authentication_and_replay(self):
        with patch.dict(os.environ,{"NEPSE_BROKER_RESEARCH_TOKEN":"test-only-secret"}):
            unauthorized=self.client.post(self.path,json={})
            self.assertEqual(unauthorized.status_code,401)
            self.assertEqual(unauthorized.headers.get("cache-control"),"private, no-store, max-age=0")
            self.assertEqual(unauthorized.headers.get("pragma"),"no-cache")
            self.assertEqual(unauthorized.headers.get("www-authenticate"),"Bearer")
            r=self.client.post(self.path,json={"value":123},headers=self.auth)
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json(),{"value":123})
            self.assertEqual(r.headers.get("cache-control"),"private, no-store, max-age=0")
            self.assertEqual(r.headers.get("pragma"),"no-cache")
    def test_size_and_rate_limit(self):
        with patch.dict(os.environ,{"NEPSE_BROKER_RESEARCH_TOKEN":"test-only-secret"}),patch("app.broker_research_security.MAX_BYTES",64),patch("app.broker_research_security.LIMIT",2):
            oversized=self.client.post(self.path,content=b"x"*65,headers=self.auth)
            self.assertEqual(oversized.status_code,413)
            self.assertEqual(oversized.headers.get("cache-control"),"private, no-store, max-age=0")
            success=self.client.post(self.path,json={},headers=self.auth)
            self.assertEqual(success.status_code,200)
            self.assertEqual(success.headers.get("pragma"),"no-cache")
            limited=self.client.post(self.path,json={},headers=self.auth)
            self.assertEqual(limited.status_code,429)
            self.assertEqual(limited.headers.get("cache-control"),"private, no-store, max-age=0")
            self.assertEqual(limited.headers.get("retry-after"),"60")

    def test_horizon_and_broker_routes_have_independent_rate_budgets(self):
        with patch.dict(os.environ, {"NEPSE_BROKER_RESEARCH_TOKEN": "test-only-secret"}):
            with patch("app.broker_research_security.LIMIT", 1):
                horizon = self.client.post(
                    "/v1/research/horizon-screen", json={}, headers=self.auth
                )
                broker = self.client.post(
                    "/v1/research/broker-context", json={}, headers=self.auth
                )
                broker_limited = self.client.post(
                    "/v1/research/broker-context", json={}, headers=self.auth
                )
                self.assertEqual(horizon.status_code, 200)
                self.assertEqual(broker.status_code, 200)
                self.assertEqual(broker_limited.status_code, 429)

    def test_shared_rate_ceiling_spans_research_routes(self):
        with patch.dict(os.environ, {"NEPSE_BROKER_RESEARCH_TOKEN": "test-only-secret"}), \
             patch("app.broker_research_security.LIMIT", 10), \
             patch("app.broker_research_security.GLOBAL_LIMIT", 2):
            first = self.client.post(
                "/v1/research/horizon-screen", json={}, headers=self.auth
            )
            second = self.client.post(
                "/v1/research/broker-context", json={}, headers=self.auth
            )
            third = self.client.post(
                "/v1/research/broker-context", json={}, headers=self.auth
            )
            self.assertEqual(first.status_code, 200)
            self.assertEqual(second.status_code, 200)
            self.assertEqual(third.status_code, 429)
            self.assertEqual(third.headers.get("retry-after"), "60")

    def test_horizon_screen_uses_preparse_body_limit_and_request_budget(self):
        with patch.dict(os.environ, {"NEPSE_BROKER_RESEARCH_TOKEN": "test-only-secret"}), \
             patch("app.broker_research_security.MAX_BYTES", 64):
            self.path = "/v1/research/horizon-screen"
            oversized = self.client.post(self.path, content=b"x" * 65, headers=self.auth)
            self.assertEqual(oversized.status_code, 413)
            self.assertEqual(oversized.headers.get("cache-control"),
                             "private, no-store, max-age=0")
            success = self.client.post(self.path, json={"symbol": "NABIL"},
                                       headers=self.auth)
            self.assertEqual(success.status_code, 200)
            self.assertEqual(success.json(), {"symbol": "NABIL"})
            self.assertEqual(success.headers.get("pragma"), "no-cache")
