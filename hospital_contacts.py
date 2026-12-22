"""Collect public institutional links on a manually reviewed list of hospital domains."""
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from http.client import HTTPException
import json
from pathlib import Path
import re
import time
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import build_opener

from places import normalize
from postings import AGENT, MAX_BYTES, NoRedirect, policy_for, read_public

OUTPUT = Path(__file__).parent / "web" / "contacts.js"
JS_PREFIX = "const hospitalContacts = "
# Only these sites are requested, never arbitrary URLs from maps or search results.
SITES = """
www.acibadem.com.tr www.medicalpark.com.tr www.memorial.com.tr www.medicana.com.tr
www.livhospital.com www.florence.com.tr www.dunyagoz.com lokmanhekim.com.tr
medipol.com.tr www.bayindirhastanesi.com.tr www.kizilaysaglik.com.tr kolanhastanesi.com.tr
www.yasamhastaneleri.com www.anatoliahospital.com www.anadolusaglik.org
www.medicalpoint.com.tr www.tekdenhastaneleri.com www.yeditepehastanesi.com.tr
www.erdemhastahanesi.com.tr www.ersoyhastanesi.com.tr www.medicabil.com
www.academichospital.com.tr www.adatiphastanesi.com www.avrasyahospital.com.tr
www.birunihastanesi.com.tr www.buyukanadoluhastanesi.com www.emseyhospital.com.tr
www.guven.com.tr www.kenthastanesi.com www.okanhastanesi.com.tr www.ekolhastanesi.com.tr
www.amerikanhastanesi.org www.kocuniversityhospital.com
bezmialem.com.tr parkhayat.com venividigoz.com www.romatem.com www.batmandunyahastanesi.com
www.turkiyehospital.org www.baypark.com.tr www.bowerhospital.com www.cevrehastanesi.com.tr
www.humahastanesi.com.tr www.birnefes.com.tr www.ortopedia.com.tr www.esnafhastanesi.com
www.gazihastanesi.com www.guneyadanahastanesi.com
www.losante.com.tr www.medicalpalace.com.tr www.bolgehastanesi.com www.surppirgic.com
www.eslemhospital.com www.mardinpark.com.tr www.melikgazihastanesi.com.tr
www.kapadokyahastanesi.com.tr www.yuzyilhastanesi.com www.zilanhastanesi.com
www.tinaztepe.com www.yediguntipmerkezi.com www.sultanhastanesi.com
www.royalhastanesi.com.tr www.ozeltrakyahastanesi.com
www.merkezhastanesi.com.tr www.fransizlape.com www.gungorenhastanesi.com.tr
www.izmircanhastanesi.com www.korfezhastanesi.com.tr www.konyahospital.com
www.olimposhastanesi.com.tr www.ozelsevgihastanesi.com
www.versahastanesi.com.tr www.selcuklu.com.tr
www.bilgihastanesi.com.tr www.bilgihospital.com.tr www.camlikhastanesi.com.tr www.central.com.tr
www.corumozelhastanesi.com.tr www.dunyamhastanesi.com www.erciyeshastanesi.com.tr
www.eryamanhastanesi.com.tr www.etilerhastanesi.com.tr www.genesishospital.com.tr
www.karatashastanesi.com www.kesanhastanesi.com www.levelhospital.com www.lotushastanesi.com
www.medient.com.tr www.medihaus.com.tr www.musagulhastanesi.com.tr www.ozelkemalbayindir.com
www.pendikhospital.com.tr www.richhospital.com.tr www.termessoshastanesi.com
algomed.com.tr atlastip.com.tr balathastanesi.com.tr bigacan.com.tr centralhospital.com
denipolhastanesi.com diyarlifehastanesi.com.tr irmethospital.com moodisthastanesi.com
optimedhastanesi.com umithastanesi.com.tr www.kuh.ku.edu.tr
ankaraeah.saglik.gov.tr ankarasehir.saglik.gov.tr etliksehir.saglik.gov.tr
suleymanyalcinsh.saglik.gov.tr gopeah.saglik.gov.tr siyamiersekeah.saglik.gov.tr
umraniyeah.saglik.gov.tr istanbuleah.saglik.gov.tr fsmeah.saglik.gov.tr
camsakurasehir.saglik.gov.tr taksimeah.saglik.gov.tr silivridh.saglik.gov.tr
pendikdh.saglik.gov.tr tuzladh.saglik.gov.tr uskudardh.saglik.gov.tr
alsancakdh.saglik.gov.tr behcetuzch.saglik.gov.tr
""".split()
CAREERS = re.compile(r'\b(insan kaynaklari|insan kaynaklarimiz|is basvuru\w*|kariyer|careers|ik)\b')
MAILBOXES = {
    "email": {"info", "iletisim", "bilgi", "hastane", "danisma", "contact"},
    "hrEmail": {"ik", "insankaynaklari", "hr", "kariyer", "basvuru", "isbasvuru", "cv", "isealim"},
}


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.active = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            values = dict(attrs)
            self.active = [values.get("href") or "", values.get("title") or ""]
            self.links.append(self.active)

    def handle_endtag(self, tag):
        if tag == "a":
            self.active = None

    def handle_data(self, data):
        if self.active:
            self.active[1] += " " + data


def collect(page, host, data):
    domain = host.removeprefix("www.")
    parser = Links()
    parser.feed(page)
    # Accept role mailboxes on the hospital domain, including plain text on careers pages.
    for address in re.findall(r"(?<![\w.+-])([a-z]+@[a-z\d.-]+)", page, re.I):
        user, server = address.lower().split("@")
        if server.rstrip(".") == domain:
            for field, names in MAILBOXES.items():
                if user in names:
                    data.setdefault(field, user + "@" + domain)
    for raw, label in parser.links:
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        if raw.lower().startswith("mailto:"):
            address = unquote(raw[7:].split("?")[0]).lower()
            user, _, server = address.partition("@")
            if server == domain:
                for field, names in MAILBOXES.items():
                    if user in names:
                        data.setdefault(field, address)
            continue
        if raw.lower().startswith("tel:"):
            number = re.sub(r"\D", "", raw[4:]).removeprefix("90").lstrip("0")
            if re.fullmatch(r"(?:[2348]\d{9}|444\d{4})", number):
                key = "hrPhone" if "insan kaynaklari" in normalize(label) else "phone"
                data.setdefault(key, ("+90" if len(number) == 10 else "") + number)
            continue
        try:
            url = urlsplit(urljoin("https://" + host + "/", raw))
        except ValueError:
            continue
        if (url.scheme != "https" or not url.hostname or url.netloc != url.hostname
                or re.search(r"[\s\\]", raw) or len(raw) > 250):
            continue
        target = url.hostname.removeprefix("www.")
        clean = url._replace(query="", fragment="").geturl()
        path = url.path.strip("/")
        if target == "instagram.com" and re.fullmatch(r"[\w.]{3,45}", path):
            if not path.endswith((".com", ".com.tr")):
                data.setdefault("instagram", clean)
        elif target in ("linkedin.com", "tr.linkedin.com") and re.fullmatch(r"company/[\w%-]+", path):
            data.setdefault("linkedin", clean)
        elif target == "facebook.com" and re.fullmatch(r"[\w.]{3,60}", path) and ".php" not in path:
            data.setdefault("facebook", clean)
        elif (target == domain or target.endswith("." + domain)) and (path or target != domain):
            terms = normalize(unquote(target + " " + path + " " + label))
            if CAREERS.search(terms) and not url.query and not re.search(r"\b(blog|haberler|kvkk|pdf)\b", terms):
                data.setdefault("hrUrl", clean)


def visit(host):
    opener = build_opener(NoRedirect())
    url = "https://" + host + "/"
    data = {}
    try:
        rules = policy_for(opener, host)
        if not rules or not rules.can_fetch(AGENT, url) or (rules.crawl_delay(AGENT) or 0) > 8:
            return {}
        time.sleep(max(1, rules.crawl_delay(AGENT) or 0))
        page = read_public(opener, url, MAX_BYTES)
        collect(page, host, data)
        hr = data.get("hrUrl")
        if hr and urlsplit(hr).netloc == host and rules.can_fetch(AGENT, hr):
            time.sleep(max(1, rules.crawl_delay(AGENT) or 0))
            details = {}
            collect(read_public(opener, hr, MAX_BYTES), host, details)
            for field in ("hrPhone", "hrEmail"):
                if field in details:
                    data[field] = details[field]
    except (OSError, HTTPException, ValueError, AssertionError):
        pass
    return data


if __name__ == "__main__":
    contacts = json.loads(OUTPUT.read_text().removeprefix(JS_PREFIX).strip().removesuffix(";")) if OUTPUT.exists() else {}
    allowed = {host.removeprefix("www.") for host in SITES}
    contacts = {name: row for name, row in contacts.items() if name in allowed}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for host, row in zip(SITES, pool.map(visit, SITES)):
            if row:
                contacts[host.removeprefix("www.")] = row
    OUTPUT.write_text(JS_PREFIX + json.dumps(contacts, indent=2, ensure_ascii=False, sort_keys=True) + ";\n")
    print(f"::notice::Public contact data available for {len(contacts)} institutional websites")
