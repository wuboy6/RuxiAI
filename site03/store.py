"""Local room store. The database owns package snapshots and committed game events."""
from collections import OrderedDict
import contextlib
import hashlib
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

import ruxiai as rx
from pack02 import Table,MAX

ALPHABET='ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
CODE=r'[A-HJ-NP-Z2-9]{10}'
SEAT=re.compile('('+CODE+r')\.([a-f0-9]{48})')
SCHEMA="""
CREATE TABLE IF NOT EXISTS packs (
 digest TEXT PRIMARY KEY, raw BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS rooms (
 code TEXT PRIMARY KEY, digest TEXT NOT NULL REFERENCES packs(digest), capacity INTEGER NOT NULL,
 started INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS seats (
 room TEXT NOT NULL REFERENCES rooms(code) ON DELETE CASCADE,
 idx INTEGER NOT NULL, name TEXT NOT NULL, proof TEXT NOT NULL,
 PRIMARY KEY(room,idx), UNIQUE(room,proof), UNIQUE(room,name)
);
CREATE TABLE IF NOT EXISTS events (
 room TEXT NOT NULL REFERENCES rooms(code) ON DELETE CASCADE,
 version INTEGER NOT NULL, seat INTEGER NOT NULL, action BLOB NOT NULL,
 PRIMARY KEY(room,version)
);
PRAGMA user_version=3;
"""


class Problem(Exception):
    def __init__(self,status,message):
        self.status,self.message=status,message
        super().__init__(message)


def check(condition,message='请求格式有误',status=400):
    if not condition:raise Problem(status,message)


def proof(value):
    return hashlib.sha256(value.encode('ascii')).hexdigest()


def name_of(value):
    rx.string(value,'昵称',18)
    name=value.strip()
    check(name and name.isprintable(),'昵称请使用可显示的字符')
    return name


def check_archive(data):
    try:
        return rx.unpack_bytes(data)
    except (ValueError,TypeError,IndexError,KeyError,AttributeError,OverflowError,RecursionError,RuntimeError,EOFError,NotImplementedError) as e:
        raise Problem(400,'无法读取 RuxiPack 剧本包。请检查文件是否完整、格式版本是否受支持。') from e


def make_table(pair,n):
    return Table(pair,n) if len(pair)==3 else rx.Room(pair,n)


def describe(pair,digest):
    m,s=pair[:2]
    art=next((a['id'] for a in s.get('art',[]) if a['use']=='cover'),None)
    return dict(digest=digest,title=m['title'],summary=m['summary'],players=m['players'],
                acts=len(s['acts']),revision=m['revision'],cover=bool(art),
                theme={'example.post':'post','example.fog-harbor':'fog','example.signal-room':'signal','example.radio':'radio'}.get(m['id'],''),
                minutes=sum(a.get('minutes',0) for a in s['acts']),
                play='演绎推理' if 'stage-cues/1' in m['requires'] else '机制推理' if 'tabletop/1' in m['requires'] else '搜证推理' if 'search/1' in m['requires'] else '分支推理' if 'choices' in s else '合作还原')


class Store:
    def __init__(self,dbfile,library,demo=None):
        self.path=Path(dbfile)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.library=Path(library)
        self.demo=demo
        self.adviser=None
        self.library.mkdir(parents=True,exist_ok=True)
        self.condition=threading.Condition(threading.RLock())
        self.db=sqlite3.connect(self.path,check_same_thread=False,timeout=5)
        self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA secure_delete=ON')
        version=self.db.execute('PRAGMA user_version').fetchone()[0]
        known=self.db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        tables={'packs','rooms','events','seats'}
        check((version==0 and not known) or (version==3 and {x[0] for x in known} in (tables,tables|{'dm_rooms'})),'请选择兼容的存档目录')
        self.db.executescript(SCHEMA)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.tables=OrderedDict()
        self.items={}
        from hosting import Director
        self.director=Director(self)
        self.refresh()

    def refresh(self):
        items={}
        errors=0
        files=sorted(self.library.glob('*.ruxipack'))
        if self.demo:files.extend(Path(self.demo)/name for name in ('radio.ruxipack','post.ruxipack','signal-room.ruxipack','fog-harbor.ruxipack'))
        for f in files:
            try:
                raw=rx.read_small(f,MAX)
                digest=hashlib.sha256(raw).hexdigest()
                info=describe(check_archive(raw),digest)
                items[digest]=(info,f)
            except (Problem,ValueError,OSError):
                errors+=1
        with self.condition:
            self.items=items
            self.errors=errors
            self.director.scan()

    def catalog(self):
        with self.condition:
            items=[dict(info,companion=self.director.plans[k][0]) if k in self.director.plans else info
                   for k,(info,_) in self.items.items()]
            return dict(items=items,skipped=self.errors,skippedPlans=self.director.skipped,
                        ai=self.adviser.name if self.adviser else None)

    def install(self,raw):
        info=describe(check_archive(raw),hashlib.sha256(raw).hexdigest())
        key=info['digest']
        with self.condition:
            if key not in self.items:
                target=self.library/(key+'.ruxipack')
                if target.exists():
                    check(rx.read_small(target,MAX)==raw,'同名文件内容已变更，请检查剧本目录',409)
                else:
                    with target.open('xb') as f:f.write(raw)
                self.items[key]=(info,target)
        return info

    def _source(self,digest):
        check(isinstance(digest,str) and digest in self.items,'剧本已移除，请刷新',404)
        meta,f=self.items[digest]
        try:raw=rx.read_small(f,MAX)
        except (OSError,ValueError):raise Problem(409,'请重新扫描剧本目录') from None
        check(hashlib.sha256(raw).hexdigest()==digest,'文件发生变化，请重新扫描剧本目录',409)
        return meta,raw

    def cover(self,digest):
        with self.condition:
            info,data=self._source(digest)
            check(info['cover'],'无封面',404)
            m,s,assets=check_archive(data)
            return assets[next(row['id'] for row in s['art'] if row['use']=='cover')]

    def _room(self,code):
        check(isinstance(code,str) and re.fullmatch(CODE,code),'请检查邀请码',404)
        room=self.db.execute('SELECT * FROM rooms WHERE code=?',(code,)).fetchone()
        check(room,'房间已关闭或邀请码无效',410)
        return room

    def _auth(self,token):
        match=SEAT.fullmatch(token)
        check(match,'请重新加入房间',401)
        r=self._room(match[1])
        seat=self.db.execute('SELECT idx FROM seats WHERE room=? AND proof=?',(r['code'],proof(token))).fetchone()
        check(seat,'找不到你的座位。请用入座时的设备和浏览器打开原地址',401)
        return r,seat[0]

    def _table(self,r):
        code=r['code']
        if code in self.tables:
            self.tables.move_to_end(code)
            return self.tables[code]
        raw=self.db.execute('SELECT raw FROM packs WHERE digest=?',(r['digest'],)).fetchone()
        check(raw and hashlib.sha256(raw[0]).hexdigest()==r['digest'],'这局保存的剧本不完整或已损坏，请房主检查备份',503)
        table=make_table(check_archive(raw[0]),r['capacity'])
        for e in self.db.execute('SELECT * FROM events WHERE room=? ORDER BY version',(code,)):
            command=rx.decode(e['action'])
            check(e['version']==table.version,'这局缺少一段操作记录，请房主检查备份',503)
            if isinstance(table,Table) and 'tabletop/1' in table.meta['requires']:
                # Only read entropy from committed events. Never accept it over HTTP.
                value=command.pop('_random',-1)
                table.apply(e['seat'],command,replay=value)
                check(value==-1 or table.last_random==value,'存档随机结果与操作不符',503)
            else:table.apply(e['seat'],command)
        self.tables[code]=table
        while len(self.tables)>1 and (len(self.tables)>12 or sum(sum(map(len,getattr(t,'assets',{}).values())) for t in self.tables.values())>96*1024*1024):
            self.tables.popitem(last=False)
        return table

    @contextlib.contextmanager
    def write(self):
        with self.condition:
            changed=self.db.total_changes
            try:
                with self.db:
                    self.db.execute('BEGIN IMMEDIATE')
                    yield
            except BaseException as exc:
                # A failed commit must never leave an uncommitted turn in memory.
                if self.db.total_changes!=changed or not isinstance(exc,Problem):
                    self.tables.clear()
                raise
            self.condition.notify_all()

    def create(self,digest,players,name,mode='off',companion=None):
        name=name_of(name)
        with self.write():
            info,raw=self._source(digest)
            check(type(players) is int and players in info['players'],'请选择支持的人数')
            code=''.join(secrets.choice(ALPHABET) for _ in range(10))
            token=code+'.'+secrets.token_hex(24)
            if not self.db.execute('SELECT 1 FROM packs WHERE digest=?',(digest,)).fetchone():
                self.db.execute('INSERT INTO packs VALUES(?,?)',(digest,raw))
            self.db.execute('INSERT INTO rooms VALUES(?,?,?,0,?)',(code,digest,players,int(time.time())))
            self.db.execute('INSERT INTO seats VALUES(?,?,?,?)',(code,0,name,proof(token)))
            if mode!='off':
                self.director.attach(code,digest,raw,mode,companion)
            return dict(code=code,token=token)

    def join(self,code,name,nonce):
        name=name_of(name)
        check(isinstance(nonce,str) and re.fullmatch('[a-f0-9]{48}',nonce))
        with self.write():
            r=self._room(code)
            token=code+'.'+nonce
            taken=self.db.execute('SELECT * FROM seats WHERE room=?',(code,)).fetchall()
            if any(x['proof']==proof(token) for x in taken):return dict(code=code,token=token)
            check(not r['started'],'本局已经开始',409)
            check(len(taken)<r['capacity'],'房间已满',409)
            check(all(x['name']!=name for x in taken),'该昵称已入座，请换一个昵称',409)
            seat=min(set(range(r['capacity']))-{x['idx'] for x in taken})
            self.db.execute('INSERT INTO seats VALUES(?,?,?,?)',(code,seat,name,proof(token)))
            return dict(code=code,token=token)

    def lobby(self,token):
        with self.condition:
            r,i=self._auth(token)
            t=self._table(r)
            seats=[None]*r['capacity']
            for row in self.db.execute('SELECT idx,name FROM seats WHERE room=?',(r['code'],)):
                seats[row['idx']]=row['name']
            return dict(code=r['code'],title=t.meta['title'],seats=seats,me=i,started=bool(r['started']),
                        phase=t.phase if r['started'] else 'waiting',round=t.index+1)

    def manage(self,token,command):
        with self.write():
            r,i=self._auth(token)
            code=r['code']
            if command=='leave':
                check(i!=0 and not r['started'],'只有还没开局的客人可以离开座位',409)
                self.db.execute('DELETE FROM seats WHERE room=? AND idx=?',(code,i))
            else:
                check(i==0,'仅房主可以操作',403)
                if command=='start':
                    count=self.db.execute('SELECT count(*) FROM seats WHERE room=?',(code,)).fetchone()[0]
                    check(count==r['capacity'],'还有玩家尚未入座',409)
                    self.db.execute('UPDATE rooms SET started=1 WHERE code=?',(code,))
                elif command=='close':
                    enhanced=self.director.enabled(code)
                    self.db.execute('DELETE FROM rooms WHERE code=?',(code,))
                    if enhanced and not self.db.execute('SELECT 1 FROM dm_rooms LIMIT 1').fetchone():
                        self.db.execute('DROP TABLE dm_rooms')
                    self.db.execute('DELETE FROM packs WHERE digest=? AND NOT EXISTS (SELECT 1 FROM rooms WHERE digest=?)',(r['digest'],r['digest']))
                    self.tables.pop(code,None)
                else:raise Problem(400,'不支持的操作')
        return {'ok':True}

    def _live(self,token):
        r,i=self._auth(token)
        check(r['started'],'等待房主开局',425)
        return self._table(r),i

    def _display(self,token,table,i,view):
        if self.adviser and view.get('board') and view['board']['question'] and not view['committed']:
            view['dm']=self.adviser.name
        view['seatNumber']=i+1
        view['members']=[s[0] for s in self.db.execute('SELECT name FROM seats WHERE room=? ORDER BY idx',(token[:10],))]
        view['theme']={'example.post':'post','example.signal-room':'signal','example.fog-harbor':'fog'}.get(table.meta['id'])
        return view

    def state(self,token,since=None):
        with self.condition:
            stop=time.monotonic()+4
            while True:
                check(self.db is not None,'主持服务正在停止',503)
                t,i=self._live(token)
                if t.version!=since:return self._display(token,t,i,t.view(i))
                remaining=stop-time.monotonic()
                if remaining<=0:return None
                self.condition.wait(remaining)

    def act(self,token,action):
        with self.write():
            t,i=self._live(token)
            try:result=t.apply(i,action)
            except rx.Invalid:raise Problem(409,'这次操作没有生效。请等页面更新，确认还能执行后再试') from None
            saved=dict(action)
            if getattr(t,'last_random',None) is not None:saved['_random']=t.last_random
            self.db.execute('INSERT INTO events VALUES(?,?,?,?)',(token[:10],action['version'],i,rx.encode(saved)))
            return self._display(token,t,i,result)

    def media(self,token,key):
        with self.condition:
            t,i=self._live(token)
            try:
                if isinstance(t,Table):return t.media(i,key)
            except rx.Invalid:pass
            raise Problem(403,'材料尚不可用')

    def close(self):
        with self.condition:
            self.db.close()
            self.db=None
            self.condition.notify_all()
