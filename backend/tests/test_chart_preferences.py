import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app.chart_preferences import PERIODS, COLORS, VISIBILITY

URL = "/v1/account/chart-preferences"
SECRET = "test-chart-secret-" + "x" * 40

def settings():
    p = dict.fromkeys(PERIODS, 14)
    p["macd-fast"], p["macd-slow"] = 12, 26
    return dict(version=1, periods=p, colors=dict.fromkeys(COLORS,"#abcdef"),
        visibility=dict.fromkeys(VISIBILITY,True), bandMultiplier=2,
        rsiSmoothing="SMMA", psarStep=.02, psarMax=.2, lineWidth=1.7,
        lineStyle="solid", lineOpacity=1, panelHeight=125)

class ChartPreferencesTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env=patch.dict(os.environ,{"NEPSE_PRIVATE_DB":self.tmp.name+"/accounts.sqlite3","NEPSE_PROXY_SECRET":SECRET})
        env.start()
        self.addCleanup(env.stop)
        self.client=TestClient(app)
        self.addCleanup(self.client.close)

    def headers(self, owner="alice"):
        return {"x-nepse-proxy-secret":SECRET,"x-nepse-subject":owner}

    def get(self, owner="alice"):
        r=self.client.get(URL,headers=self.headers(owner))
        self.assertEqual(r.status_code,200,r.text)
        self.assertIn("no-store",r.headers["cache-control"])
        return r.json()

    def payload(self, snapshot):
        return dict(account_scope=snapshot["account_scope"],revision=snapshot["revision"],settings=settings(),layouts=[])

    def test_authentication_and_account_scope(self):
        r=self.client.get(URL)
        self.assertEqual(r.status_code,401)
        self.assertIn("no-store",r.headers["cache-control"])
        a,b=self.get(),self.get("bob")
        self.assertNotEqual(a["account_scope"],b["account_scope"])
        self.assertEqual(self.client.put(URL,headers=self.headers("bob"),json=self.payload(a)).status_code,409)
        self.assertIsNone(self.get("bob")["settings"])

    def test_persistence_conflict_delete_and_recreation(self):
        a=self.get()
        body=self.payload(a)
        first=self.client.put(URL,headers=self.headers(),json=body)
        self.assertEqual(first.status_code,200,first.text)
        self.assertEqual(self.get(),first.json())
        self.assertEqual(self.client.put(URL,headers=self.headers(),json=body).status_code,409)
        self.assertIsNone(self.get("bob")["settings"])
        revision=first.json()["revision"]
        d={"account_scope":a["account_scope"],"revision":revision}
        self.assertEqual(self.client.request("DELETE",URL,headers=self.headers(),json=d).status_code,200)
        self.assertIsNone(self.get()["settings"])
        new=self.client.put(URL,headers=self.headers(),json=self.payload(self.get()))
        self.assertEqual(new.status_code,200,new.text)
        self.assertNotEqual(new.json()["revision"],revision)
        self.assertEqual(self.client.request("DELETE",URL,headers=self.headers(),json=d).status_code,409)

    def test_concurrent_writes(self):
        body=self.payload(self.get())
        def put(_):
            with TestClient(app) as client:
                return client.put(URL,headers=self.headers(),json=body).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(put,range(2))),[200,409])

    def test_invalid_fields_and_cross_origin(self):
        body=self.payload(self.get())
        body["settings"]["periods"]["rsi"]=True
        self.assertEqual(self.client.put(URL,headers=self.headers(),json=body).status_code,422)
        body=self.payload(self.get())
        self.assertEqual(self.client.put(URL,headers={**self.headers(),"sec-fetch-site":"cross-site"},json=body).status_code,403)
        body["owner"]="bob"
        self.assertEqual(self.client.put(URL,headers=self.headers(),json=body).status_code,422)
        self.assertIsNone(self.get()["settings"])

    def test_saved_layout_roundtrip(self):
        body=self.payload(self.get())
        s=body["settings"]
        layout=dict(version=1,frame="weekly",count=80,periods=s["periods"],colors=s["colors"],
            checks={k.removeprefix("chart-"):v for k,v in s["visibility"].items()},smoothing="SMMA",
            multiplier=2,step=.02,max=.2,width=1.7,opacity=1,height=125,style="solid")
        body["layouts"]=[dict(id="layout-1",name="Swing",layout=layout)]
        r=self.client.put(URL,headers=self.headers(),json=body)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.get()["layouts"],body["layouts"])
        body["revision"]=r.json()["revision"]
        body["layouts"]*=2
        self.assertEqual(self.client.put(URL,headers=self.headers(),json=body).status_code,422)
