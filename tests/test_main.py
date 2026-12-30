"""Проверки без интернета: python -m pytest -q"""
import sys,time,subprocess,os,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT))
import main as m, pytest
G={g['key']:g for g in m.GENRES}; S=dict(m.DEFAULT)
def E(**k): return {**dict(id='x',title='Смешная история анимация',duration=400,view_count=500000,live_status=None),**k}
def I(**k): return {**dict(id='x',title='Смешная история анимация',description='',tags=[],view_count=500000,like_count=20000,duration=400,width=1920,height=1080,age_limit=0,availability='public',categories=['Film & Animation'],language='ru',upload_date='20261201',license=None,heatmap=None),**k}
@pytest.fixture(autouse=True)
def box(tmp_path,monkeypatch):
    for n in ('FOUND','MARKS','SET','TXT','ALIVE','SHOW','RATES'): monkeypatch.setattr(m,n,tmp_path/getattr(m,n).name)
def test_genres():
    assert len({g['key'] for g in m.GENRES})==len(m.GENRES)
    assert [g['avg'] for g in m.GENRES[:-1]]==sorted((g['avg'] for g in m.GENRES[:-1]),reverse=True)
def test_menu():
    """В меню все жанры с цифрами, без старых колонок."""
    c=m.Console(record=True,width=112,file=open(os.devnull,'w',encoding='utf-8')); c.print(m.home(m.genres())); x=c.export_text()
    assert all(g['name'] in x and f"{g['avg']:.0f} тыс" in x for g in m.GENRES) and 'Репостов' not in x and m.GENRES[-1]['key']=='calm'
@pytest.mark.parametrize('k,t',[('food','Пробую уличную еду'),('games','ГТА 5 моды'),('diy','Реставрация ножа'),('blocks','Майнкрафт 100 дней')])
def test_new_genres(k,t): assert m.judge(I(title=t),G[k],S,None)[0]=='' and m.judge(I(title='Прогноз погоды'),G[k],S,None)[0]=='не по теме'
@pytest.mark.parametrize('k,why',[({},''),(dict(duration=50),'короткий'),(dict(duration=9000),'слишком длинный'),(dict(view_count=10),'мало просмотров'),(dict(view_count=None),'мало просмотров'),(dict(title='Funny animation story'),'не на русском'),(dict(title='Як я ходив до школи, їжа'),'не на русском'),(dict(title='Выиграл в казино анимация'),'тема опасна для TikTok'),(dict(title='Трейлер анимация история'),'не тот формат'),(dict(duration=None),'прямой эфир'),(dict(title='Украли камеру, анимация'),'')])
def test_quick(k,why): assert m.quick(E(**k),G['story'],S)==why
def test_calm_any_lang(): assert m.quick(E(title='Minecraft parkour gameplay',duration=7200),G['calm'],S)==''
@pytest.mark.parametrize('k,why',[({},''),(dict(age_limit=18),'18+'),(dict(width=1080,height=1920),'не горизонтальный'),(dict(width=1440,height=1080),'не горизонтальный'),(dict(width=640,height=360),'плохое качество'),(dict(width=1920,height=800),''),(dict(language='en'),'не на русском'),(dict(categories=['Music']),'музыка'),(dict(title='Готовлю борщ на даче'),'не по теме'),(dict(description='бонус в melbet'),'тема опасна для TikTok'),(dict(availability='unlisted'),'закрыт'),(dict(upload_date=None,like_count=None),'')])
def test_judge(k,why): assert m.judge(I(**k),G['story'],S,(.9,False))[0]==why
def test_picture_rules():
    assert m.judge(I(),G['story'],S,(.1,False))[0]=='картинка стоит на месте'
    assert m.judge(I(),G['story'],S,(.9,True))[0]=='чёрные полосы по бокам'
    assert m.judge(I(),G['story'],S,None)[0]==''
def test_free():
    s={**S,'только_свободные':True}
    assert m.judge(I(),G['story'],s,None)[0]=='нет свободной лицензии'
    assert m.judge(I(license='Creative Commons Attribution license (reuse allowed)'),G['story'],s,None)[1]['free']
def test_score():
    hi=m.judge(I(view_count=5_000_000,like_count=250_000),G['story'],S,(1,False))[1]; lo=m.judge(I(upload_date='20180101',like_count=2000),G['story'],S,(.4,False))[1]
    assert 0<lo['score']<hi['score']<=100
def test_peaks():
    hm=[dict(start_time=a,value=v) for a,v in [(0,1),(100,.9),(130,.8),(200,.7),(300,.6),(390,.99)]]
    assert m.peaks(hm,400)==[100,200,300] and m.peaks(None,400)==[]
def test_filter():
    import base64
    from urllib.parse import unquote
    assert base64.b64decode(unquote(m.filt(True,False)))==b"\x12\x06\x08\x05\x10\x01\x18\x03" and base64.b64decode(unquote(m.filt(False,True)))==b"\x12\x04\x10\x01\x18\x02"
def fill(n):
    d={'ok':{str(k):{**m.judge(I(id=str(k)),G['story'],S,(.9,False))[1],'run':int(time.time())} for k in range(n)}}; m.save(d); return d
def test_order(monkeypatch):
    """Окно открывается один раз и только после последнего жанра, в нём только новые ролики."""
    log=[]; fill(2)
    monkeypatch.setattr(m,'second',lambda *a:log.append('окно'))
    def scan(g):
        log.append(g['key']); d=m.read(m.FOUND,{}); d['ok'][g['key']]={**m.judge(I(id=g['key']),G['story'],S,None)[1],'run':1}; m.save(d); return 1,{'_всего':1},''
    monkeypatch.setattr(m,'scan',scan); m.work([G[k] for k in ('story','scary','funny')])
    assert log==['story','scary','funny','окно']
    a,c=m.urls(); assert sorted(a)==sorted('https://youtu.be/'+k for k in ('story','scary','funny')) and not c
def test_nothing(monkeypatch):
    monkeypatch.setattr(m,'second',lambda *a:1/0); monkeypatch.setattr(m,'scan',lambda g:(0,{'_всего':0},'')); assert m.work(m.GENRES[:1])==0
def test_window_text():
    """Настоящий вывод второго окна: ничего, кроме ссылок."""
    d=fill(3); m.write(m.SHOW,{'ids':['0','1','2'],'clear':False}); f=m.FOUND.parent
    code=f"import sys,main as m\nfrom pathlib import Path\nfor n in ('FOUND','MARKS','ALIVE','SHOW','RATES'): setattr(m,n,Path({str(f)!r})/getattr(m,n).name)\nm.links()"
    p=subprocess.Popen([sys.executable,'-W','ignore','-c',code],stdout=subprocess.PIPE,text=True,cwd=Path(m.__file__).parent); time.sleep(3)
    m.write(m.SHOW,{'ids':['1'],'clear':False}); time.sleep(1.5); subprocess.run(['taskkill','/PID',m.ALIVE.read_text(),'/F'],capture_output=True)
    u='https://youtu.be/'; assert p.communicate()[0].replace('\x1b[?25l','').split('\n')==[u+'0',u+'1',u+'2','',u+'1','']
def test_broken(tmp_path):
    m.FOUND.write_text('{битый','utf-8'); assert m.alive()==[] and list(m.FOUND.parent.glob('*.испорчен'))
def test_scan(monkeypatch):
    monkeypatch.setattr(m,'search',lambda q,y,l:[E(id='a'),E(id='b',duration=20),E(id='c')])
    monkeypatch.setattr(m,'look',lambda e,g,s:m.judge(I(id=e['id'],width=1920 if e['id']=='a' else 500),g,s,None))
    n,why,err=m.scan(G['story']); assert (n,err)==(1,'') and why=={'_всего':3,'короткий':1,'не горизонтальный':1}
    n,why,err=m.scan(G['story']); assert n==0 and why['уже проверял раньше']==2
    assert 'youtu.be/a' in m.TXT.read_text('utf-8') and m.read(m.FOUND,{})['turn']['story']==8
def test_scan_block(monkeypatch):
    def b(*a): raise m.Blocked
    monkeypatch.setattr(m,'search',lambda q,y,l:[E(id=str(k)) for k in range(12)]); monkeypatch.setattr(m,'look',b)
    n,why,err=m.scan(G['story']); assert n==0 and 'робот' in err and not m.read(m.FOUND,{})['bad'] and 'story' not in m.read(m.FOUND,{})['turn']
def test_scan_offline(monkeypatch):
    def b(*a): raise OSError
    monkeypatch.setattr(m,'search',b); assert 'не ответил' in m.scan(G['story'])[2]
def test_second_window(tmp_path):
    """Второе окно открывается (здесь скрытно) и второй раз не дублируется."""
    d=tmp_path/'p'; d.mkdir(); shutil.copy(ROOT/'main.py',d)
    env={**os.environ,'PYTHONPATH':os.pathsep.join(p for p in sys.path if p)}
    code="import main as m,time;print(m.second(0));time.sleep(6);print(m.ALIVE.read_text());print(m.second(0))"
    o=subprocess.run([sys.executable,'-W','ignore','-c',code],cwd=d,capture_output=True,text=True,timeout=40,env=env).stdout.split()
    subprocess.run(['taskkill','/PID',o[1],'/F'],capture_output=True,check=True)
    assert o[0]=='True' and o[2]=='False'
