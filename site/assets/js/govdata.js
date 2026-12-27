/* EyeEh GovData — Pure Vanilla JS (Zero-XSS: textContent/createElement only) */
(function () {
  "use strict";

  var LANG_KEY = "eyeeh_govdata_lang";
  var THEME_KEY = "eyeeh_govdata_theme";

  function readPref(key, fallback) {
    try {
      var val = window.localStorage.getItem(key);
      return val || fallback;
    } catch (_err) {
      return fallback;
    }
  }

  function writePref(key, val) {
    try {
      window.localStorage.setItem(key, val);
    } catch (_err) {
      /* ignore storage errors */
    }
  }

  function applyLang(lang) {
    var safeLang = lang === "fr" ? "fr" : "en";
    document.documentElement.lang = safeLang;

    var nodes = document.querySelectorAll("[data-en][data-fr]");
    for (var i = 0; i < nodes.length; i += 1) {
      var el = nodes[i];
      var nextText = el.getAttribute("data-" + safeLang);
      if (nextText !== null) {
        el.textContent = nextText;
      }
    }

    var tiles = document.querySelectorAll(".carto-tile[data-en-title][data-fr-title]");
    for (var j = 0; j < tiles.length; j += 1) {
      var tile = tiles[j];
      var title = tile.getAttribute("data-" + safeLang + "-title");
      if (title) {
        tile.setAttribute("title", title);
        tile.setAttribute("aria-label", title + " (" + (tile.getAttribute("data-jur") || "") + ")");
      }
    }

    var buttons = document.querySelectorAll(".lang-btn[data-lang-choice]");
    for (var k = 0; k < buttons.length; k += 1) {
      var btn = buttons[k];
      btn.setAttribute("aria-pressed", btn.getAttribute("data-lang-choice") === safeLang ? "true" : "false");
    }

    writePref(LANG_KEY, safeLang);
  }

  function applyTheme(theme) {
    var safeTheme = theme === "light" || theme === "dark" ? theme : "system";
    if (safeTheme === "system") {
      document.documentElement.removeAttribute("data-theme");
    } else {
      document.documentElement.setAttribute("data-theme", safeTheme);
    }
    var buttons = document.querySelectorAll(".theme-btn[data-theme-choice]");
    for (var i = 0; i < buttons.length; i += 1) {
      var btn = buttons[i];
      btn.setAttribute("aria-pressed", btn.getAttribute("data-theme-choice") === safeTheme ? "true" : "false");
    }
    writePref(THEME_KEY, safeTheme);
  }

  function bindSwitches() {
    var langButtons = document.querySelectorAll(".lang-btn[data-lang-choice]");
    for (var i = 0; i < langButtons.length; i += 1) {
      langButtons[i].addEventListener("click", function () {
        applyLang(this.getAttribute("data-lang-choice"));
      });
    }
    var themeButtons = document.querySelectorAll(".theme-btn[data-theme-choice]");
    for (var j = 0; j < themeButtons.length; j += 1) {
      themeButtons[j].addEventListener("click", function () {
        applyTheme(this.getAttribute("data-theme-choice"));
      });
    }
  }

  function initExploreFilters() {
    var form = document.getElementById("explore-filter-form");
    var grid = document.getElementById("explore-grid");
    var status = document.getElementById("explore-status");
    if (!form || !grid || !status) {
      return;
    }

    var qInput = document.getElementById("explore-q");
    var domainSel = document.getElementById("explore-domain");
    var tierSel = document.getElementById("explore-tier");
    var jurSel = document.getElementById("explore-jur");
    var cadenceSel = document.getElementById("explore-cadence");
    var resetBtn = document.getElementById("explore-reset");
    var cards = Array.prototype.slice.call(grid.querySelectorAll(".dataset-card"));

    var params = new URLSearchParams(window.location.search);
    if (params.get("q") && qInput) qInput.value = params.get("q");
    if (params.get("domain") && domainSel) domainSel.value = params.get("domain");
    if (params.get("tier") && tierSel) tierSel.value = params.get("tier");
    if (params.get("jur") && jurSel) jurSel.value = params.get("jur");
    if (params.get("cadence") && cadenceSel) cadenceSel.value = params.get("cadence");

    function update() {
      var q = (qInput ? qInput.value : "").trim().toLowerCase();
      var dom = domainSel ? domainSel.value : "";
      var tier = tierSel ? tierSel.value : "";
      var jur = jurSel ? jurSel.value : "";
      var cad = cadenceSel ? cadenceSel.value : "";
      var shown = 0;

      for (var i = 0; i < cards.length; i += 1) {
        var card = cards[i];
        var match = true;
        if (dom && card.getAttribute("data-domain") !== dom) match = false;
        if (tier && card.getAttribute("data-tier") !== tier) match = false;
        if (jur && card.getAttribute("data-jur") !== jur) match = false;
        if (cad && card.getAttribute("data-cadence") !== cad) match = false;
        if (q && (card.textContent || "").toLowerCase().indexOf(q) === -1) match = false;
        card.hidden = !match;
        if (match) shown += 1;
      }

      var isFr = document.documentElement.lang === "fr";
      status.textContent = isFr
        ? shown + " sur " + cards.length + " jeux de données affichés."
        : "Showing " + shown + " of " + cards.length + " datasets.";
    }

    var controls = [qInput, domainSel, tierSel, jurSel, cadenceSel];
    for (var i = 0; i < controls.length; i += 1) {
      if (controls[i]) {
        controls[i].addEventListener("input", update);
        controls[i].addEventListener("change", update);
      }
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        if (qInput) qInput.value = "";
        if (domainSel) domainSel.value = "";
        if (tierSel) tierSel.value = "";
        if (jurSel) jurSel.value = "";
        if (cadenceSel) cadenceSel.value = "";
        update();
      });
    }
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      update();
    });
    update();

    var probeStatus = document.getElementById("api-probe-status");
    if (probeStatus) {
      probeStatus.textContent =
        "Wave 0 scaffold: using local catalog seed (/assets/data/catalog-seed.json). Live hydration from https://govdata-api.eyeeh.ca/v1/catalog/index.json activates in Wave 1.";
    }
  }

  function initPortalFilters() {
    var form = document.getElementById("portal-filter-form");
    var table = document.getElementById("portals-table");
    var status = document.getElementById("portal-status");
    if (!form || !table || !status) {
      return;
    }

    var qInput = document.getElementById("portal-q");
    var tierSel = document.getElementById("portal-tier");
    var jurSel = document.getElementById("portal-jur");
    var resetBtn = document.getElementById("portal-reset");
    var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));

    function update() {
      var q = (qInput ? qInput.value : "").trim().toLowerCase();
      var tier = tierSel ? tierSel.value : "";
      var jur = jurSel ? jurSel.value : "";
      var shown = 0;
      for (var i = 0; i < rows.length; i += 1) {
        var row = rows[i];
        var match = true;
        if (tier && row.getAttribute("data-tier") !== tier) match = false;
        if (jur && row.getAttribute("data-jur") !== jur) match = false;
        if (q && (row.textContent || "").toLowerCase().indexOf(q) === -1) match = false;
        row.hidden = !match;
        if (match) shown += 1;
      }
      var isFr = document.documentElement.lang === "fr";
      status.textContent = isFr
        ? shown + " sur " + rows.length + " portails affichés."
        : "Showing " + shown + " of " + rows.length + " portals.";
    }

    var controls = [qInput, tierSel, jurSel];
    for (var i = 0; i < controls.length; i += 1) {
      if (controls[i]) {
        controls[i].addEventListener("input", update);
        controls[i].addEventListener("change", update);
      }
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        if (qInput) qInput.value = "";
        if (tierSel) tierSel.value = "";
        if (jurSel) jurSel.value = "";
        update();
      });
    }
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      update();
    });
    update();
  }

  function initHomeCount() {
    var el = document.getElementById("home-live-count");
    if (!el || typeof window.fetch !== "function") {
      return;
    }
    window
      .fetch("/assets/data/catalog-seed.json", { method: "GET" })
      .then(function (res) {
        return res.ok ? res.json() : null;
      })
      .then(function (data) {
        if (!data || !data.counts) {
          return;
        }
        var c = data.counts;
        el.textContent =
          c.portals + " official portals · " + c.datasets + " Wave 1 mirror specs · " + c.jurisdictions + " jurisdictions indexed locally.";
      })
      .catch(function () {
        /* graceful static fallback */
      });
  }

  applyTheme(readPref(THEME_KEY, "system"));
  applyLang(readPref(LANG_KEY, "en"));
  bindSwitches();
  initExploreFilters();
  initPortalFilters();
  initHomeCount();
})();
