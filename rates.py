"""Раз в неделю обновляет цифры жанров для main.py. Берёт открытые счётчики хештегов TikTok: сколько всего роликов и просмотров.
Работает обычный Edge без окна. Видео не скачиваются, вход не нужен. Покажет TikTok капчу или не ответит — остаются прежние цифры."""
import math, queue, sys, threading, time
from statistics import median
from urllib.parse import quote

from main import GENRES, RATES, read, write

THREADS, LIMIT, TRIES, DENY = 3, 600, 4, 15      # вкладок сразу, секунд на всё, попыток на хештег; столько отказов в самом начале — значит, TikTok сейчас не пускает


def snap(tags: list[str], limit: float = LIMIT, log=None) -> dict:
    """{хештег: [роликов, просмотров, время]}. Чего TikTok не отдал, того в ответе нет."""
    from playwright.sync_api import sync_playwright
    start, out, left, no, lock, q = time.time(), {}, [len(tags)], [0], threading.Lock(), queue.Queue()
    for t in tags:
        q.put((t, 1))

    def tab():
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, channel="msedge", args=["--mute-audio"])
            while left[0] > 0 and time.time() - start < limit:
                try:
                    t, k = q.get(timeout=1)
                except queue.Empty:
                    continue
                v, g = None, b.new_page()
                try:
                    g.route("**/*", lambda r: r.abort() if r.request.resource_type in ("image", "media", "font", "stylesheet") else r.continue_())
                    with g.expect_response(lambda r: "/api/challenge/detail" in r.url, timeout=20000) as w:
                        g.goto("https://www.tiktok.com/tag/" + quote(t), timeout=20000, wait_until="commit")
                    s = w.value.json()["challengeInfo"]["statsV2"]
                    v = [int(s["videoCount"]), int(s["viewCount"]), int(time.time())]
                except Exception:        # не открылась или пустой ответ — вернёмся к хештегу позже
                    pass
                try:
                    g.close()
                except Exception:
                    pass
                with lock:
                    if v and v[0] > 0 and v[1] > 0:
                        out[t] = v
                        left[0] -= 1
                    elif k < TRIES:
                        q.put((t, k + 1))
                        no[0] += 1
                        if not out and no[0] >= DENY:
                            left[0] = 0
                    else:
                        left[0] -= 1
                    if log:
                        log(f"{time.time() - start:.0f} с  {t}  {v or 'нет ответа'}")
            b.close()
    ts = [threading.Thread(target=tab) for _ in range(THREADS)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return out


def mean(x: list[float]) -> float:
    return math.exp(sum(map(math.log, x)) / len(x))


def count(new: dict, old: dict) -> dict:
    """Цифры по жанрам, тыс. просмотров: avg — на ролик за всё время; week — на новый ролик между двумя замерами,
    по медиане: у хештега, где удалили почти столько же, сколько выложили, деление даёт миллионы."""
    out = {}
    for g in GENRES:
        have = [t for t in g["tags"] if t in new]
        if not have:
            continue
        w = []
        for t in have:
            if t in old and new[t][2] - old[t][2] >= 3 * 86400:
                n, v = new[t][0] - old[t][0], new[t][1] - old[t][1]
                if n >= 20 and v > 0:    # у мелкого хештега мало новых роликов, а чистки TikTok уводят счётчик вниз
                    w.append(v / n)
        out[g["key"]] = {"avg": round(mean([new[t][1] / new[t][0] for t in have]) / 1000, 1), "week": round(median(w) / 1000, 1) if len(w) * 2 > len(g["tags"]) else None}
    return out


def main(log=None) -> bool:
    r = read(RATES, {})
    write(RATES, {**r, "try": time.time()})
    tags = [t for g in GENRES for t in g["tags"]]
    got = snap(tags, log=log)
    if len(got) < len(tags) * .8:        # собрал мало — цифры не трогаем, следующая попытка через сутки
        return False
    old = r.get("tags", {})
    # для «Сейчас» нужен снимок хотя бы трёхдневной давности: если цифры обновили раньше, сравниваем с тем же, что и в прошлый раз
    base = old if time.time() - max((v[2] for v in old.values()), default=0) >= 3 * 86400 else r.get("base", old)
    new = {**{t: v for t, v in old.items() if t in tags}, **got}      # чего не хватило, берём из прошлого замера, чтобы жанр не прыгал
    write(RATES, {"at": time.time(), "try": time.time(), "from": min((v[2] for v in base.values()), default=time.time()), "genres": count(new, base), "tags": new, "base": base or new})
    return True


def run():
    def say(s):
        try:
            print(s, flush=True)
        except OSError:                  # окно, которое показывало ход, закрыли
            pass
    say("Обновил" if main(say) else "TikTok отдал мало данных, цифры прежние")
