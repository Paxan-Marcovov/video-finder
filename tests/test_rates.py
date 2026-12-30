"""Цифры жанров, без интернета: python -m pytest -q"""
import os,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import main as m, rates as z, pytest
W=7*86400; NOW=int(time.time()); TG=[t for g in m.GENRES for t in g['tags']]
@pytest.fixture(autouse=True)
def box(tmp_path,monkeypatch):
    for n in('FOUND','MARKS','SET','TXT','ALIVE','SHOW','RATES'): monkeypatch.setattr(m,n,tmp_path/getattr(m,n).name)
    monkeypatch.setattr(z,'RATES',m.RATES)
def S(at,k=1.0,dn=0,dv=0): return {t:[100000+dn,int(100000*1000*(i%7+1)*k)+dv,at] for i,t in enumerate(TG)}
def test_tags(): assert len(TG)==len(set(TG))==65 and all(len(g['tags'])>=4 for g in m.GENRES)
def test_first(monkeypatch):
    monkeypatch.setattr(z,'snap',lambda t,**k:S(NOW)); assert z.main(); r=m.read(m.RATES,{}); assert len(r['genres'])==12 and all(v['week'] is None for v in r['genres'].values()) and 'Сейчас' not in txt()
def txt():
    c=m.Console(width=112,record=True,file=open(os.devnull,'w',encoding='utf-8')); c.print(m.home(m.genres())); return c.export_text()
def test_week(monkeypatch):
    m.write(m.RATES,{'at':NOW-W,'try':NOW-W,'tags':S(NOW-W)}); n=S(NOW,dn=500,dv=500*20000); n['mukbang'][0]=100001+20; monkeypatch.setattr(z,'snap',lambda t,**k:n)
    assert z.main(); g=m.read(m.RATES,{})['genres']; assert all(v['week']==20 for v in g.values()),g
    t=txt(); assert 'Сейчас' in t and '20 тыс' in t and time.strftime('%d.%m',time.localtime(NOW-W)) in t
def test_negative(monkeypatch):
    a,b=S(NOW-W),S(NOW,dn=-50,dv=9000); assert all(v['week'] is None for v in z.count(b,a).values())
def test_same_day(): assert all(v['week'] is None for v in z.count(S(NOW,dn=500,dv=10**7),S(NOW-3600)).values())
def test_bad_keeps(monkeypatch):
    m.write(m.RATES,{'at':1,'try':1,'genres':{'food':{'avg':99,'week':None}},'tags':S(1)}); monkeypatch.setattr(z,'snap',lambda t,**k:dict(list(S(NOW).items())[:30]))
    assert not z.main(); r=m.read(m.RATES,{}); assert r['genres']['food']['avg']==99 and r['at']==1 and r['try']>NOW-5 and not m.fresh()
def test_partial(monkeypatch):
    m.write(m.RATES,{'at':1,'try':1,'tags':S(NOW-W)}); monkeypatch.setattr(z,'snap',lambda t,**k:dict(list(S(NOW,k=2).items())[:60])); assert z.main(); assert len(m.read(m.RATES,{})['tags'])==65
def test_order():
    m.write(m.RATES,{'at':NOW,'genres':{'games':{'avg':500,'week':None},'calm':{'avg':900,'week':None}}}); g=m.genres(); assert g[0]['key']=='games' and g[-1]['key']=='calm' and len(g)==12
def test_no_file(): assert [g['key'] for g in m.genres()][0]=='food' and [g['avg'] for g in m.GENRES[:-1]]==sorted((g['avg'] for g in m.GENRES[:-1]),reverse=True)
def test_broken(): m.RATES.write_text('{x','utf-8'); assert len(m.genres())==12
def test_fresh(monkeypatch):
    """Раз в неделю, после неудачи через сутки, выключается в настройках."""
    L=[]; monkeypatch.setattr(m.subprocess,'Popen',lambda *a,**k:L.append((a,k))); monkeypatch.setattr(m,'BUILT',time.time()-6*86400); assert not m.fresh()
    monkeypatch.setattr(m,'BUILT',time.time()-8*86400); assert m.fresh() and L[0][0][0][-1]=='rates' and L[0][1]['creationflags']&0x08000000 and L[0][1]['env']['PYINSTALLER_RESET_ENVIRONMENT']=='1'
    m.write(m.SET,{'обновлять_цифры':False}); assert not m.fresh(); m.write(m.SET,{})
    m.write(m.RATES,{'at':time.time()-6*86400}); assert not m.fresh(); m.write(m.RATES,{'at':time.time()-8*86400,'try':time.time()-3600}); assert not m.fresh(); m.write(m.RATES,{'at':time.time()-8*86400,'try':time.time()-8*86400}); assert m.fresh()
def test_menu_numbers(monkeypatch):
    """Цифры обновились, пока меню открыто: 1 — это то, что было на экране."""
    got=[]; ans=iter(['1','в']); monkeypatch.setattr(m,'fresh',lambda:False); monkeypatch.setattr(m,'title',lambda s:0); monkeypatch.setattr(m,'pause',lambda:0); monkeypatch.setattr(m,'work',lambda g:got.append([x['key'] for x in g])); m.con=m.Console(file=open(os.devnull,'w',encoding='utf-8'))
    def inp(*a): m.write(m.RATES,{'at':NOW,'genres':{'games':{'avg':500,'week':None}}}); return next(ans)
    monkeypatch.setattr(m.con,'input',inp); monkeypatch.setattr(m.con,'clear',lambda:0); m.main(); assert got==[['food']]
def test_manual_keeps_base(monkeypatch):
    """Обновили вручную через час после недельного — колонка «Сейчас» не пропадает."""
    m.write(m.RATES,{'at':NOW-W,'try':NOW-W,'tags':S(NOW-W)}); monkeypatch.setattr(z,'snap',lambda t,**k:S(NOW,dn=500,dv=10**7)); assert z.main() and z.main(); r=m.read(m.RATES,{}); assert r['genres']['food']['week']==20 and r['base']['mukbang'][2]==NOW-W
def test_refresh(monkeypatch,tmp_path):
    said=[]; monkeypatch.setattr(m,'con',m.Console(file=open(os.devnull,'w',encoding='utf-8'))); monkeypatch.setattr(m.con,'input',lambda s='':said.append(s))
    monkeypatch.setattr(m,'HERE',tmp_path); f=tmp_path/'main.py'; f.write_text("print('1 с  a  [1, 2, 3]');print('Обновил')",'utf-8'); m.refresh(); assert 'Готово' in said[-1]
    f.write_text("print('TikTok отдал мало данных')",'utf-8'); m.refresh(); assert 'прежними' in said[-1]
    m.write(m.RATES,{'at':1,'try':time.time()}); m.refresh(); assert 'уже идёт' in said[-1]
