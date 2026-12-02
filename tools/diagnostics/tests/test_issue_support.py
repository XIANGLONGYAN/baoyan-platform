import importlib.util
import json
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('issue_support',Path(__file__).parents[1]/'issues157_158.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class Events(unittest.TestCase):
    def test_only_allowlisted_data_is_exported(self):
        value={'event':'xhs_session','request_id':'a'*16,'phase':'qr_fetch','outcome':'failed','elapsed_ms':25000,
               'error_type':'TimeoutError','owner':'PRIVATE','token':'PRIVATE','image':'PRIVATE'}
        result=module.safe_event(json.dumps(value))
        self.assertEqual(result['phase'],'qr_fetch');self.assertNotIn('PRIVATE',json.dumps(result))
        for key,text in [('phase','PRIVATE'),('request_id','PRIVATE'),('outcome','PRIVATE'),('elapsed_ms',True)]:
            self.assertIsNone(module.safe_event(json.dumps(value|{key:text})))
        result=module.safe_event(json.dumps(value|{'error_type':'PRIVATE'}));self.assertNotIn('error_type',result)
    def test_non_events_are_withheld(self):
        for text in ('private=secret','[]','null','{"event":"other"}'):
            self.assertIsNone(module.safe_event(text))

if __name__=='__main__':unittest.main()
