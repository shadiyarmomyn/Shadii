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
let view = "home";
let city = "", role = "";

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
  return [
    external("Kariyer.net", "https://www.kariyer.net/is-ilanlari?kw=" +
      encodeURIComponent([title, place].filter(Boolean).join(" ")), "kariyer"),
    external("Indeed", "https://tr.indeed.com/jobs?q=" + query + "&l=" + location, "indeed"),
    external("LinkedIn", "https://www.linkedin.com/jobs/search/?keywords=" + query +
      "&location=" + location, "linkedin"),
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
  timeZone: "Europe/Istanbul", day: "numeric", month: "long", year: "numeric",
});

function publication(item) {
  const line = node("p", "published");
  const stamp = new Date(item.publishedAt);
  line.append(icon("calendar"));
  if (!item.publishedAt || Number.isNaN(stamp.getTime())) {
    line.append("Дата публикации не указана");
    return line;
  }
  const dayOnly = item.publishedAt.length === 10;
  const label = item.dateKind === "posted" ? "Опубликовано" :
    item.dateKind === "approx" ? "Примерная дата по Google" : "Дата по Google";
  const date = dayFormat.format(stamp) + (dayOnly ? "" : " в " + clockFormat.format(stamp) + " (Стамбул)");
  const time = node("time", "", label + " · " + date);
  time.dateTime = item.publishedAt;
  line.append(time);
  return line;
}

function jobLink(item) {
  const link = external("Открыть вакансию", item.url, "job");
  function markViewed() {
    link.classList.add("viewed");
    link.replaceChildren(icon("check"), "Уже просмотрено", icon("out"));
    link.title = "Открыть повторно";
  }
  if (viewed.some(job => job.id === item.id)) markViewed();
  function recordVisit() {
    if (!link.href) return;
    viewed = [{...item, viewedAt: new Date().toISOString()}, ...viewed.filter(job => job.id !== item.id)];
    storeItems(historyKey, viewed);
    markViewed();
    // Let the browser open the original link before reordering the history.
    if (view === "history") setTimeout(render, 0);
  }
  link.addEventListener("click", recordVisit);
  link.addEventListener("auxclick", event => {
    if (event.button === 1) recordVisit();
  });
  return link;
}

function card(item) {
  const [title, description] = roles[item.role];
  const box = node("article", "card");
  const badge = node("div", "badge " + item.role);
  badge.append(icon(item.role));
  const copy = node("div", "copy");
  const heading = node("h3", "", item.title || title);
  heading.lang = "tr";
  const links = node("div", "actions");
  if (item.kind === "search") {
    copy.append(heading, node("p", "", description + (item.city ? " · " + item.city : "")));
    links.append(...searchLinks(title, item.city));
  } else {
    copy.append(heading, publication(item), node("p", "", [item.company, item.location].filter(Boolean).join(" · ")));
    if (view === "history") {
      const when = node("p", "viewed-at");
      when.append(icon("recent"), "Просмотрено · " + stampFormat.format(new Date(item.viewedAt)));
      copy.append(when);
    }
    links.append(jobLink(item), node("span", "source", item.source));
  }
  box.append(badge, copy, bookmark(item), links);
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
    ready: "Ищем вакансии каждый день в 08:00.",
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

function render() {
  syncStatus();
  updateCount();
  for (const tab of document.querySelectorAll("nav button")) {
    tab.setAttribute("aria-pressed", tab.id === view);
  }
  byId("search-section").hidden = view !== "home";
  byId("quick").hidden = view !== "home";
  byId("sites-section").hidden = view !== "sites";
  byId("content").hidden = view === "sites";
  byId("clear-history").hidden = view !== "history" || !viewed.length;
  byId("reset").hidden = view !== "home" || !(role || city);
  if (view === "sites") return;
  for (const button of byId("cities").children) {
    button.setAttribute("aria-pressed", button.textContent === city);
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
      "Сначала недавно открытые вакансии. Время по Стамбулу. История хранится в этом браузере." :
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
      // Retain the snapshot after a job leaves the feed, enriching older bookmarks with dates.
      const current = new Map(feed.jobs.map(job => [job.id, job]));
      list.append(...items.map(item => card({...item, ...current.get(item.id)})));
    }
    return;
  }
  const searches = (role ? [role] : Object.keys(roles)).map(key =>
    card({id: "search-" + key + "-" + city, role: key, city, kind: "search"}));
  if (feed.updatedAt) {
    const jobs = feed.jobs.filter(job => (!role || role === job.role) &&
      (!city || fold(job.location).split(/[^a-z]+/).includes(fold(city))));
    heading.textContent = "Вакансии" + (city ? " · " + city : "");
    intro.textContent = jobs.length ? "Подборка из поиска Google · " + jobs.length :
      "Совпадений в последней подборке нет. Попробуйте поискать на сайтах ниже.";
    list.append(...jobs.map(card));
    byId("links").replaceChildren(...searches);
    byId("more").hidden = false;
  } else {
    heading.textContent = "Поиск на сайтах" + (city ? " · " + city : "");
    intro.textContent = "Выберите площадку, чтобы открыть вакансии по специальности.";
    list.append(...searches);
  }
}

function showView(value) {
  view = value;
  render();
  window.scrollTo(0, 0);
}

function applyFilters(scroll) {
  city = byId("city").value;
  role = byId("role").value;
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
byId("filters").onchange = () => applyFilters(false);
byId("reset").onclick = () => {
  byId("filters").reset();
  applyFilters(false);
};
byId("help").onclick = () => byId("guide").showModal();

function loadCities() {
  const popular = ["İstanbul", "Ankara", "İzmir", "Antalya", "Bursa", "Adana"];
  for (const place of provinces) byId("city").add(new Option(place, place));
  for (const place of popular) {
    const button = node("button", "chip", place);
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
  if (JSON.stringify(feed) !== previous) render();
  setTimeout(loadFeed, feed.state === "loading" ? 4000 : 60000);
}

loadCities();
if (window.location.protocol === "file:") {
  feed.state = "manual";
  render();
} else {
  render();
  loadFeed();
}
