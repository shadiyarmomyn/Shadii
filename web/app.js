"use strict";

const byId = id => document.getElementById(id);
const roles = {
  general: ["Pratisyen Hekim", "Врач общей практики"],
  ambulance: ["Ambulans Hekimi", "Врач скорой помощи"],
  emergency: ["Acil Servis Hekimi", "Врач приёмного отделения"],
};
const clockFormat = new Intl.DateTimeFormat("ru-RU", {
  timeZone: "Europe/Istanbul", hour: "2-digit", minute: "2-digit",
});
const stampFormat = new Intl.DateTimeFormat("ru-RU", {
  timeZone: "Europe/Istanbul", dateStyle: "short", timeStyle: "short",
});
function updateClock() {
  byId("clock").textContent = clockFormat.format(new Date());
}
updateClock();
setInterval(updateClock, 15000);

const savedKey = "hekimbul.saved.v1";
const historyKey = "hekimbul.history.v1";

function readItems(key) {
  try {
    const items = JSON.parse(localStorage.getItem(key));
    if (Array.isArray(items)) {
      return items.filter(item => item && item.id && Object.hasOwn(roles, item.role));
    }
  } catch { /* Private browsing may disable storage. */ }
  return [];
}

function storeItems(key, items) {
  try {
    localStorage.setItem(key, JSON.stringify(items));
  } catch {
    byId("storage-error").hidden = false;
  }
}

let saved = readItems(savedKey);
let viewed = readItems(historyKey);
let feed = {state: "loading", jobs: []};
function currentView() {
  return ["favorites", "history", "sites", "hospitals"].find(name => location.hash === "#" + name) || "home";
}
let view = currentView();
let city = "", role = "", keyword = "";

window.addEventListener("storage", event => {
  if (event.key === null || event.key === savedKey) saved = readItems(savedKey);
  if (event.key === null || event.key === historyKey) viewed = readItems(historyKey);
  render();
});

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#" + name);
  svg.append(use);
  return svg;
}

function external(label, url, style) {
  const link = node("a", style, label);
  if (typeof url !== "string" || !url.startsWith("https://")) return link;
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.append(icon("out"));
  return link;
}

function searchLinks(title, place) {
  const query = encodeURIComponent(title);
  const location = encodeURIComponent(place || "Türkiye");
  const google = scope => "https://www.google.com/search?q=" +
    encodeURIComponent([scope, title, place, "iş ilanı"].filter(Boolean).join(" ")) + "&gl=tr&hl=tr&tbs=qdr:m";
  return [
    external("Kariyer.net", "https://www.kariyer.net/is-ilanlari?kw=" +
      encodeURIComponent([title, place].filter(Boolean).join(" ")), "kariyer"),
    external("Indeed", "https://tr.indeed.com/jobs?q=" + query + "&l=" + location, "indeed"),
    external("LinkedIn", "https://www.linkedin.com/jobs/search/?keywords=" + query +
      "&location=" + location, "linkedin"),
    external("İşin Olsun", google("site:isinolsun.com"), "isinolsun"),
    external("Tıp İlanları", google("site:tipilan.com"), "tipilan"),
    external("По всей сети", google(""), "web-search"),
  ];
}

function bookmark(item) {
  const button = node("button", "plain save");
  const marked = saved.some(entry => entry.id === item.id);
  const label = marked ? "Удалить из сохранённых" : "Сохранить";
  button.title = label;
  button.setAttribute("aria-label", label + " · " + (item.title || roles[item.role][0]));
  button.setAttribute("aria-pressed", marked);
  button.append(icon("bookmark"));
  button.onclick = () => {
    saved = marked ? saved.filter(entry => entry.id !== item.id) : [item, ...saved];
    storeItems(savedKey, saved);
    if (view === "favorites") {
      render();
    } else {
      const replacement = bookmark(item);
      button.replaceWith(replacement);
      replacement.focus({preventScroll: true});
      updateCount();
    }
  };
  return button;
}

const dayFormat = new Intl.DateTimeFormat("ru-RU", {
  timeZone: "Europe/Istanbul", day: "numeric", month: "short", year: "numeric",
});
const boardNames = {
  "kariyer.net": "Kariyer.net", "eleman.net": "Eleman.net", "yenibiris.com": "Yenibiriş",
  "tr.indeed.com": "Indeed", "tr.linkedin.com": "LinkedIn", "linkedin.com": "LinkedIn",
  "isinolsun.com": "İşin Olsun", "tipilan.com": "Tıp İlanları", "secretcv.com": "Secretcv",
  "elemanonline.com.tr": "ElemanOnline", "isbul.net": "İşbul.net", "tr.jooble.org": "Jooble",
  "esube.iskur.gov.tr": "İŞKUR", "sahibinden.com": "Sahibinden",
  "instagram.com": "Instagram", "facebook.com": "Facebook",
};
const boardName = site => Object.hasOwn(boardNames, site) ? boardNames[site] : site;
const cityName = item => item.location === "Türkiye" ? "" : item.location;
const isViewed = item => viewed.some(job => job.id === item.id);

function infoLine(type, symbol, label) {
  const line = node("p", type);
  line.append(icon(symbol), node("span", "", label));
  return line;
}

function timeLabel(value, label) {
  const stamp = new Date(value);
  const day = dayFormat.format(stamp);
  const clock = value.length === 10 ? "" : " в " + clockFormat.format(stamp) + " (Стамбул)";
  const time = node("time", "", label + " " + day + clock);
  time.dateTime = value;
  return time;
}

function publication(item) {
  if (!item.publishedAt || !Number.isFinite(Date.parse(item.publishedAt))) {
    return infoLine("published", "calendar", "Дата публикации не указана");
  }
  const line = node("p", "published");
  const label = item.dateKind === "posted" ? "Опубликовано" :
    item.dateKind === "approx" ? "По Google, примерно" : "По Google";
  line.append(icon("calendar"), timeLabel(item.publishedAt, label));
  if (item.dateKind !== "posted") line.title = "Дата из поиска может отличаться от даты публикации.";
  return line;
}

function deadlineTime(value) {
  if (!value) return NaN;
  return Date.parse(value.length === 10 ? value + "T23:59:59.999+03:00" : value);
}

function jobLink(item) {
  const link = external("Открыть вакансию", item.url, "job");
  function markViewed() {
    link.classList.add("viewed");
    link.replaceChildren(icon("check"), "Уже просмотрено", icon("out"));
    link.title = "Открыть повторно";
  }
  if (isViewed(item)) markViewed();
  function recordVisit() {
    if (!link.href) return;
    viewed = [{...item, viewedAt: new Date().toISOString()}, ...viewed.filter(job => job.id !== item.id)];
    storeItems(historyKey, viewed);
    markViewed();
    // Let the browser follow the original link before reordering or filtering.
    if (view === "history" || (view === "home" && byId("unseen").checked)) setTimeout(render, 0);
  }
  link.addEventListener("click", recordVisit);
  link.addEventListener("auxclick", event => {
    if (event.button === 1) recordVisit();
  });
  return link;
}

function contactLinks(item) {
  const links = node("div", "contacts");
  function contact(label, href, symbol) {
    const link = node("a", "", label);
    link.href = href;
    link.prepend(icon(symbol));
    links.append(link);
  }
  if (/^[\w.+-]+@[a-z\d.-]+\.[a-z]{2,24}$/i.test(item.email)) {
    contact(item.email, "mailto:" + item.email, "mail");
  }
  if (/^\+90\d{10}$/.test(item.phone)) {
    const label = item.phone.replace(/(\+90)(\d{3})(\d{3})(\d{2})(\d{2})/, "$1 $2 $3 $4 $5");
    contact(label, "tel:" + item.phone, "phone");
  }
  if (item.hrUrl?.startsWith("https://")) links.append(external("Связаться с HR", item.hrUrl, "hr"));
  return links;
}

function detailsPanel(item) {
  const panel = node("div", "details-panel");
  panel.id = "details-" + item.id;
  panel.hidden = true;
  if (item.requirements) {
    const requirements = node("p", "requirements", item.requirements);
    requirements.lang = "tr";
    panel.append(node("h4", "", "Требования"), requirements);
  }
  if (item.excerpt && (!item.requirements || !item.excerpt.includes(item.requirements))) {
    const excerpt = node("p", "excerpt", item.excerpt);
    excerpt.lang = "tr";
    panel.append(node("h4", "", "Фрагмент из поиска Google"), excerpt);
  }
  if (item.title && item.position && item.title !== item.position) {
    panel.append(node("h4", "", "Заголовок в источнике"), node("p", "original", item.title));
  }
  if (item.channel === "social" || item.channel === "web") {
    panel.append(node("p", "", "Объявление из открытого поиска. Перед отправкой документов проверьте работодателя на официальном сайте."));
  }
  panel.append(node("h4", "", "Контакты для отклика"));
  const contacts = contactLinks(item);
  if (contacts.childElementCount) {
    panel.append(contacts);
  } else {
    panel.append(node("p", "", "Прямых контактов в доступных данных нет. Проверьте способ отклика в самой вакансии."));
    if (item.company) {
      const terms = [item.company.replace(/…$/, ""), cityName(item), "insan kaynakları iletişim"].filter(Boolean);
      const query = encodeURIComponent(terms.join(" "));
      panel.append(external("Найти отдел кадров в Google", "https://www.google.com/search?q=" + query, "find-hr"));
    }
  }
  return panel;
}

function card(item) {
  const [title, description] = roles[item.role];
  const box = node("article", "card");
  const badge = node("div", "badge " + item.role);
  badge.append(icon(item.role));
  const copy = node("div", "copy");
  const heading = node("h3", "", item.position || item.title || title);
  heading.lang = "tr";
  copy.append(heading);
  box.append(badge, copy, bookmark(item));
  const actions = node("div", "actions");
  if (item.kind === "search") {
    copy.append(node("p", "", [description, item.city, item.keyword].filter(Boolean).join(" · ")));
    actions.append(...searchLinks([title, item.keyword].filter(Boolean).join(" "), item.city));
    box.append(actions);
    return box;
  }

  box.classList.add("listing");
  copy.append(publication(item));
  const facts = node("div", "facts");
  if (item.company) facts.append(infoLine("company", "building", item.company));
  const place = [cityName(item), item.district].filter(Boolean).join(" · ");
  facts.append(infoLine("location", "pin", place || "Турция · город не указан"));
  if (Number.isFinite(deadlineTime(item.validThrough))) {
    const expired = deadlineTime(item.validThrough) < Date.now();
    const deadline = node("p", expired ? "deadline expired" : "deadline");
    deadline.append(icon("recent"), timeLabel(item.validThrough, expired ? "Срок истёк" : "Отклик до"));
    facts.append(deadline);
  }
  if (view === "history" && Number.isFinite(Date.parse(item.viewedAt))) {
    facts.append(infoLine("viewed-at", "recent", "Просмотрено " + stampFormat.format(new Date(item.viewedAt))));
  }
  const details = detailsPanel(item);
  const more = node("button", "more-info", item.requirements ? "Требования и контакты" :
    details.querySelector(".contacts") ? "Контакты" : "Подробнее");
  more.append(icon("down"));
  more.setAttribute("aria-expanded", "false");
  more.setAttribute("aria-controls", details.id);
  more.onclick = () => {
    details.hidden = !details.hidden;
    more.setAttribute("aria-expanded", !details.hidden);
  };
  const source = node("span", "source", boardName(item.source));
  source.dataset.board = item.source;
  actions.append(source, more, jobLink(item));
  box.append(facts, actions, details);
  return box;
}

function updateCount() {
  byId("count").hidden = !saved.length;
  byId("count").textContent = saved.length;
}

function syncStatus() {
  const status = byId("status");
  const stamp = feed.updatedAt && new Date(feed.updatedAt);
  const outdated = stamp && Date.now() - stamp.getTime() > 26 * 3600000;
  const state = feed.state === "ready" && outdated ? "stale" : feed.state;
  const labels = {
    loading: "Обновляем список…", manual: "Источник не подключён",
    ready: "Источник подключён", error: "Ошибка обновления", stale: "Данные устарели",
  };
  status.textContent = labels[state];
  status.className = state;
  const last = stamp ? "Последнее обновление " + stampFormat.format(stamp) + " по Стамбулу. " : "";
  const notes = {
    loading: "Ищем вакансии на турецких сайтах.",
    manual: "Подключите SerpApi, чтобы получать свежие вакансии каждый день в 08:00 по Стамбулу.",
    ready: "Плановое обновление каждый день в 08:00.",
    error: "Не удалось получить свежие вакансии. Доступен поиск на сайтах.",
    stale: "Проверьте расписание обновлений.",
  };
  byId("sync").textContent = last + notes[state];
  byId("help").hidden = state === "loading" || state === "ready";
  byId("help").firstChild.textContent = state === "manual" ? "Как подключить " : "Настройки ленты ";
}

function fold(value) {
  return value.toLowerCase().replaceAll("ı", "i").normalize("NFD").replace(/\p{M}/gu, "");
}

const collator = new Intl.Collator("tr", {sensitivity: "base", numeric: true});
const ordering = {home: "newest", favorites: "recent", history: "recent"};

// Keep unknown dates last, even when switching between ascending and descending.
function compareDate(a, b, descending) {
  const aKnown = Number.isFinite(a), bKnown = Number.isFinite(b);
  if (!aKnown || !bKnown) return Number(bKnown) - Number(aKnown);
  return descending ? b - a : a - b;
}

function compareJobs(a, b) {
  const order = ordering[view];
  if (order === "recent") return 0;
  if (a.kind === "search" || b.kind === "search") return Number(a.kind === "search") - Number(b.kind === "search");
  let diff = 0;
  if (order === "site") diff = collator.compare(boardName(a.source), boardName(b.source));
  if (order === "city") {
    const left = cityName(a), right = cityName(b);
    diff = left && right ? collator.compare(left, right) : Number(!!right) - Number(!!left);
  }
  if (order === "deadline") {
    diff = compareDate(deadlineTime(a.validThrough), deadlineTime(b.validThrough), false);
  }
  return diff || compareDate(Date.parse(a.publishedAt), Date.parse(b.publishedAt), order !== "oldest");
}

function renderList(items) {
  const sort = byId("sort");
  const isHome = view === "home";
  const recent = sort.querySelector('[value="recent"]');
  recent.hidden = isHome;
  recent.disabled = isHome;
  recent.textContent = view === "history" ? "По просмотру" : "По сохранению";
  sort.value = ordering[view];
  byId("sort-box").hidden = !isHome && !items.some(item => item.kind !== "search");
  byId("total").hidden = false;
  byId("total").textContent = items.length;
  byId("list").replaceChildren(...items.slice().sort(compareJobs).map(card));
}

function matchingJobs() {
  const terms = fold(keyword).split(/\s+/);
  return feed.jobs.filter(job => {
    if (role && role !== job.role) {
      const dualRole = role === "emergency" && /\bacil (?:servis )?hekim/i.test(job.position);
      if (!dualRole) return false;
    }
    if (city && !fold(job.location).split(/[^a-z]+/).includes(fold(city))) return false;
    if (byId("source").value && job.source !== byId("source").value) return false;
    if (byId("unseen").checked && isViewed(job)) return false;
    const haystack = fold([job.position, job.company, job.location, job.district, job.title,
      job.requirements, job.excerpt].filter(Boolean).join(" "));
    return terms.every(term => haystack.includes(term));
  });
}

function render() {
  syncStatus();
  updateCount();
  for (const tab of document.querySelectorAll("nav button")) {
    tab.setAttribute("aria-pressed", tab.id === view);
  }
  const home = view === "home";
  const live = Boolean(feed.updatedAt);
  byId("search-section").hidden = !home;
  byId("quick").hidden = !home;
  byId("sites-section").hidden = view !== "sites";
  byId("hospitals-section").hidden = view !== "hospitals";
  byId("content").hidden = view === "sites" || view === "hospitals";
  if (view === "hospitals") {
    hospitalDirectory.open();
    return;
  }
  byId("clear-history").hidden = view !== "history" || !viewed.length;
  const filtered = role || city || keyword || byId("source").value || byId("unseen").checked;
  byId("reset").hidden = !filtered;
  byId("refine").hidden = !home || (!live && !filtered);
  byId("source-box").hidden = byId("unseen-box").hidden = !live;
  byId("sort-box").hidden = byId("total").hidden = true;
  if (view === "sites") return;
  for (const button of byId("cities").children) {
    button.setAttribute("aria-pressed", button.dataset.city === city);
  }
  const list = byId("list");
  const intro = byId("intro");
  const heading = byId("heading");
  list.replaceChildren();
  byId("more").hidden = true;
  if (view === "favorites" || view === "history") {
    const historyView = view === "history";
    const items = historyView ? viewed : saved;
    heading.textContent = historyView ? "История просмотров" : "Сохранённые";
    intro.textContent = historyView ?
      "Время по Стамбулу. История хранится в этом браузере." :
      "Ваши поиски и вакансии хранятся в этом браузере.";
    if (!items.length) {
      const empty = node("div", "empty", historyView ?
        "Здесь появятся вакансии, которые вы откроете в HekimBul." :
        "Нажмите на закладку рядом с поиском или вакансией, чтобы вернуться к ним позже.");
      const back = node("button", "text-button", "Перейти к поиску");
      back.onclick = () => showView("home");
      empty.append(back);
      list.append(empty);
    } else {
      const current = new Map(feed.jobs.map(job => [job.id, job]));
      renderList(items.map(item => {
        const latest = current.get(item.id);
        return latest ? {...latest, viewedAt: item.viewedAt} : item;
      }));
    }
    return;
  }
  const searches = (role ? [role] : Object.keys(roles)).map(key => card({
    id: "search-" + key + "-" + city + (keyword ? "-" + keyword : ""),
    role: key, city, keyword, kind: "search",
  }));
  if (live) {
    const jobs = matchingJobs();
    heading.textContent = "Вакансии" + (city ? " · " + city : "");
    intro.textContent = jobs.length ? "" :
      "Совпадений нет. Измените фильтры или попробуйте поиск на сайтах ниже.";
    renderList(jobs);
    byId("links").replaceChildren(...searches);
    byId("more").hidden = false;
  } else {
    heading.textContent = "Поиск на сайтах" + (city ? " · " + city : "");
    intro.textContent = "Выберите площадку, чтобы открыть вакансии по специальности.";
    list.append(...searches);
  }
}

const menu = byId("menu");
const sections = byId("sections");

function toggleMenu(open, focus = false) {
  sections.hidden = !open;
  menu.setAttribute("aria-expanded", open);
  menu.querySelector("use").setAttribute("href", open ? "#close" : "#menu-icon");
  if (focus) (open ? byId(view) : menu).focus({preventScroll: true});
}

menu.onclick = event => toggleMenu(sections.hidden, !event.detail);
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !sections.hidden) toggleMenu(false, true);
});
for (const type of ["click", "focusin"]) {
  document.addEventListener(type, event => {
    if (!sections.hidden && !byId("navigation").contains(event.target)) toggleMenu(false);
  });
}

function showView(value) {
  if (value !== currentView()) location.hash = value;
  toggleMenu(false, sections.contains(document.activeElement));
  view = value;
  render();
  window.scrollTo(0, 0);
}

function applyFilters(scroll) {
  city = byId("city").value;
  role = byId("role").value;
  keyword = byId("query").value.trim();
  render();
  if (scroll) byId("results").scrollIntoView({block: "start"});
}

for (const tab of document.querySelectorAll("nav button")) {
  tab.onclick = () => showView(tab.id);
}
byId("clear-history").onclick = () => {
  if (!window.confirm("Очистить историю просмотров в этом браузере? Закладки останутся.")) return;
  viewed = [];
  storeItems(historyKey, viewed);
  render();
};
byId("filters").onsubmit = event => {
  event.preventDefault();
  applyFilters(true);
};
byId("filters").oninput = () => applyFilters(false);
byId("source").onchange = byId("unseen").onchange = render;
byId("sort").onchange = () => {
  ordering[view] = byId("sort").value;
  render();
};
byId("browse").onclick = () => showView("sites");
byId("open-hospitals").onclick = () => showView("hospitals");
window.addEventListener("hashchange", () => {
  if (view !== currentView()) showView(currentView());
});
byId("reset").onclick = () => {
  byId("filters").reset();
  byId("source").value = "";
  byId("unseen").checked = false;
  applyFilters(false);
};
byId("help").onclick = () => byId("guide").showModal();

function feedOptions() {
  const source = byId("source");
  const selected = source.value;
  const sites = [...new Set(feed.jobs.map(job => job.source).filter(Boolean))];
  sites.sort((a, b) => collator.compare(boardName(a), boardName(b)));
  source.replaceChildren(new Option("Все сайты", ""));
  for (const site of sites) source.add(new Option(boardName(site), site));
  if (sites.includes(selected)) source.value = selected;

  const popular = ["İstanbul", "Ankara", "İzmir", "Antalya", "Bursa", "Adana"];
  const counts = new Map();
  for (const job of feed.jobs) {
    if (provinces.includes(job.location)) counts.set(job.location, (counts.get(job.location) || 0) + 1);
  }
  const cities = [...counts.keys()].sort((a, b) => counts.get(b) - counts.get(a) || collator.compare(a, b));
  byId("cities").replaceChildren();
  byId("places-heading").textContent = cities.length ? "Города в подборке" : "Популярные города";
  for (const place of cities.length ? cities : popular) {
    const button = node("button", "chip", place);
    button.dataset.city = place;
    if (counts.has(place)) button.append(node("span", "", String(counts.get(place))));
    button.onclick = () => {
      byId("city").value = city === place ? "" : place;
      applyFilters(true);
    };
    byId("cities").append(button);
  }
}

async function loadFeed() {
  const previous = JSON.stringify(feed);
  try {
    const response = await fetch("jobs.json", {cache: "no-store"});
    if (!response.ok) throw new Error("Feed unavailable");
    const data = await response.json();
    if (!Array.isArray(data.jobs)) throw new Error("Invalid feed");
    feed = data;
  } catch {
    feed = {...feed, state: "error"};
  }
  if (JSON.stringify(feed) !== previous) {
    feedOptions();
    render();
  } else {
    syncStatus();
  }
  setTimeout(loadFeed, feed.state === "loading" ? 4000 : 60000);
}

const hospitalDirectory = createHospitalDirectory();
for (const place of provinces) byId("city").add(new Option(place, place));
feedOptions();
if (window.location.protocol === "file:") {
  feed.state = "manual";
  render();
} else {
  render();
  loadFeed();
}
