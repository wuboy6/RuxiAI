"""Regression coverage for the local, version-bound feedback workspace."""
import copy
import unittest
from unittest.mock import patch
from test_site03 import ROOT, request, scratch
import ruxiai as rx


class FeedbackStudio(unittest.TestCase):
    def setUp(self):
        self.host=self.enterContext(scratch(False))
        self.studio=self.host.studio
        self.source=self.studio.call({'op':'new','template':'post'})['key']
        self.current=self.studio.call({'op':'open','key':self.source})
        self.sample=rx.decode((ROOT/'examples/creator/feedback.json').read_bytes())
        self.headers={'X-Ruxi-Studio':'1'}
        self.enterContext(patch('http.client.HTTPSConnection',side_effect=AssertionError('no remote posting')))

    def api(self, op, **args):
        return request(self.host,'/studio/api',dict(op=op,key=self.source,etag=self.current['etag'],**args),headers=self.headers)

    def test_sample_redlines_and_review_required(self):
        status,preview=self.api('feedbackPreview',source='sample')
        self.assertEqual(status,200)
        self.assertEqual(preview['revision'],2)
        self.assertEqual(preview['autoChanges'],2)
        self.assertIsNone(preview['actions'][-1]['change'])
        self.assertEqual(self.api('feedbackDraft',source='sample',confirmed=False,ticket=preview['ticket'])[0],409)
        self.assertEqual(self.api('feedbackDraft',source='sample',confirmed=True,ticket='wrong')[0],409)
        opts=dict(source='sample',confirmed=True,ticket=preview['ticket'])
        one=self.api('feedbackDraft',**opts)[1]
        two=self.api('feedbackDraft',**opts)[1]
        self.assertFalse(one['existing'])
        self.assertTrue(two['existing'])
        self.assertEqual(one['key'],two['key'])
        self.assertEqual(self.current,self.studio.call({'op':'open','key':self.source}))
        key=one['key']
        obj=self.studio.call(dict(op='open',key=key))
        self.assertNotIn('actions',obj['feedback'])
        self.assertIn('feedback',[issue['tab'] for issue in obj['issues']])
        self.assertIn('本幕步骤',obj['story']['acts'][0]['text'])
        self.assertNotIn('finale',obj['story'])
        obj['details']['feedbackChecked']=True
        save=dict(op='save',key=key,meta=obj['meta'],story=obj['story'],details=obj['details'],etag=obj['etag'])
        self.assertEqual(request(self.host,'/studio/api',save,headers=self.headers)[0],403)
        review=self.studio.call(dict(op='open',key=key,review=True))
        self.assertEqual(len(review['feedback']['actions']),3)
        updated=self.studio.call(dict(save,story=review['story'],review=True))
        self.assertFalse(updated['issues'])
        result=self.studio.call(dict(op='verify',key=key,confirmed=True,etag=updated['etag']))
        self.assertEqual(result['sha'],preview['candidateSha256'])
        self.assertEqual(sum(route['routes'] for route in result['routes']),6)
        blob=self.studio.call(dict(op='export',key=key,confirmed=True,etag=updated['etag'],sha=result['sha']))[0]
        self.assertNotIn(b'agg_fixture',blob)
        self.assertNotIn(b'wrk_fixture',blob)
        self.assertNotIn('部分玩家不清楚'.encode(),blob)

    def test_wrong_base_no_publish_and_read_only_library(self):
        self.assertEqual(self.api('feedbackPreview',source='current',**self.sample)[0],400)
        self.host.store.install((ROOT/'demo/signal-room.ruxipack').read_bytes())
        before=self.host.store.catalog()
        code,r=self.api('feedbackPreview',source='library',**self.sample)
        self.assertEqual(code,200)
        invalid=copy.deepcopy(self.sample)
        invalid['feedback']['items'][0]['topics'][0]['playerId']='private'
        self.assertEqual(self.api('feedbackPreview',source='library',**invalid)[0],400)
        new=self.api('feedbackDraft',source='library',ticket=r['ticket'],confirmed=True,**self.sample)[1]
        self.assertNotEqual(new['key'],self.source)
        self.assertEqual(before,self.host.store.catalog())
        self.assertEqual(self.api('creatorSubmit')[0],404)
        self.assertEqual(request(self.host,'/api/creator/v1/submissions',{})[0],404)
        self.assertFalse(any(p.name=='receipt.json' for p in self.studio.folder.rglob('*.json')))
