"use strict";

function createHospitalDirectory() {
  const key = "hekimbul.contacted.v1";
  const city = byId("hospital-city");
  const district = byId("hospital-district");
  const query = byId("hospital-query");
  const status = byId("hospital-status");
  const careers = byId("only-careers");
  const list = byId("hospital-list");
  const more = byId("hospital-more");
  const pageSize = 24;
  let contacted = readContacts();
  let regional = [];
  let limit = pageSize;
  let loaded = false;
  let loading = false;

  function readContacts() {
    try {
      const ids = JSON.parse(localStorage.getItem(key));
      if (Array.isArray(ids)) return new Set(ids.filter(id => typeof id === "string"));
    } catch { /* Storage may be unavailable or contain data from an older version. */ }
    return new Set();
  }

  function details(row) {
    const domain = row.site ? new URL(row.site).hostname.replace(/^www\./, "") : row.network;
    return hospitalContacts[domain] || hospitalContacts[row.network] || {};
  }

  function hasCareers(row) {
    const info = details(row);
    return !!(info.hrUrl || info.hrEmail || info.hrPhone);
  }

  function contactLink(value, title, phone) {
    const label = phone ? value.replace(/(\+90)(\d{3})(\d{3})(\d{2})(\d{2})/, "$1 $2 $3 $4 $5") : value;
    const link = node("a", "direct-contact", label);
    link.prepend(icon(phone ? "phone" : "mail"));
    link.href = (phone ? "tel:" : "mailto:") + value;
    link.title = title;
    link.setAttribute("aria-label", title + " · " + label);
    return link;
  }

  function result(row) {
    const box = node("article", "hospital panel");
    box.dataset.id = row.id;
    const marked = contacted.has(row.id);
    const profile = node("div", "hospital-profile");
    const heading = node("h3", "", row.name);
    heading.lang = "tr";
    const type = {private: "Частная", state: "Государственная", other: "Медорганизация"};
    const tag = node("span", "facility-kind " + row.kind, type[row.kind]);
    profile.append(tag, heading);
    if (marked) {
      const badge = node("span", "contacted-label", "Уже связался");
      badge.prepend(icon("check"));
      profile.append(badge);
    }

    const address = node("div", "hospital-address");
    const place = [row.district, row.city].filter(Boolean).join(", ");
    address.append(infoLine("place", "pin", place));
    if (row.street) address.append(node("p", "street", row.street));
    const terms = [row.name, row.district, row.city, "Türkiye"].filter(Boolean).join(" ");
    address.append(external("Google Карты", "https://www.google.com/maps/search/?api=1&query=" +
      encodeURIComponent(terms), "map-link"));

    const info = details(row);
    const contacts = node("div", "hospital-contacts");
    const contactGroup = node("div", "contact-group");
    const webSearch = "https://www.google.com/search?hl=tr&gl=tr&q=";
    if (row.site || row.network) {
      contactGroup.append(external(row.site ? "Сайт организации" : "Сайт сети",
        row.site || "https://" + row.network + "/", "hospital-site"));
    } else {
      contactGroup.append(external("Найти сайт", webSearch + encodeURIComponent(terms + " resmi sitesi iletişim")));
    }
    if (info.hrUrl) {
      contactGroup.append(external("Отдел кадров", info.hrUrl, "careers"));
    } else {
      contactGroup.append(external("Найти отдел кадров", webSearch +
        encodeURIComponent(terms + " insan kaynakları iş başvurusu"), "lookup-hr"));
    }
    contacts.append(contactGroup);
    if (info.hrPhone || info.hrEmail) {
      const hr = node("div", "contact-group");
      hr.append(node("span", "", "Контакты для отклика"));
      if (info.hrPhone) hr.append(contactLink(info.hrPhone, "Телефон отдела кадров", true));
      if (info.hrEmail) hr.append(contactLink(info.hrEmail, "Почта отдела кадров", false));
      contacts.append(hr);
    }
    const phone = row.phone || info.phone;
    if (phone || info.email) {
      const main = node("div", "contact-group");
      main.append(node("span", "", "Общие контакты"));
      if (phone) main.append(contactLink(phone, "Общий телефон", true));
      if (info.email) main.append(contactLink(info.email, "Общая почта", false));
      contacts.append(main);
    }
    const social = node("div", "contact-group social");
    for (const [name, label] of [["instagram", "Instagram"], ["linkedin", "LinkedIn"], ["facebook", "Facebook"]]) {
      if (info[name]) social.append(external(label, info[name]));
    }
    if (social.childElementCount) contacts.append(social);

    const button = node("button", "mark-contact");
    button.setAttribute("aria-pressed", marked);
    button.title = marked ? "Снять отметку «Уже связался»" : "Отметить «Уже связался»";
    button.setAttribute("aria-label", button.title + " · " + row.name);
    button.append(icon(marked ? "check" : "plus"));
    button.onclick = () => {
      if (marked) contacted.delete(row.id);
      else contacted.add(row.id);
      storeItems(key, [...contacted]);
      const index = [...list.children].indexOf(box);
      show();
      const target = list.querySelector('[data-id="' + row.id + '"] .mark-contact') ||
        list.children[index]?.querySelector(".mark-contact") || list.querySelector(".mark-contact") || status;
      target.focus({preventScroll: true});
    };
    box.append(profile, address, contacts, button);
    return box;
  }

  function show() {
    if (!city.value || !loaded) return;
    const words = fold(query.value).trim().split(/\s+/);
    const matches = regional.filter(row => {
      if (district.value && row.district !== district.value) return false;
      if (status.value && (status.value === "done") !== contacted.has(row.id)) return false;
      if (careers.checked && !hasCareers(row)) return false;
      const search = fold([row.name, row.district, row.street, row.city].filter(Boolean).join(" "));
      return words.every(word => search.includes(word));
    });
    byId("hospital-place").textContent = [city.value, district.value].filter(Boolean).join(" · ");
    const done = regional.filter(row => contacted.has(row.id)).length;
    byId("hospital-count").textContent = "Найдено " + matches.length + " · Уже связался в провинции " +
      done + " из " + regional.length;
    byId("hospital-reset").hidden = !district.value && !status.value && !query.value && !careers.checked;
    list.replaceChildren(...matches.slice(0, limit).map(result));
    if (!matches.length) {
      list.append(node("p", "empty", "Нет организаций по этим условиям. Попробуйте изменить фильтры."));
    }
    more.hidden = matches.length <= limit;
  }

  function filter() {
    limit = pageSize;
    show();
  }

  function selectCity() {
    const selected = Boolean(city.value);
    for (const control of [district, status, query]) control.disabled = !selected;
    query.value = status.value = "";
    careers.checked = false;
    district.replaceChildren(new Option("Все районы", ""));
    byId("hospital-start").hidden = selected;
    byId("hospital-results").hidden = !selected;
    try { sessionStorage.setItem("hekimbul.province", city.value); } catch { /* Optional. */ }
    regional = hospitals.filter(row => row.city === city.value);
    regional.sort((a, b) => {
      const rank = row => Number(hasCareers(row)) * 4 + Number(!!(row.site || row.network)) * 2 +
        Number(!!(row.phone || details(row).phone));
      return rank(b) - rank(a) || collator.compare(a.name, b.name);
    });
    const names = new Set(regional.map(row => row.district).filter(Boolean));
    for (const place of [...names].sort(collator.compare)) district.add(new Option(place, place));
    filter();
  }

  city.disabled = true;
  city.onchange = selectCity;
  district.onchange = status.onchange = careers.onchange = query.oninput = filter;
  byId("hospital-reset").onclick = selectCity;
  more.onclick = () => {
    const firstNew = limit;
    limit += pageSize;
    show();
    list.children[firstNew]?.querySelector("a")?.focus({preventScroll: true});
  };

  window.addEventListener("storage", event => {
    if (event.key === null || event.key === key) {
      contacted = readContacts();
      show();
    }
  });

  function open() {
    if (loaded || loading) return;
    loading = true;
    const script = document.createElement("script");
    script.src = "hospitals-data.js";
    const start = byId("hospital-start");
    const shortcuts = byId("hospital-shortcuts");
    start.querySelector("h2").textContent = "Загружаем каталог…";
    shortcuts.replaceChildren();
    script.onerror = () => {
      loading = false;
      start.querySelector("h2").textContent = "Не удалось загрузить каталог";
      const retry = node("button", "text-button", "Повторить");
      retry.onclick = open;
      shortcuts.append(retry);
      script.remove();
    };
    script.onload = () => {
      loading = false;
      loaded = true;
      city.disabled = false;
      start.querySelector("h2").textContent = "Популярные провинции";
      for (const place of provinces) city.add(new Option(place, place));
      for (const place of ["İstanbul", "Ankara", "İzmir", "Antalya", "Bursa", "Adana"]) {
        const button = node("button", "chip", place);
        button.append(node("span", "", String(hospitals.filter(row => row.city === place).length)));
        button.onclick = () => {
          city.value = place;
          selectCity();
          district.focus({preventScroll: true});
        };
        shortcuts.append(button);
      }
      try { city.value = sessionStorage.getItem("hekimbul.province") || ""; } catch { /* Optional. */ }
      selectCity();
    };
    document.head.append(script);
  }
  return {open};
}
