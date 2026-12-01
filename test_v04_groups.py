"""Regression tests for persisted admin-only groups and v0.4 workspace UI."""
import json
import tempfile
import unittest
from pathlib import Path
from hub import HubState
from test_admin_v02 import AdminIntegration


class GroupStateTests(unittest.TestCase):
    def test_groups_persist_restrict_ids_and_clean_up_revoked_hosts(self):
        with tempfile.TemporaryDirectory() as d:
            hub=HubState(d,password='very-secure-test-admin-password')
            deploy=hub.create_deployment()
            dev=hub.enroll(deploy,'First user','PC-ONE')
            group=hub.upsert_group('School Lab',[dev['id']])
            self.assertEqual(hub.list_groups()[0]['devices'],[dev['id']])
            self.assertEqual(HubState(d).list_groups()[0]['name'],'School Lab')
            with self.assertRaises(ValueError):hub.upsert_group('Invalid', ['unknown'])
            with self.assertRaises(ValueError):hub.upsert_group('Bad\nName', [])
            with self.assertRaises(ValueError):hub.upsert_group('Duplicate', [dev['id'],dev['id']])
            hub.revoke(dev['id'])
            self.assertEqual(hub.list_groups()[0]['devices'],[])
            self.assertTrue(hub.delete_group(group['id']))
            self.assertFalse(hub.delete_group(group['id']))


class GroupAPITests(AdminIntegration):
    def test_auth_crud_and_ui(self):
        self.assertEqual(self.query('GET','/api/groups')[0],401)
        self.assertEqual(self.query('GET','/groups/')[0],401)
        self.assertEqual(self.query('POST','/api/groups',{'name':'Group','devices':[]})[0],401)
        self.login()
        self.assertEqual(self.query('GET','/groups/')[0],200)
        self.assertEqual(self.query('GET','/groups/app.js')[0],200)
        self.assertEqual(self.query('POST','/api/groups',{'name':'Bad','devices':['unknown']})[0],400)
        status,_,body=self.query('POST','/api/groups',{'name':'My office','devices':[]})
        self.assertEqual(status,200)
        gid=json.loads(body)['id']
        self.assertEqual(json.loads(self.query('GET','/api/groups')[2])['groups'][0]['name'],'My office')
        self.assertEqual(self.query('POST','/api/groups',{'id':gid,'name':'New office','devices':[]})[0],200)
        self.assertEqual(self.query('DELETE','/api/groups/'+gid)[0],200)
        self.assertEqual(json.loads(self.query('GET','/api/groups')[2])['groups'],[])
        self.assertEqual(self.query('DELETE','/api/groups/'+gid)[0],404)
        self.assertIn(b'Adaptive previews',self.query('GET','/fleet/')[2])
        self.assertIn(b'Pause broadcast',self.query('GET','/broadcast/')[2])
