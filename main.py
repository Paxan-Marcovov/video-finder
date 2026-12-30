"""Поиск видео: ищет на YouTube ролики для вертикальных видео с двумя половинами экрана, проверяет и показывает ссылки во втором окне."""
import base64, ctypes, io, json, math, os, re, subprocess, sys, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

VERSION = "1.2.0"
EXE = getattr(sys, "frozen", False)                  # собрано в один exe
HERE = Path(sys.executable if EXE else __file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import yt_dlp
from PIL import Image, ImageChops, ImageStat
from rich import box
from rich.console import Console, Group
from rich.markup import escape
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table
from rich.text import Text

FOUND, MARKS, SET, TXT, ALIVE, SHOW, RATES = (HERE / n for n in ("найдено.json", "отметки.json", "настройки.json", "ссылки.txt", "окно.tmp", "показать.json", "жанры.json"))
DEFAULT = {"язык": "ru", "мин_просмотров": 100000, "мин_минут": 2, "макс_минут": 40, "только_свободные": False, "обновлять_цифры": True}
PER_RUN, CHECK, THREADS = 4, 18, 5     # запросов за раз, роликов на проверку, потоков
AUTO_HOURS = 6
WEEK, DAY = 7 * 86400, 86400           # цифры жанров обновляются раз в неделю; не вышло — новая попытка через сутки
BUILT = datetime(2026, 12, 29).timestamp()             # когда сделан замер, который лежит в коде
con = Console(highlight=False)

# avg — сколько тысяч просмотров в среднем у одного ролика жанра в мировом TikTok: счётчики хештегов tags (все просмотры ÷ все ролики), среднее геометрическое.
# Замер 29.12.2026. Свежие цифры раз в неделю кладёт рядом rates.py, см. genres().
GENRES = [
    dict(key="food", name="Еда и рецепты", avg=55, must=r"\bед[аыуеой]|рецепт|готов|кухн|блюд|мукбанг|mukbang|повар|остр[ыа]|вкус|food|cook",
         q=["пробую уличную еду", "готовлю на костре в лесу", "самая острая еда в мире", "мукбанг", "проверка рецептов из тиктока", "еда за 100 рублей и за 10000", "уличная еда азии", "приготовил гигантское блюдо"],
         tags=["cooking", "streetfood", "рецепты", "mukbang"]),
    dict(key="crime", name="Расследования и преступления", avg=49, must=r"расслед|ограбл|преступ|мошен|афер|побег|хакер|краж|украл|детектив|дело",
         q=["ограбление века история", "самый известный хакер история", "великий мошенник история", "побег из тюрьмы реальная история", "расследование громкое дело", "афера века документальный", "анимация преступление история"],
         tags=["truecrime", "truecrimestory", "crimestory", "unsolvedmysteries", "расследование"]),
    dict(key="funny", name="Смешная анимация и пародии", avg=47, must=r"аним|мульт|парод|animat",
         q=["смешная анимация", "анимация прикол", "мультик пародия", "анимация скетч юмор", "анимация жиза", "смешной мультик для взрослых авторский", "анимация типы людей", "анимация если бы"],
         tags=["familyguy", "southpark", "simpsons", "cartoon", "мультик", "funnyanimation"]),
    dict(key="story", name="Рисованные истории из жизни", avg=46, must=r"аним|мульт|рисов|animat",
         q=["анимация история из жизни", "анимация истории про работу", "случай из жизни анимация", "анимация истории школа", "анимация истории детство", "анимация про соседей история",
            "анимация армия истории", "анимация как я устроился на работу", "анимация лагерь истории", "анимация как меня обманули", "анимация отдых истории", "анимация друзья история"],
         tags=["animatedstories", "storyanimated", "storyanimation", "animatedstory", "анимация", "animacion"]),
    dict(key="diy", name="Самоделки и реставрация", avg=38, must=r"реставр|самодел|своими руками|восстан|сделал|построил|ремонт|из дерева|restor|\bdiy\b|wood",
         q=["реставрация старой машины", "реставрация ржавого инструмента", "сделал своими руками из дерева", "восстановил старый мотоцикл", "реставрация старинной вещи", "самоделка из металлолома", "восстановил заброшенный дом", "построил дом в лесу своими руками"],
         tags=["diy", "restoration", "woodworking", "лайфхаки"]),
    dict(key="scary", name="Страшные истории", avg=37, must=r"страш|жутк|ужас|хоррор|крип|мистик|horror|scary",
         q=["страшная история анимация", "страшные истории на реальных событиях анимация", "хоррор анимация история", "жуткие истории анимация", "страшилки мультфильм", "мистическая история анимация",
            "страшный случай в лесу анимация", "страшные истории ночью анимация"],
         tags=["scarystories", "horrorstories", "creepypasta", "horroranimation", "scarystory", "страшныеистории"]),
    dict(key="talk", name="Подкасты и интервью", avg=37, must=r"подкаст|интервью|выпуск|разговор|podcast|гост",
         q=["подкаст смешные истории", "интервью бывший заключенный", "подкаст комики истории", "интервью предприниматель как заработал", "подкаст истории из жизни", "интервью хакер"],
         tags=["podcastclips", "podcast", "подкаст", "interview", "интервью"]),
    dict(key="facts", name="Факты, страны, «что если»", avg=37, must=r"факт|стран|что если|что будет|почему|самы|как ",
         q=["что если анимация", "самые странные страны мира", "интересные факты анимация", "почему нельзя факты", "самая опасная страна в мире", "самые странные законы", "как устроена жизнь в стране", "что будет если анимация"],
         tags=["facts", "countries", "didyouknow", "факты", "geography", "whatif"]),
    dict(key="chall", name="Челленджи и эксперименты", avg=30, must=r"челлендж|эксперимент|выжи|часа|часов|дней|проверил|построил|последний|challenge",
         q=["24 часа челлендж", "выживание 7 дней эксперимент", "последний кто уйдет челлендж", "эксперимент что будет если", "построил своими руками за 100 дней", "проверил самые странные товары", "выжить неделю на 100 рублей"],
         tags=["mrbeast", "challenge", "24hourchallenge", "челлендж", "experiment", "survival"]),
    dict(key="blocks", name="Roblox и Minecraft", avg=26, must=r"roblox|роблокс|minecraft|майнкрафт|brawl|бравл",
         q=["майнкрафт 100 дней", "роблокс страшная история", "майнкрафт анимация", "роблокс прохождение", "майнкрафт выживание эксперимент", "майнкрафт мультик", "бравл старс приколы", "roblox истории"],
         tags=["roblox", "minecraft", "robloxstory", "minecraftanimation", "brawlstars"]),
    dict(key="games", name="Игры и хорроры", avg=12, must=r"игр|прохожд|хоррор|horror|\bgta|\bгта|gameplay|геймпл|\bбаг",
         q=["хоррор игра прохождение", "самые страшные игры", "смешные моменты в играх", "гта 5 моды приколы", "инди хоррор полное прохождение", "баги в играх приколы", "страшная игра на ночь", "гта 5 эксперимент"],
         tags=["gaming", "gta5", "horrorgame", "gamingclips"]),
    dict(key="calm", name="Залипалка для нижней половины", avg=29, must=r"satisf|gameplay|parkour|ramp|cutting|sand|slime|asmr|no copyright|free to use|залип|паркур", any_lang=True, long=True,
         q=["gta 5 mega ramp gameplay no copyright", "minecraft parkour gameplay no copyright", "satisfying video no copyright free to use", "soap cutting asmr no talking", "kinetic sand cutting satisfying",
            "subway surfers gameplay no copyright", "hydraulic press satisfying compilation", "slime mixing satisfying no talking"],
         tags=["satisfying", "soapcutting", "minecraftparkour", "subwaysurfers", "slime", "kineticsand", "hydraulicpress", "splitscreen"]),
]
# такие ролики TikTok режет или банит — не берём
BAN = re.compile(r"казино|casino|1x\s?bet|1хбет|мелбет|melbet|vavada|вавада|ставки на спорт|букмекер|18\+|порно|эротик|секс|суицид|самоубий|изнасил|расчлен|наркоти|войн[аеуы]\b|украин|путин|зеленск|\bСВО\b|мобилизац|теракт", re.I)
SKIP = re.compile(r"#shorts|\bshorts\b|трейлер|trailer|тизер|реакция на|смотрит|караоке|официальный клип|official video|прямой эфир|\bстрим\b", re.I)
AD = re.compile(r"erid|на правах рекламы|рекламодател|промокод", re.I)


class Blocked(Exception):
    pass


# ---------- файлы ----------
def read(f: Path, d):
    for _ in range(5):
        try:
            return json.loads(f.read_text("utf-8"))
        except FileNotFoundError:
            return d
        except (OSError, ValueError):
            time.sleep(.05)
    if f.exists():                       # файл испорчен: не затираем, откладываем в сторону
        try:
            os.replace(f, f.with_suffix(".испорчен"))
        except OSError:
            pass
    return d


def write(f: Path, d):
    t = f.with_suffix(".new")
    t.write_text(d if isinstance(d, str) else json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    for i in range(40):
        try:
            return os.replace(t, f)
        except PermissionError:          # второе окно как раз читает файл
            time.sleep(.05)
    raise OSError(f"не могу записать {f.name}")


def settings() -> dict:
    return {**DEFAULT, **read(SET, {})}


def alive(d=None, m=None) -> list[dict]:
    """Подходящие ролики без выложенных и убранных, новые сверху."""
    d, m = read(FOUND, {}) if d is None else d, read(MARKS, {}) if m is None else m
    return sorted((v for k, v in d.get("ok", {}).items() if k not in m), key=lambda v: (-v["run"], -v["score"]))


# ---------- проверка ----------
def num(n: float) -> str:
    return f"{n / 1e6:.1f} млн".replace(".", ",") if n >= 1e6 else f"{n / 1e3:.0f} тыс" if n >= 1e3 else str(int(n))


def clock(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def russian(title: str, lang: str | None) -> bool:
    if lang:
        return lang.lower().startswith("ru")
    return len(re.findall(r"[а-яё]", title.lower())) >= 5 and not re.search(r"[іїєґ]", title.lower())


def quick(e: dict, g: dict, s: dict) -> str:
    """Быстрый отсев по списку поиска, без открытия ролика. Пустая строка — годится."""
    t, dur = e.get("title") or "", e.get("duration") or 0
    if e.get("live_status") in ("is_live", "is_upcoming") or not dur:
        return "прямой эфир"
    if dur < s["мин_минут"] * 60:
        return "короткий"
    if dur > (180 if g.get("long") else s["макс_минут"]) * 60:
        return "слишком длинный"
    if (e.get("view_count") or 0) < s["мин_просмотров"]:
        return "мало просмотров"
    if SKIP.search(t):
        return "не тот формат"
    if BAN.search(t):
        return "тема опасна для TikTok"
    if s["язык"] == "ru" and not g.get("any_lang") and not russian(t, None):
        return "не на русском"
    return ""


def peaks(hm: list[dict] | None, dur: float) -> list[int]:
    """Самые пересматриваемые места ролика, не ближе 60 с друг к другу; первые 20 с не считаем, там пик у всех."""
    out = []
    for p in sorted(hm or [], key=lambda p: -p["value"]):
        a = p["start_time"]
        if 20 < a < dur - 15 and all(abs(a - b) > 60 for b in out):
            out.append(int(a))
        if len(out) == 3:
            break
    return sorted(out)


def fetch(url: str) -> bytes:
    for k in range(4):
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                return r.read()
        except OSError:
            if k == 3:
                raise


def picture(i: dict) -> tuple[float, bool] | None:
    """Насколько живая картинка (доля сменившихся кадров) и нет ли чёрных полос по бокам — по раскадровке YouTube."""
    sb = [f for f in i.get("formats") or [] if f.get("format_note") == "storyboard" and f.get("fragments") and (f.get("width") or 0) >= 80]
    if not sb:
        return None
    f = min(sb, key=lambda f: abs(f["width"] - 160))
    fr = f["fragments"]
    cells = []
    for x in {len(fr) // 3, len(fr) * 2 // 3}:
        im = Image.open(io.BytesIO(fetch(fr[x]["url"]))).convert("RGB")
        w, h = f["width"], f["height"]
        cells.append([im.crop((c * w, r * h, c * w + w, r * h + h)) for r in range(im.height // h) for c in range(im.width // w)])
    moved = total = side = seen = 0
    for sheet in cells:
        sheet = [c for c in sheet if sum(ImageStat.Stat(c).mean) > 12]      # пустые клетки в конце листа
        for a, b in zip(sheet, sheet[1:]):
            total += 1
            moved += sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3 > 9
        for c in sheet:
            seen += 1
            edge = [c.crop((0, 0, c.width // 8, c.height)), c.crop((c.width - c.width // 8, 0, c.width, c.height))]
            side += all(max(ImageStat.Stat(e).mean) < 8 and max(ImageStat.Stat(e).stddev) < 6 for e in edge)
    return (moved / total, side / seen > .8) if total >= 5 else None


def judge(i: dict, g: dict, s: dict, pic) -> tuple[str, dict]:
    """Полная проверка открытого ролика: (причина отказа, данные)."""
    t, d = i.get("title") or "", i.get("description") or ""
    tags = " ".join((i.get("tags") or [])[:25])
    views, likes, dur = i.get("view_count") or 0, i.get("like_count") or 0, i.get("duration") or 0
    w, h = i.get("width") or 0, i.get("height") or 0
    free = "creative commons" in (i.get("license") or "").lower()
    if i.get("age_limit"):
        return "18+", {}
    if (i.get("availability") or "public") != "public":
        return "закрыт", {}
    if BAN.search(t) or re.search(r"казино|casino|1x\s?bet|мелбет|melbet|vavada|букмекер", d, re.I):
        return "тема опасна для TikTok", {}
    if "Music" in (i.get("categories") or []):
        return "музыка", {}
    if not w or not h or w / h < 1.5:
        return "не горизонтальный", {}
    if max(h, w * 9 / 16) < 700:
        return "плохое качество", {}
    if s["язык"] == "ru" and not g.get("any_lang") and not russian(t, i.get("language")):
        return "не на русском", {}
    if g.get("must") and not re.search(g["must"], f"{t} {tags} {d[:300]}", re.I):
        return "не по теме", {}
    if s["только_свободные"] and not free:
        return "нет свободной лицензии", {}
    if pic and pic[1]:
        return "чёрные полосы по бокам", {}
    if pic and pic[0] < .25:
        return "картинка стоит на месте", {}
    try:
        age = max(1, (datetime.now() - datetime.strptime(i["upload_date"], "%Y%m%d")).days)
    except (KeyError, TypeError, ValueError):
        age = 365
    perday, like = views / age, likes / views if views else 0
    best = peaks(i.get("heatmap"), dur)
    score = min(40, 10 * math.log10(1 + perday / 10)) + min(20, like * 400) + 20 * (pic[0] if pic else .5) + (10 if best else 0) + (10 if age < 180 else 6 if age < 730 else 2)
    if views and likes and like < .01:
        score -= 10
    ad = bool(AD.search(d))
    return "", {"id": i["id"], "title": t, "url": f"https://youtu.be/{i['id']}", "channel": i.get("channel") or "", "genre": g["name"], "dur": dur, "views": views, "perday": round(perday), "like": round(like * 100, 1),
                "best": best, "free": free, "ad": ad, "live": round(pic[0] * 100) if pic else None, "score": max(1, min(100, round(score - 5 * ad)))}


# ---------- YouTube ----------
YT = {"quiet": True, "no_warnings": True, "noprogress": True, "skip_download": True, "socket_timeout": 4, "retries": 4, "extractor_retries": 3,
      "cachedir": str(HERE / "кэш"), "extractor_args": {"youtube": {"skip": ["hls", "dash", "translated_subs"]}}}
LOCAL = threading.local()


class Mute:
    debug = info = warning = error = staticmethod(lambda *_: None)


def ask(url: str, **o) -> dict:
    kind = "flat" if o else "full"       # у каждого потока свой загрузчик: соединение с YouTube не открывается заново на каждый ролик
    y = getattr(LOCAL, kind, None)
    if y is None:
        y = yt_dlp.YoutubeDL({**YT, "logger": Mute(), **o})
        setattr(LOCAL, kind, y)
    try:
        return y.extract_info(url, download=False) or {}
    except yt_dlp.utils.DownloadError as ex:
        if re.search(r"not a bot|429|too many requests|rate.?limit", str(ex), re.I):
            raise Blocked from ex
        raise


def filt(year: bool, long: bool) -> str:
    """Фильтр поиска YouTube: только видео, 4–20 минут (для залипалки длиннее 20), по желанию за последний год."""
    b = (b"\x08\x05" if year else b"") + b"\x10\x01" + (b"\x18\x02" if long else b"\x18\x03")
    return quote(base64.b64encode(b"\x12" + bytes([len(b)]) + b).decode())


def search(q: str, year: bool, long: bool) -> list[dict]:
    r = ask(f"https://www.youtube.com/results?search_query={quote(q)}&sp={filt(year, long)}", extract_flat=True, playlistend=40)
    return [e for e in r.get("entries") or [] if e and e.get("id")]


def look(e: dict, g: dict, s: dict) -> tuple[str, dict]:
    i = ask(f"https://www.youtube.com/watch?v={e['id']}")
    why, v = judge(i, g, s, None)
    if why:                              # картинку качаем только у тех, кто прошёл остальное
        return why, v
    try:
        pic = picture(i)
    except Exception:
        pic = None
    return judge(i, g, s, pic)


def bar() -> Progress:
    return Progress(SpinnerColumn(style="cyan"), TextColumn("[bold]{task.description:<30}"), BarColumn(34, complete_style="cyan", finished_style="green"), TextColumn("{task.completed:.0f} из {task.total:.0f}"),
                    TimeElapsedColumn(), console=con)


def scan(g: dict) -> tuple[int, dict, str]:
    """Один жанр: поиск → отсев → проверка. Возвращает (подошло, причины отказа, ошибка)."""
    s, d = settings(), read(FOUND, {})
    d.setdefault("ok", {}), d.setdefault("bad", {}), d.setdefault("turn", {})
    run, turn = int(time.time()), d["turn"].get(g["key"], 0)
    n = min(PER_RUN, len(g["q"]))
    qs = [(g["q"][(turn + k) % len(g["q"])], (turn // len(g["q"]) + k) % 2 == 0) for k in range(n)]
    why, cand, err, good = {}, {}, "", 0
    with bar() as p, ThreadPoolExecutor(THREADS) as ex:
        t = p.add_task("Ищу на YouTube", total=n)
        fails = 0
        for f in as_completed([ex.submit(search, q, y, bool(g.get("long"))) for q, y in qs]):
            try:
                for e in f.result():
                    cand.setdefault(e["id"], e)
            except Blocked:
                err = "YouTube временно просит подтвердить, что ты не робот. Подожди час и запусти снова."
            except Exception:
                fails += 1
            p.advance(t)
        if fails == n:
            err = "YouTube не ответил. Проверь интернет или VPN."
        total, todo = len(cand), []
        for k, e in cand.items():
            if k in d["ok"] or k in d["bad"]:
                why["уже проверял раньше"] = why.get("уже проверял раньше", 0) + 1
                continue
            w = quick(e, g, s)
            if w:
                why[w] = why.get(w, 0) + 1
            else:
                todo.append(e)
        todo.sort(key=lambda e: -(e.get("view_count") or 0))
        if len(todo) > CHECK:
            why["оставил на следующий раз"] = len(todo) - CHECK
            todo = todo[:CHECK]
        if todo and not err:
            t = p.add_task("Проверяю каждый ролик", total=len(todo))
            stop, robot = threading.Event(), 0

            def one(e):
                return None if stop.is_set() else look(e, g, s)
            fs = {ex.submit(one, e): e for e in todo}
            try:
                for f in as_completed(fs):
                    e, r = fs[f], None
                    try:
                        r = f.result()
                    except Blocked:      # один-два отказа бывают случайно, три — значит, правда просит подождать
                        robot += 1
                        why["не открылся"] = why.get("не открылся", 0) + 1
                        if robot < 3:
                            p.advance(t)
                            continue
                        stop.set()
                        err = "YouTube временно просит подтвердить, что ты не робот. Подожди час и запусти снова."
                    except Exception:
                        why["не открылся"] = why.get("не открылся", 0) + 1
                    p.advance(t)
                    if not r:
                        continue
                    if r[0]:
                        why[r[0]] = why.get(r[0], 0) + 1
                        if r[0] not in ("не на русском", "нет свободной лицензии"):    # зависит от настроек — не запоминаем
                            d["bad"][e["id"]] = r[0]
                        continue
                    good += 1
                    d["ok"][e["id"]] = {**r[1], "run": run}
                    save(d)
                    v = r[1]
                    p.console.print(f"  [green]+[/] [bold]{v['score']:>3}[/]  {escape(v['title'][:70])}  [dim]{clock(v['dur'])} · {num(v['views'])}[/]")
            except KeyboardInterrupt:    # Ctrl+C: то, что уже найдено, сохраняем
                stop.set()
                save(d)
                raise
    if not err:
        d["turn"][g["key"]] = turn + n
    save(d)
    return good, {"_всего": total, **why}, err


def save(d: dict):
    write(FOUND, d)
    a = alive(d)
    write(TXT, "\n".join(f"{v['url']}   {v['score']}/100   {clock(v['dur'])}   {v['genre']}   {v['title']}" for v in a) + "\n")


# ---------- второе окно: только ссылки ----------
def show(ids: list[str], clear: bool = False) -> bool:
    """Отдать ссылки второму окну и открыть его. Вызывается, когда все проверки закончены."""
    if not ids:
        return False
    write(SHOW, {"ids": ids, "clear": clear})
    second()
    return True


def urls() -> tuple[list[str], bool]:
    j, ok = read(SHOW, {}), read(FOUND, {}).get("ok", {})
    return [ok[k]["url"] for k in j.get("ids", []) if k in ok] if j else [v["url"] for v in alive()], bool(j.get("clear"))


def links():
    title("Ссылки на видео")
    old, beat, first = None, 0.0, True
    print("\x1b[?25l", end="")
    while True:
        if time.time() - beat > 2:
            beat = time.time()
            try:
                ALIVE.write_text(str(os.getpid()))
            except OSError:
                pass
        stamp = SHOW.stat().st_mtime_ns if SHOW.exists() else 0
        if stamp != old:                 # закончился новый поиск — дописываем ссылки ниже прошлых
            old = stamp
            a, clear = urls()
            if clear:
                os.system("cls")
            print(("" if first or clear else "\n") + "\n".join(a), flush=True)
            first = False
        time.sleep(.3)


def second(look: int = 1) -> bool:
    """Открыть окно со ссылками, если оно ещё не открыто."""
    try:
        if time.time() - ALIVE.stat().st_mtime < 6:
            return False
    except OSError:
        pass
    si = subprocess.STARTUPINFO()
    si.dwFlags, si.wShowWindow = subprocess.STARTF_USESHOWWINDOW, look
    subprocess.Popen([sys.executable, "links"] if EXE else [sys.executable, str(HERE / "main.py"), "links"], creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=si, cwd=HERE)
    return True


# ---------- первое окно ----------
def title(s: str):
    ctypes.windll.kernel32.SetConsoleTitleW(s)


def genres() -> list[dict]:
    """Жанры с последними цифрами: сильные сверху, залипалка всегда в конце."""
    r = read(RATES, {}).get("genres", {})
    return sorted(({**g, "week": None, **r.get(g["key"], {})} for g in GENRES), key=lambda g: (g["key"] == "calm", -g["avg"]))


def count_rates(**k) -> subprocess.Popen:
    """Замер идёт отдельным невидимым процессом: он не мешает и не закрывается вместе с окном."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYINSTALLER_RESET_ENVIRONMENT": "1"}    # exe распакует себе свою копию, иначе закрытое окно унесёт её с собой
    return subprocess.Popen([sys.executable, "rates"] if EXE else [sys.executable, "-W", "ignore", str(HERE / "main.py"), "rates"], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS, env=env, cwd=HERE, **k)


def fresh() -> bool:
    """Цифрам больше недели — обновить их."""
    r, now = read(RATES, {}), time.time()
    if not settings()["обновлять_цифры"] or now - r.get("at", BUILT) < WEEK or now - r.get("try", 0) < DAY:
        return False
    count_rates(stdout=subprocess.DEVNULL)
    return True


def refresh():
    """Обновить цифры по кнопке. Считает отдельный процесс, здесь только ход: закрыть окно можно, он доделает."""
    r, now = read(RATES, {}), time.time()
    if r.get("try", 0) > r.get("at", 0) and now - r["try"] < 660:
        return con.input("\n  Проверка уже идёт или только что не удалась. Подожди минут десять. Enter: назад ")
    p = count_rates(stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    con.print("\n  Проверяю цифры в TikTok, около 6 минут. Ctrl+C: назад в меню, проверка закончится сама.\n")
    last = ""
    try:
        with bar() as b:
            t = b.add_task("Хештеги", total=sum(len(g["tags"]) for g in GENRES))
            for last in p.stdout:
                if "[" in last:
                    b.advance(t)
    except KeyboardInterrupt:
        return
    p.wait()
    con.input(f"\n  {'Готово, цифры в меню новые.' if last.startswith('Обновил') else 'TikTok отдал мало данных или не нашёлся браузер Edge. Цифры остались прежними.'} Enter: назад ")


def home(gs: list[dict]) -> Group:
    s, a, r = settings(), alive(), read(RATES, {})
    week, top = any(g["week"] for g in gs), max(g["avg"] for g in gs)
    t = Table(box=box.ROUNDED, border_style="cyan", header_style="bold", padding=(0, 1))
    t.add_column("№", justify="right", style="bold cyan")
    t.add_column("Жанр", min_width=32)
    t.add_column("Сила в мире")
    t.add_column("Просмотров на ролик", justify="right")
    if week:
        t.add_column("Сейчас", justify="right")
    t.add_column("Нашёл", justify="right")
    for n, g in enumerate(gs, 1):
        if g["key"] == "calm":
            t.add_section()
        k = max(1, round(10 * g["avg"] / top))
        c = "green" if k >= 8 else "yellow" if k >= 5 else "white"
        t.add_row(str(n), g["name"], f"[{c}]{'█' * k}[/][bright_black]{'░' * (10 - k)}[/]", f"{g['avg']:.0f} тыс", *([f"{g['week']:.0f} тыс" if g["week"] else "·"] if week else []), str(sum(v["genre"] == g["name"] for v in a) or "·"))
    lang = "русский" if s["язык"] == "ru" else "любой"
    return Group(Text.from_markup(f"\n  [bold cyan]ПОИСК ВИДЕО[/] [dim]{VERSION}   YouTube → проверка → ссылки во втором окне[/]\n"), t,
                 Text.from_markup(f"  [dim]В среднем у одного ролика жанра в мировом TikTok, замер {datetime.fromtimestamp(r.get('at', BUILT)):%d.%m.%Y}" + (f". Сейчас: на новый ролик с {datetime.fromtimestamp(r['from']):%d.%m}" if week else "") + "[/]"),
                 Text.from_markup(f"  [dim]Язык: {lang} · от {num(s['мин_просмотров'])} просмотров · {s['мин_минут']}–{s['макс_минут']} мин" + (" · только свободная лицензия" if s["только_свободные"] else "") + "[/]\n"),
                 Text.from_markup("  [green]1[/] или [green]1 3[/] искать жанры   [green]Enter[/] лучшие три   [green]т[/] своя тема   [green]а[/] искать самому каждые 6 часов\n  [green]с[/] все ссылки сразу     [green]н[/] настройки   [green]о[/] обновить цифры   [green]в[/] выход"))


def work(gs: list[dict]) -> int:
    n, was = 0, set(read(FOUND, {}).get("ok", {}))
    for g in gs:
        con.print(f"\n  [bold cyan]{escape(g['name'])}[/]")
        good, why, err = scan(g)
        n += good
        total = why.pop("_всего")
        con.print(f"  Нашёл {total}, [bold green]подошло {good}[/]" + ("" if not why else "   [dim]не взял: " + ", ".join(f"{k} {v}" for k, v in sorted(why.items(), key=lambda x: -x[1])) + "[/]"))
        if err:
            con.print(f"  [yellow]{err}[/]")
            break
    if show([v["id"] for v in sorted(alive(), key=lambda v: -v["score"]) if v["id"] not in was]):
        con.print(f"\n  [bold green]Проверка закончена.[/] Ссылок: {n}, они во втором окне.")
    else:
        con.print("\n  Новых роликов не нашлось. Запусти ещё раз: запросы каждый раз другие.")
    return n


def topic():
    q = con.input("\n  Что искать? Например: [dim]анимация про такси[/]\n  > ").strip()
    if len(q) < 3:
        return
    work([dict(key="own:" + q.lower(), name=q[:32], avg=0, must="", q=[q, q])])
    pause()


def pause():
    con.input("\n  Enter: назад ")


def setup():
    while True:
        s = settings()
        con.clear()
        con.print(Panel.fit(f"[cyan]1[/] Язык: [bold]{'русский' if s['язык'] == 'ru' else 'любой'}[/]\n[cyan]2[/] Просмотров не меньше: [bold]{s['мин_просмотров']}[/]\n[cyan]3[/] Длина, минут: [bold]{s['мин_минут']}–{s['макс_минут']}[/]\n"
                            f"[cyan]4[/] Только со свободной лицензией: [bold]{'да' if s['только_свободные'] else 'нет'}[/]\n[cyan]5[/] Обновлять цифры жанров раз в неделю: [bold]{'да' if s['обновлять_цифры'] else 'нет'}[/]", title="Настройки", border_style="cyan", padding=(1, 3)))
        c = con.input("\n  Номер, чтобы поменять. Enter: назад\n  > ").strip()
        if not c:
            return
        try:
            if c == "1":
                s["язык"] = "any" if s["язык"] == "ru" else "ru"
            elif c == "2":
                s["мин_просмотров"] = max(0, int(con.input("  Сколько просмотров? > ").replace(" ", "")))
            elif c == "3":
                a, b = (int(x) for x in re.findall(r"\d+", con.input("  От и до, например 2 40 > "))[:2])
                if not 0 < a < b:
                    raise ValueError
                s["мин_минут"], s["макс_минут"] = a, b
            elif c == "4":
                s["только_свободные"] = not s["только_свободные"]
            elif c == "5":
                s["обновлять_цифры"] = not s["обновлять_цифры"]
            write(SET, s)
        except ValueError:
            con.input("  Не понял число. Enter: ещё раз ")


def auto():
    try:
        while True:
            if work(genres()[:3]):
                print("\a", end="")
            con.print(f"\n  Следующий поиск в {datetime.fromtimestamp(time.time() + AUTO_HOURS * 3600):%H:%M}. Окно можно свернуть. Остановить: Ctrl+C")
            time.sleep(AUTO_HOURS * 3600)
    except KeyboardInterrupt:
        pass


def main():
    title("Поиск видео")
    os.system("mode con cols=112 lines=38 >nul 2>nul")
    fresh()
    while True:
        gs = genres()                    # номера берём из того списка, который на экране: цифры могут обновиться, пока меню открыто
        con.clear()
        con.print(home(gs))
        c = con.input("\n  > ").strip().lower()
        try:
            if c in ("в", "d", "q", "0", "выход"):
                return
            if c in ("с", "c"):
                con.input("  Все найденные ссылки во втором окне. Enter " if show([v["id"] for v in alive()], True) else "  Ссылок пока нет, сначала запусти поиск. Enter ")
            elif c in ("н", "y"):
                setup()
            elif c in ("т", "n"):
                topic()
            elif c in ("а", "a", "f"):
                auto()
            elif c in ("о", "o", "j"):
                refresh()
            elif not c:
                work(gs[:3])
                pause()
            else:
                ns = [int(x) for x in re.findall(r"\d+", c)]
                if ns and all(1 <= n <= len(gs) for n in ns):
                    work([gs[n - 1] for n in dict.fromkeys(ns)])
                    pause()
                else:
                    con.input("  Не понял. Напиши номер жанра, например 1. Enter ")
        except KeyboardInterrupt:
            con.input("\n  Остановил. Найденное сохранено, показать: с. Enter: назад ")


if __name__ == "__main__":
    for x in (sys.stdout, sys.stderr):
        if hasattr(x, "reconfigure"):
            x.reconfigure(encoding="utf-8", errors="replace")
    try:
        if sys.argv[1:] == ["rates"]:
            sys.modules["main"] = sys.modules["__main__"]
            import rates
            rates.run()
        else:
            links() if sys.argv[1:] == ["links"] else main()
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        if sys.argv[1:] == ["links"]:
            ALIVE.unlink(missing_ok=True)
