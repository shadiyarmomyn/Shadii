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

const storageKey = "hekimbul.saved.v1";
let saved = [];
try {
  const stored = JSON.parse(localStorage.getItem(storageKey));
  if (Array.isArray(stored)) saved = stored.filter(item => item && Object.hasOwn(roles, item.role));
} catch { /* Private browsing may disable storage. */ }
let feed = {state: "loading", jobs: []};
let savedView = false;
let city = "", role = "";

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
    try {
      localStorage.setItem(storageKey, JSON.stringify(saved));
    } catch {
      byId("storage-error").hidden = false;
    }
    if (savedView) {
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
    copy.append(heading, node("p", "", [item.company, item.location].filter(Boolean).join(" · ")));
    links.append(external("Открыть вакансию", item.url, "job"), node("span", "source", item.source));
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
    loading: "Загружаем вакансии из Google Jobs.",
    manual: "Подключите Google Jobs, чтобы получать свежие вакансии каждый день в 08:00 по Стамбулу.",
    ready: "Проверяем Google Jobs каждый день в 08:00.",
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
  byId("favorites").setAttribute("aria-pressed", savedView);
  byId("home").setAttribute("aria-pressed", !savedView);
  byId("search-section").hidden = savedView;
  byId("quick").hidden = savedView;
  byId("reset").hidden = savedView || !(role || city);
  for (const button of byId("cities").children) {
    button.setAttribute("aria-pressed", button.textContent === city);
  }
  const list = byId("list");
  const intro = byId("intro");
  const heading = byId("heading");
  list.replaceChildren();
  byId("more").hidden = true;
  if (savedView) {
    heading.textContent = "Сохранённые";
    intro.textContent = "Ваши поиски и вакансии хранятся в этом браузере.";
    if (!saved.length) {
      const empty = node("div", "empty", "Нажмите на закладку рядом с поиском или вакансией, чтобы вернуться к ним позже.");
      const back = node("button", "text-button", "Перейти к поиску");
      back.onclick = () => showSaved(false);
      empty.append(back);
      list.append(empty);
    } else {
      list.append(...saved.map(card));
    }
    return;
  }
  const searches = (role ? [role] : Object.keys(roles)).map(key =>
    card({id: "search-" + key + "-" + city, role: key, city, kind: "search"}));
  if (feed.updatedAt) {
    const jobs = feed.jobs.filter(job => (!role || role === job.role) &&
      (!city || fold(job.location).split(/[^a-z]+/).includes(fold(city))));
    heading.textContent = "Вакансии" + (city ? " · " + city : "");
    intro.textContent = jobs.length ? "Найдено в Google Jobs · " + jobs.length :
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

function showSaved(value) {
  savedView = value;
  render();
  window.scrollTo(0, 0);
}

function applyFilters(scroll) {
  city = byId("city").value;
  role = byId("role").value;
  render();
  if (scroll) byId("results").scrollIntoView({block: "start"});
}

byId("home").onclick = () => showSaved(false);
byId("favorites").onclick = () => showSaved(true);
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
