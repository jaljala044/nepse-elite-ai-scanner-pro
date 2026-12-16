import json
import unittest
from pathlib import Path


class NoticeRegisterTests(unittest.TestCase):
    def test_every_resolved_python_and_npm_component_is_listed(self):
        root=Path(__file__).resolve().parents[2]
        metadata=json.loads((root/"docs/dependency-governance/c208-python-npm-metadata.json").read_text())
        notices=(root/"docs/dependency-governance/THIRD_PARTY_NOTICES.md").read_text()
        rows=[]
        for p in metadata["python"]:
            rows.append((p["name"].replace("_","-").lower(),p["version"],p["license"]))
        for c in metadata["npm"]["components"]:
            license_value=next((p["value"] for p in c.get("properties",[])
                                if p.get("name")=="nepse:license-evidence"),"UNKNOWN")
            rows.append((c["name"],c["version"],license_value))
        for name,version,license_value in rows:
            self.assertIn("`"+name+"`",notices,name)
            self.assertIn("`"+str(version)+"`",notices,name)
            self.assertIn("`"+str(license_value)+"`",notices,name)

    def test_unknown_and_proprietary_rights_remain_explicit(self):
        root=Path(__file__).resolve().parents[2]
        notices=(root/"docs/dependency-governance/THIRD_PARTY_NOTICES.md").read_text()
        self.assertIn("duckdb==1.5.6",notices)
        self.assertIn("UNKNOWN",notices)
        self.assertIn("Proprietary project component",notices)
        self.assertIn("project-wide license remains **UNKNOWN**",notices)


if __name__ == "__main__":
    unittest.main()
