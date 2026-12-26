"use strict";

// Only the production origin may offer the optional GitHub sign-in.
const onPages = location.origin === "https://shadiyarmomyn.github.io" && location.pathname.startsWith("/Shadii/");
const actionsApi = "https://api.github.com/repos/shadiyarmomyn/Shadii/actions";

async function feedResponse(response) {
  if (!response.ok) throw new Error("Unavailable list");
  const data = await response.json();
  if (!Array.isArray(data.jobs) || (data.state === "ready" && !Number.isFinite(Date.parse(data.updatedAt)))) {
    throw new Error("Invalid list");
  }
  return data;
}

async function savedFeed(afterClick = false) {
  const url = afterClick ? "jobs.json?check=" + Date.now() : "jobs.json";
  return feedResponse(await fetch(url, {cache: "no-store", signal: AbortSignal.timeout(15000)}));
}

function setupRefresh() {
  const button = byId("refresh");
  const guide = byId("github-guide");
  const field = byId("github-token");
  const feedback = byId("refresh-feedback");
  const note = byId("refresh-note");
  const stop = byId("stop-waiting");
  let token = "";
  let pending = false;
  let waiting;

  function sync() {
    button.hidden = view !== "home";
    button.disabled = pending || feed.state === "loading";
    button.setAttribute("aria-busy", pending);
    feedback.hidden = view !== "home" || !note.textContent;
    byId("help").disabled = pending;
  }

  function message(text, error = false) {
    note.textContent = text;
    feedback.classList.toggle("error", error);
    sync();
  }

  function settings() {
    if (pending) return;
    if (!onPages) {
      byId("guide").showModal();
      return;
    }
    byId("connect-github").hidden = !!token;
    byId("disconnect-github").hidden = !token;
    byId("quick-setup").open = !!token;
    guide.showModal();
  }

  async function localSearch() {
    const response = await fetch("refresh", {
      method: "POST", headers: {"X-HekimBul-Refresh": "1"}, signal: AbortSignal.timeout(150000),
    });
    if (response.status === 409) {
      message("Поиск уже запущен. Дождитесь завершения в другой вкладке.", true);
      return;
    }
    return feedResponse(response);
  }

  // Do not write credentials to URLs, persistent storage, logs or the Pages site.
  function github(path, options = {}) {
    return fetch(actionsApi + path, {
      ...options, redirect: "error", credentials: "omit", signal: AbortSignal.timeout(15000),
      headers: {
        Authorization: "Bearer " + token,
        "X-GitHub-Api-Version": "2026-03-10",
        Accept: "application/vnd.github+json", "Content-Type": "application/json",
      },
    });
  }

  async function pagesSearch(viaWebsite) {
    let runId;
    if (!viaWebsite) {
      const result = await github("/workflows/pages.yml/dispatches", {
        method: "POST", body: JSON.stringify({ref: "master", inputs: {publish_only: false}}),
      });
      if (!result.ok) {
        token = "";
        message("GitHub отклонил запуск. Проверьте доступ к Actions или подтвердите запуск через GitHub.", true);
        return;
      }
      if (result.status === 200) runId = (await result.json()).workflow_run_id;
    }
    // Only a user-initiated operation waits for publication. Never repeat the dispatch.
    stop.hidden = false;
    message(viaWebsite ? "Подтвердите запуск в GitHub. Ждём публикацию списка…" :
      "Запрос принят. GitHub ищет и публикует вакансии…");
    const deadline = Date.now() + 5 * 60_000;
    const previous = feed.updatedAt;
    while (!waiting.signal.aborted && Date.now() < deadline) {
      await new Promise(resolve => {
        const timer = setTimeout(resolve, 8000);
        waiting.signal.onabort = () => { clearTimeout(timer); resolve(); };
      });
      if (waiting.signal.aborted) return;
      if (Number.isSafeInteger(runId)) {
        try {
          const response = await github("/runs/" + runId);
          if (response.ok) {
            const run = await response.json();
            if (waiting.signal.aborted) return;
            if (run.status !== "completed") continue;
            if (run.conclusion !== "success") {
              message("GitHub не завершил обновление. Предыдущий список сохранён.", true);
              return;
            }
          }
        } catch { /* The published list can still be checked if the status is unavailable. */ }
        runId = undefined;
      }
      if (waiting.signal.aborted) return;
      try {
        const data = await savedFeed(true);
        if (data.state === "ready" && data.updatedAt !== previous) return data;
      } catch { /* Pages may be temporarily unavailable during a deploy. */ }
    }
    if (!waiting.signal.aborted) message("Новый список пока не опубликован. Проверьте запуск в GitHub Actions.", true);
  }

  async function refresh(viaWebsite = false) {
    if (pending) return;
    pending = true;
    waiting = new AbortController();
    message("Ищем вакансии. Пока можно смотреть прежний список.");
    try {
      const data = await (onPages ? pagesSearch(viaWebsite) : localSearch());
      if (!data || waiting.signal.aborted) return;
      showFeed(data);
      message("Обновлено в " + clockFormat.format(new Date(data.updatedAt)) + " по Стамбулу. В списке " + data.jobs.length + ".");
    } catch {
      if (!waiting.signal.aborted) message("Не удалось обновить вакансии. " +
        (feed.updatedAt ? "Предыдущий список сохранён." : "Проверьте подключение."), true);
    } finally {
      pending = false;
      stop.hidden = true;
      sync();
    }
  }

  button.onclick = () => {
    if (onPages ? !token : feed.state === "manual") settings();
    else refresh();
  };
  byId("help").onclick = settings;
  stop.onclick = () => {
    waiting.abort();
    stop.hidden = true;
    message("Ожидание остановлено. Уже запущенный поиск продолжится в GitHub.");
  };
  guide.onclose = () => { field.value = ""; };
  byId("open-actions").onclick = () => {
    if (!onPages) return;
    guide.close();
    refresh(true);
  };
  byId("connect-github").onsubmit = event => {
    event.preventDefault();
    if (!onPages || !field.validity.valid) return;
    token = field.value;
    field.value = "";
    guide.close();
    refresh();
  };
  byId("disconnect-github").onclick = () => {
    token = "";
    guide.close();
    message("Токен удалён из памяти вкладки.");
  };
  return {sync};
}
