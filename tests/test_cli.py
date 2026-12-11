import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
class CLITests(unittest.TestCase):
    def test_import_analyze_reopen_and_errors(self):
        with tempfile.TemporaryDirectory() as d:
            db=str(Path(d)/'db')
            env={**os.environ, 'PYTHONPATH':str(ROOT/'src')}
            def run(*args):
                return subprocess.run([sys.executable,'-m','service_impact.cli',*args,'--db',db],capture_output=True,text=True,env=env)
            self.assertEqual(run('import-catalog','--input',str(ROOT/'fixtures/backstage')).returncode,0)
            self.assertEqual(run('import-catalog','--input',str(ROOT/'fixtures/backstage')).returncode,0)
            output=run('analyze','--resource','resource:default/postgres','--json')
            self.assertEqual(output.returncode,0,output.stderr)
            self.assertEqual(len(json.loads(output.stdout)['affected_services']),2)
            output=run('inspect','--resource','resource:default/postgres')
            self.assertIn('Potentially Affected Services: 2',output.stdout)
            self.assertNotEqual(run('analyze','--resource','missing').returncode,0)
