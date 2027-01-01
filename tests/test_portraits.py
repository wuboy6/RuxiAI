"""Public example fixtures only. No model or image generation during tests."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'skills/ruxiai/scripts'), str(ROOT/'tests')]
from test_site03 import scratch, request, room, act
import cast
import novel
import pack02
import ruxiai as rx


def sample():
    m, story, art = rx.unpack(ROOT/'demo/signal-room.ruxipack')
    m['requires'].append('role-portraits/1')
    story['art'] = []
    for r, key in zip(story['roles'], ('fog', 'signal', 'post')):
        art[key] = (ROOT/'site03'/(key+'.webp')).read_bytes()
        story['art'].append(dict(id=key, use='portrait', subject=r['id'], scope='table', act=0, label=r['name']))
    art['other'] = (ROOT/'skills/ruxiai/scripts/table/card.webp').read_bytes()
    story['art'].append(dict(id='other', use='portrait', label='晚到的客人', scope='watch', act=2))
    return m, story, art


class PortraitTests(unittest.TestCase):
    def test_initial_public_pending_album_and_private_draft(self):
        with tempfile.TemporaryDirectory() as d:
            job, draft = Path(d)/'job', Path(d)/'draft'
            fixture = ROOT/'examples/novel'
            novel.prepare(job, fixture/'sample.txt')
            report = novel.build(job, draft, rx.decode((fixture/'plan.json').read_bytes()))
            album = cast.status(draft)
            self.assertEqual(report['cast']['album'], 'private/cast/album.json')
            self.assertEqual(len(album['characters']), len(report['roles'])+len(report['npcs']))
            self.assertTrue(album['characters'])
            self.assertTrue(all(p['status']=='planned' for p in album['characters']))
            self.assertFalse(album['complete'])
            packed = pack02.encode02(rx.source(draft))
            self.assertNotIn(b'album.json', packed)
            self.assertNotIn(b'"prompt":', packed)
            self.assertNotIn('role-portraits/1', rx.unpack_bytes(packed)[0]['requires'])

    def test_protocol_validation_is_explicit(self):
        pair = sample()
        for change in [dict(subject='missing'), dict(subject=['watch']), dict(subject='dock'),
                       dict(act=False), dict(act=1), dict(use='cover'), dict(scope='watch')]:
            m, s, a = deepcopy(pair)
            s['art'][0].update(change)
            with self.subTest(change=change), self.assertRaises(rx.Invalid):
                rx.unpack_bytes(pack02.encode02((m,s,a)))
        m, s, a = deepcopy(pair)
        m['requires'].remove('role-portraits/1')
        with self.assertRaises(rx.Invalid):
            rx.unpack_bytes(pack02.encode02((m,s,a)))
        m, s, a = deepcopy(pair)
        a['fog'] = a['post']
        with self.assertRaises(rx.Invalid):
            rx.unpack_bytes(pack02.encode02((m,s,a)))
        m, s, a = deepcopy(pair)
        s['art'][-1]['act'] = 0
        with self.assertRaises(rx.Invalid):
            rx.unpack_bytes(pack02.encode02((m,s,a)))

    def test_every_seat_same_assets_through_finale(self):
        packed = pack02.encode02(sample())
        pair = rx.unpack_bytes(packed)
        for n in (1,2,3):
            g = pack02.Table(pair, n)
            def verify():
                for seat in range(n):
                    v = g.view(seat)
                    self.assertEqual({r['id']:r['portrait'] for r in v['roster']},
                                     {'watch':'fog','dock':'signal','engineer':'post'})
                    for role in v['roster']:
                        self.assertEqual(g.media(seat,role['portrait']), pair[2][role['portrait']])
                    if g.phase=='assign':
                        self.assertFalse(v['handouts'])
                        self.assertNotIn('晚到的客人', str(v))
                        for r in g.roles:
                            self.assertNotIn(r['brief'], str(v))
            if n>1:
                for j, chosen in enumerate(('engineer','watch','dock')):
                    verify()
                    g.apply(j%n,dict(version=g.version,action='claim',choice=chosen))
            while g.phase=='read':
                verify()
                for seat in range(n):
                    g.apply(seat,dict(version=g.version,action='ready'))
            self.assertEqual(g.phase,'end')
            verify()

    def test_room_media_checks_person_and_act_on_each_read(self):
        pair = sample()
        with scratch(False) as host:
            s = host.store
            s.install(pack02.encode02(pair))
            a,b,c = room(s,3,'signal')
            s.manage(a,'start')
            self.assertEqual(request(host,'/media/fog')[0],401)
            for t in (a,b,c):
                self.assertEqual(request(host,'/media/fog',token=t),(200,pair[2]['fog']))
                self.assertEqual(request(host,'/media/other',token=t)[0],403)
            for seat, k in zip((a,b,c),('engineer','watch','dock')):
                act(s,seat,'claim',k)
            for seat in (a,b,c):
                self.assertEqual(request(host,'/media/other',token=seat)[0],403)
                act(s,seat,'ready')
            for seat in (a,b,c):
                self.assertEqual(request(host,'/media/other',token=seat)[0],200 if seat==b else 403)
            self.assertEqual(request(host,'/media/other',token=b)[1],pair[2]['other'])


if __name__=='__main__':
    unittest.main()
