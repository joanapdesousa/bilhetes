"""Robô que lê a programação dos seis cinemas e grava data/sessoes.json.

Corre todos os dias no GitHub Actions. Se um cinema falhar, mantém a última
programação boa desse cinema, para a app nunca ficar vazia.
"""
import datetime as dt
import html
import json
import re
import sys
import traceback
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "data" / "sessoes.json"
DIAS = 14  # quantos dias para a frente mostrar
HOJE = dt.datetime.now(ZoneInfo("Europe/Lisbon")).date()
LIMITE = HOJE + dt.timedelta(days=DIAS)

S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (bilhetes; programacao de cinema)"
MESES = {m: i + 1 for i, m in enumerate(
    "jan fev mar abr mai jun jul ago set out nov dez".split())}
MESES_LONGOS = {m: i + 1 for i, m in enumerate(
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split())}


def get(url, **kw):
    r = S.get(url, timeout=30, **kw)
    r.raise_for_status()
    if "charset" not in r.headers.get("content-type", "").lower():
        r.encoding = "utf-8"
    return r


def sopa(url):
    return BeautifulSoup(get(url).text, "html.parser")


def limpo(t):
    return re.sub(r"\s+", " ", html.unescape(t or "")).strip()


def curto(t, n=420):
    t = limpo(t)
    return t if len(t) <= n else t[: t.rfind(" ", 0, n - 1)] + "…"


PEQUENAS = {"de", "da", "do", "das", "dos", "e", "a", "o", "as", "os", "em", "no", "na", "um", "uma", "com", "por", "para"}


def titulo_bonito(t):
    if not t.isupper():
        return t
    p = t.title().split(" ")
    return " ".join(w.lower() if i and w.lower() in PEQUENAS else w for i, w in enumerate(p))


def ano_para(dia, mes):
    """Datas sem ano: escolhe o ano que fica mais perto de hoje."""
    d = dt.date(HOJE.year, mes, dia)
    if d < HOJE - dt.timedelta(days=60):
        d = dt.date(HOJE.year + 1, mes, dia)
    return d


def dentro(d):
    return HOJE <= d <= LIMITE


class Coletor:
    def __init__(self, antigo):
        self.filmes = {}
        self.sessoes = []
        self.cartaz = []
        self.antigo_filmes = antigo.get("filmes", {})

    def filme(self, chave, **dados):
        f = self.filmes.setdefault(chave, {"titulo": "", "realizador": "", "sinopse": "",
                                           "cartaz": "", "info": [], "url": ""})
        for k, v in dados.items():
            if v:
                f[k] = v
        return chave

    def sinopse_em_cache(self, chave):
        return self.antigo_filmes.get(chave, {}).get("sinopse", "")

    def sessao(self, cinema, data, hora, chave, extra=""):
        if dentro(data):
            self.sessoes.append({"cinema": cinema, "data": data.isoformat(),
                                 "hora": hora, "filme": chave, "extra": extra})


# ---------- Nimas (Medeia Filmes) ----------
def nimas(c):
    url = "https://medeiafilmes.com/cinemas/cinema-medeia-nimas"
    s = sopa(url)
    data = None
    vistos = set()
    for n in s.find_all(True):
        if not n.find(True) and re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", n.get_text(strip=True)):
            d, m, a = map(int, n.get_text(strip=True).split("."))
            data = dt.date(a, m, d)
        if "schedule-group" in (n.get("class") or []) and data:
            linha = n.find_parent(class_="grid--no-wrap")
            hora = limpo(linha.select_one(".schedule-designation h3").get_text()) if linha else ""
            a = n.select_one("h3 a")
            if not a or not hora:
                continue
            k = (data, hora, a["href"])
            if k in vistos:
                continue
            vistos.add(k)
            img = n.select_one(".object-image")
            cartaz = img.get("data-src", "") if img else ""
            if not cartaz and img and "url(" in img.get("style", ""):
                cartaz = re.search(r"url\(['\"]?([^'\")]+)", img["style"]).group(1)
            textos = [limpo(t.get_text()) for t in n.select(".t-text")]
            textos = [t for t in textos if t]
            real = next((t[3:] for t in textos if t.startswith("de ")), "")
            info = [t for t in textos if not t.startswith("de ") and not t.startswith("estreia ")]
            chave = "nimas:" + a["href"].rstrip("/").split("/")[-1]
            c.filme(chave, titulo=limpo(a.get_text()), realizador=real, cartaz=cartaz,
                    info=info, url=a["href"])
            c.sessao("nim", data, hora, chave)
    for chave, f in c.filmes.items():
        if chave.startswith("nimas:") and not f["sinopse"]:
            f["sinopse"] = c.sinopse_em_cache(chave)
            if not f["sinopse"]:
                try:
                    p = sopa(f["url"]).select_one(".t-text-body--smaller.l-margin-top-small")
                    f["sinopse"] = curto(p.get_text()) if p else ""
                except Exception:
                    pass


# ---------- Cinemateca ----------
def cinemateca(c):
    base = "https://www.cinemateca.pt/Programacao.aspx"
    s = sopa(base)
    ciclos = {urljoin(base, a["href"]) for a in s.select('a[href*="ciclo="]') if "id=" not in a["href"]}
    paginas = [s] + [sopa(u) for u in sorted(ciclos)]
    vistos = set()
    for pg in paginas:
        for a in pg.select('a[href*="id="]'):
            bloco = a.select_one(".infoDate")
            titulo = a.select_one(".infoTitle")
            if not bloco or not titulo:
                continue
            m = re.match(r"(\d{2})/(\d{2})/(\d{4}),\s*(\d{1,2})h(\d{2})\s*\|?\s*(.*)", limpo(bloco.get_text()))
            if not m:
                continue
            d = dt.date(int(m[3]), int(m[2]), int(m[1]))
            hora = f"{int(m[4]):02d}:{m[5]}"
            sid = re.search(r"id=(\d+)", a["href"])[1]
            if sid in vistos or not dentro(d):
                continue
            vistos.add(sid)
            biblio = [limpo(b.get_text()) for b in a.select(".infoBiblio")]
            ciclo = next((b.replace("Ciclo ", "", 1) for b in biblio if b.startswith("Ciclo")), "")
            real = next((b[3:] for b in biblio if b.startswith("de ")), "")
            ficha = next((b for b in biblio if re.search(r"\d{4}\s*-\s*\d+\s*min", b)), "")
            chave = "cinemateca:" + sid
            url = urljoin(base, a["href"])
            tt = limpo(titulo.get_text())
            tt = tt.title() if tt.isupper() else tt
            if len(tt) > 90:
                tt = tt[: tt.rfind(" ", 0, 88)] + "…"
            c.filme(chave, titulo=tt,
                    realizador=real, info=[x for x in [ficha, ciclo, m[6]] if x], url=url)
            c.sessao("cin", d, hora, chave)
            if not c.filmes[chave]["sinopse"]:
                sin = c.sinopse_em_cache(chave)
                if not sin:
                    try:
                        bl = [b for b in sopa(url).select(".infoDetail") if "hide" not in b.get("class", [])]
                        det = bl[0].select(".infoText") if bl else []
                        sin = curto(det[-1].get_text()) if len(det) > 1 else ""
                    except Exception:
                        sin = ""
                c.filmes[chave]["sinopse"] = sin


# ---------- Cinema Ideal (o site deles falha; usamos o filmSPOT) ----------
DIAS_SEMANA = {"segunda": 0, "terça": 1, "terca": 1, "quarta": 2, "quinta": 3,
               "sexta": 4, "sábado": 5, "sabado": 5, "domingo": 6}


def ideal(c):
    """Programação da sala, publicada pelo próprio Ideal em cinemaidealemcasa.pt."""
    base = "https://www.cinemaidealemcasa.pt/no-cinema/"
    s = sopa(base)
    for caixa in s.select("[data-movie-title]"):
        nome = caixa.select_one(".nome_filme_em_cartaz")
        if not nome:
            continue
        horarios = " | ".join(limpo(b.get_text()) for b in caixa.select(".info_link"))
        partes = re.findall(r"(segunda|ter[çc]a|quarta|quinta|sexta|s[áa]bado|domingo)\s+([\d:\s]+)(\*[^|]*)?", horarios, re.I)
        if not partes:
            continue
        titulo = titulo_bonito(limpo(nome.get_text()))
        real = caixa.select_one(".nome_realizador_em_cartaz")
        img = caixa.select_one("img")
        info = next((a["href"] for a in caixa.select("a[href]") if "INFO" in a.get_text()), base)
        chave = "ideal:" + caixa["data-movie-title"]
        c.filme(chave, titulo=titulo, realizador=limpo(real.get_text()) if real else "",
                cartaz=(img.get("src") if img else ""), url=info)
        for dia_nome, horas, nota in partes:
            alvo = DIAS_SEMANA[dia_nome.lower()]
            d = HOJE + dt.timedelta(days=(alvo - HOJE.weekday()) % 7)
            for hora in re.findall(r"\d{1,2}:\d{2}", horas):
                c.sessao("ide", d, hora.zfill(5), chave, limpo((nota or "").strip("* ")).capitalize())
        if not c.filmes[chave]["sinopse"]:
            sin = c.sinopse_em_cache(chave)
            if not sin and info != base:
                try:
                    m = sopa(info).select_one('meta[property="og:description"]')
                    sin = curto(m["content"]) if m else ""
                    if sin.lower().startswith("distribuidora"):
                        sin = ""
                except Exception:
                    sin = ""
            c.filmes[chave]["sinopse"] = sin
    if not c.sessoes:
        ideal_filmspot(c)


def ideal_filmspot(c):
    base = "https://filmspot.pt/cinema/cinema-ideal-91/"
    s = sopa(base)
    for h3 in s.select("h3.cinemaFilme"):
        a = h3.find("a")
        caixa = h3.parent
        titulo = re.sub(r"\s*\(\d{4}\)$", "", limpo(a.get_text()))
        titulo = titulo.split(" / ")[0]
        url = urljoin(base, a["href"])
        img = caixa.select_one("img.cinemaFilmePoster")
        chave = "ideal:" + a["href"].strip("/").split("/")[-1]
        c.filme(chave, titulo=titulo, url=url,
                cartaz=(img["src"].replace("/thumb/", "/big/") if img else ""))
        for tr in caixa.select("table.cinemaTabelaSessoes tr"):
            dia = tr.select_one(".cinemaCartazDia")
            if not dia:
                continue
            dd, mm = limpo(dia.get_text()).split()
            d = ano_para(int(dd), MESES[mm.lower()[:3]])
            for td in tr.find_all("td"):
                for hora in re.findall(r"\d{1,2}:\d{2}", td.get_text()):
                    c.sessao("ide", d, hora.zfill(5), chave)
        if not c.filmes[chave]["sinopse"]:
            sin = c.sinopse_em_cache(chave)
            if not sin:
                try:
                    p = sopa(url)
                    m = p.select_one('meta[property="og:description"]')
                    sin = curto(m["content"]) if m else ""
                except Exception:
                    sin = ""
            c.filmes[chave]["sinopse"] = sin


# ---------- São Jorge ----------
NAO_FILMES = re.compile(r"night live|stand.?up|concerto|tour|unplugged|comedy|terapia", re.I)


def sao_jorge(c):
    base = "https://cinemasaojorge.pt/programacao/"
    s = sopa(base)
    for art in s.select("article.card"):
        titulo = limpo(art.get("aria-label", ""))
        if not titulo or NAO_FILMES.search(titulo):
            continue
        data_el = art.select_one('[aria-label="Data da sessão"]')
        hora_el = art.select_one('[aria-label="Horário do evento"]')
        if not data_el or not hora_el:
            continue
        m = re.search(r"(\d{1,2}) de (\w+)", limpo(data_el.get_text()))
        if not m or m[2].lower() not in MESES_LONGOS:
            continue
        d = ano_para(int(m[1]), MESES_LONGOS[m[2].lower()])
        hora = re.search(r"\d{1,2}:\d{2}", hora_el.get_text())
        a = art.select_one("a[href]")
        img = art.select_one("img")
        dur = art.select_one('[aria-label="Duração do evento"]')
        partes = [p.strip() for p in titulo.split("|")]
        nome = partes[0].title() if partes[0].isupper() else partes[0]
        chave = "saojorge:" + a["href"].strip("/").split("/")[-1]
        info = [x for x in [limpo(dur.get_text()).replace("' minutos", " min") if dur else "",
                            partes[1].title() if len(partes) > 1 else ""] if x]
        c.filme(chave, titulo=nome, url=a["href"], info=info,
                cartaz=(img.get("src") if img else ""))
        if hora:
            c.sessao("sjo", d, hora[0].zfill(5), chave)
        if not c.filmes[chave]["sinopse"]:
            sin = c.sinopse_em_cache(chave)
            if not sin:
                try:
                    p = sopa(a["href"])
                    ps = [limpo(x.get_text()) for x in p.select(".page_content p")]
                    sin = curto(" ".join(x for x in ps if x)) if ps else ""
                except Exception:
                    sin = ""
            c.filmes[chave]["sinopse"] = sin


# ---------- Batalha ----------
def batalha(c):
    base = "https://www.batalhacentrodecinema.pt/calendario/"
    s = sopa(base)
    for card in s.select('[data-bl-name="Program"]'):
        folhas = [limpo(e.get_text()) for e in card.find_all(True) if not e.find(True)]
        folhas = [f for f in folhas if f and "lorem ipsum" not in f.lower()]
        hora = next((f for f in folhas if re.fullmatch(r"\d{1,2}:\d{2}", f)), None)
        tipo = folhas[-1] if folhas else ""
        if not hora or tipo.lower() != "filme":
            continue
        i_dia = next(i for i, f in enumerate(folhas) if re.fullmatch(r"\d{1,2}", f))
        dia, mes = int(folhas[i_dia]), folhas[i_dia + 1].lower()[:3]
        if mes not in MESES:
            continue
        d = ano_para(dia, MESES[mes])
        titulo = folhas[0]
        real = folhas[1] if i_dia > 1 else ""
        a = card.select_one("a[href]")
        img = card.select_one("img")
        url = urljoin("https://www.batalhacentrodecinema.pt/", a["href"]) if a else base
        chave = "batalha:" + (a["href"].strip("/").split("/")[-1] if a else titulo)
        cartaz = (img.get("data-src") or "") if img else ""
        c.filme(chave, titulo=titulo, realizador=real, url=url, cartaz=cartaz)
        c.sessao("bat", d, hora.zfill(5), chave)
        if not c.filmes[chave]["sinopse"]:
            sin = c.sinopse_em_cache(chave)
            if not sin:
                try:
                    p = sopa(url)
                    ps = [limpo(x.get_text()) for x in p.find_all("p")]
                    ps = [x for x in ps if "lorem ipsum" not in x.lower()]
                    sin = curto(max(ps, key=len)) if ps else ""
                except Exception:
                    sin = ""
            c.filmes[chave]["sinopse"] = sin


# ---------- Trindade ----------
def trindade(c):
    base = "https://cinematrindade.pt/pt/programacao?viewBy=day"
    texto = get(base).text
    m = re.search(r'id="__NUXT_DATA__"[^>]*>(.*?)</script>', texto, re.S)
    lista = json.loads(m[1])
    filmes = {}
    for x in lista:
        if isinstance(x, str) and '"sessions"' in x and x.lstrip().startswith(("{", "[")):
            try:
                o = json.loads(x)
            except ValueError:
                continue
            for f in (o if isinstance(o, list) else [o]):
                if isinstance(f, dict) and f.get("sessions"):
                    filmes[f["id"]] = f
    api = "https://api.cinematrindade.pt/wp-json/wp/v2/"
    for f in filmes.values():
        chave = "trindade:" + f["slug"]
        real = ""
        try:
            nomes = [get(f"{api}directors/{i}").json()["title"]["rendered"] for i in f.get("directors") or []]
            real = limpo(" & ".join(nomes))
        except Exception:
            pass
        cartaz = c.antigo_filmes.get(chave, {}).get("cartaz", "")
        if not cartaz and f.get("main_image"):
            try:
                cartaz = get(f"{api}media/{f['main_image']}").json()["source_url"]
            except Exception:
                pass
        info = [x for x in [f"{f['runtime']} min" if f.get("runtime") else "",
                            (f.get("classification") or "").upper().replace("M", "M/", 1)] if x]
        sin = BeautifulSoup(f.get("synopsis") or "", "html.parser").get_text(" ")
        c.filme(chave, titulo=limpo(f["title"]), realizador=real, sinopse=curto(sin),
                cartaz=cartaz, info=info, url="https://cinematrindade.pt/pt/filmes/" + f["slug"])
        for s in f["sessions"]:
            if s.get("status") not in (None, "scheduled"):
                continue
            d = dt.date.fromisoformat(s["date"])
            extra = "Esgotado" if s.get("ticketsAvailable") == 0 else ""
            c.sessao("tri", d, s["time"]["start"], chave, extra)


# ---------- NOS Colombo, sala IMAX ----------
COLOMBO = "e0ea3044-4a1b-46b1-bca2-69fd8eae16d7"


def nos(c):
    base = "https://www.cinemas.nos.pt"
    gq = base + "/graphql/execute.json/cinemas/"
    filmes = {}
    for q in ("getMoviesByFormat;format=imax", "getMoviesInTheatersBigBanner"):
        try:
            for f in get(gq + q).json()["data"]["movieList"]["items"]:
                filmes.setdefault(f.get("aggregateformatnumber") or f["uuid"], f)
        except Exception:
            traceback.print_exc()
    for agg, f in filmes.items():
        try:
            j = get(base + "/bin/cinemas/render/getMovieSessions.getMovieSessionsAggregator.json",
                    params={"aggregateMovieId": agg}).json()
        except Exception:
            continue
        sess = []
        for d in j.get("days") or []:
            for t in d.get("theaters") or []:
                if t.get("theaterId") != COLOMBO:
                    continue
                for x in t.get("sessions") or []:
                    if (x.get("format") or "").lower() != "imax" and "imax" not in (x.get("description") or "").lower():
                        continue
                    data = dt.date.fromisoformat(x["operationalDate"][:10])
                    hora = x["time"][:5]
                    if hora < "05:00":  # sessões depois da meia-noite contam para o dia seguinte
                        data += dt.timedelta(days=1)
                    sess.append((data, hora))
        if not sess:
            continue
        titulo = limpo(re.sub(r"\s*\((VP|VO|IMAX|4DX|3D)[^)]*\)\s*$", "", f.get("aggregatetitle") or f["title"], flags=re.I))
        chave = "nos:" + agg
        url = urljoin(base, f.get("detailurl") or "/filmes")
        img = (f.get("portraitimages") or {}).get("path") or ""
        cls = (f.get("classification") or "").upper()
        info = [x for x in ["IMAX", f"{f['duration']} min" if f.get("duration") else "",
                            cls.replace("M", "M/", 1) if cls.startswith("M") else ""] if x]
        sx = f.get("synopsis") or ""
        if isinstance(sx, dict):
            sx = sx.get("plaintext") or sx.get("html") or ""
        sin = curto(BeautifulSoup(str(sx), "html.parser").get_text(" ")) or c.sinopse_em_cache(chave)
        if not sin:
            try:
                b = sopa(url).select_one(".movie-detail__content__synopsis")
                if b:
                    for lab in b.select(".label"):
                        lab.decompose()
                    sin = curto(b.get_text(" "))
            except Exception:
                sin = ""
        c.filme(chave, titulo=titulo, realizador=limpo((f.get("director") or "").replace(", ", " & ")),
                cartaz=("https:" + img) if img.startswith("//") else img, info=info, url=url, sinopse=sin)
        for data, hora in sorted(set(sess)):
            c.sessao("nos", data, hora, chave)

CINEMAS = {"cin": cinemateca, "ide": ideal, "nim": nimas, "sjo": sao_jorge,
           "bat": batalha, "tri": trindade, "nos": nos}


def main():
    antigo = json.loads(SAIDA.read_text("utf-8")) if SAIDA.exists() else {}
    estado = antigo.get("estado", {})
    filmes, sessoes = {}, []
    cartaz = {}
    falhas = 0
    for cid, fn in CINEMAS.items():
        c = Coletor(antigo)
        try:
            fn(c)
            if not c.sessoes and not c.cartaz:
                raise RuntimeError("nenhuma sessão encontrada")
            if c.cartaz:
                cartaz[cid] = c.cartaz
            filmes.update(c.filmes)
            sessoes += c.sessoes
            estado[cid] = {"ok": True, "atualizado": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
                           "sessoes": len(c.sessoes)}
            print(f"{cid}: {len(c.sessoes)} sessões, {len(c.filmes)} filmes, {len(c.cartaz)} em cartaz")
        except Exception as e:
            falhas += 1
            traceback.print_exc()
            print(f"{cid}: FALHOU ({e}); fica a programação anterior")
            velhas = [s for s in antigo.get("sessoes", []) if s["cinema"] == cid
                      and s["data"] >= HOJE.isoformat()]
            sessoes += velhas
            if antigo.get("cartaz", {}).get(cid):
                cartaz[cid] = antigo["cartaz"][cid]
                for k in cartaz[cid]:
                    if k in antigo.get("filmes", {}):
                        filmes[k] = antigo["filmes"][k]
            for s in velhas:
                if s["filme"] in antigo.get("filmes", {}):
                    filmes[s["filme"]] = antigo["filmes"][s["filme"]]
            estado.setdefault(cid, {})
            estado[cid].update({"ok": False, "erro": str(e)[:200]})
    sessoes.sort(key=lambda s: (s["cinema"], s["data"], s["hora"]))
    usados = {s["filme"] for s in sessoes} | {k for ks in cartaz.values() for k in ks}
    saida = {"gerado": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
             "estado": estado, "sessoes": sessoes, "cartaz": cartaz,
             "filmes": {k: v for k, v in filmes.items() if k in usados}}
    SAIDA.parent.mkdir(exist_ok=True)
    SAIDA.write_text(json.dumps(saida, ensure_ascii=False, indent=1), "utf-8")
    print(f"Total: {len(sessoes)} sessões; {falhas} cinema(s) com falha")
    if falhas == len(CINEMAS):
        sys.exit(1)


if __name__ == "__main__":
    main()
