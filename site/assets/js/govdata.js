/* EyeEh GovData — Pure Vanilla JS (Zero-XSS: textContent/createElement/createElementNS only) */
(function () {
  "use strict";

  var API_ORIGIN = "https://govdata-api.eyeeh.ca";
  var SITE_ORIGIN = "https://govdata.eyeeh.ca";
  var LANG_KEY = "eyeeh_govdata_lang";
  var THEME_KEY = "eyeeh_govdata_theme";
  var SVG_NS = "http://www.w3.org/2000/svg";
  var DATASET_ID_RE = /^[a-z0-9-]+$/;
  var JUR_CODE_RE = /^[a-z]{2}$/;
  var PLAIN_NUM_RE = /^-?\d+(?:\.\d+)?$/;
  var COUNTER_FIELDS = {
    vote_number: true,
    person_id: true,
    id: true,
    record_id: true,
    row_id: true,
    index: true
  };
  var TIER_MAP = {
    federal: ["Federal", "Fédéral"],
    provincial: ["Provincial", "Provincial"],
    territorial: ["Territorial", "Territorial"],
    regional: ["Regional", "Régional"],
    municipal: ["Municipal", "Municipal"]
  };

  var langListeners = [];
  var catalogPromise = null;
  var searchIndexPromise = null;
  var shardsIndexPromise = null;

  /* ---------- Pure Security, Formatting & Chart Helpers ---------- */

  function isValidDatasetId(id) {
    return typeof id === "string" && DATASET_ID_RE.test(id);
  }

  function isValidJurCode(code) {
    return typeof code === "string" && JUR_CODE_RE.test(code.toLowerCase());
  }

  function safeHttpsUrl(raw, allowedOrigin) {
    if (typeof raw !== "string") return "";
    if (/[\x00-\x1f\x7f]/.test(raw)) return "";
    var trimmed = raw.trim();
    if (!trimmed || trimmed.indexOf("https://") !== 0) return "";
    try {
      var parsed = new URL(trimmed);
      if (parsed.protocol !== "https:") return "";
      if (parsed.username || parsed.password) return "";
      if (allowedOrigin && parsed.origin !== allowedOrigin) return "";
      return parsed.href;
    } catch (_err) {
      return "";
    }
  }

  function safeInternalPath(raw) {
    if (typeof raw !== "string") return null;
    if (/[\x00-\x1f\x7f\\]/.test(raw)) return null;
    var s = raw.trim();
    if (!s || !/^\/(?!\/)/.test(s)) return null;
    try {
      var parsed = new URL(s, SITE_ORIGIN);
      if (parsed.origin !== SITE_ORIGIN) return null;
      if (parsed.pathname.indexOf("/") !== 0 || parsed.pathname.indexOf("//") === 0) return null;
      return parsed.pathname + parsed.search + parsed.hash;
    } catch (_err) {
      return null;
    }
  }

  function foldText(str) {
    var s = String(str === null || str === undefined ? "" : str);
    if (typeof s.normalize === "function") {
      s = s.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    }
    return s.toLowerCase();
  }

  function csvCell(val) {
    if (val === null || val === undefined) return "";
    if (typeof val === "number") return isFinite(val) ? String(val) : "";
    var s = String(val);
    var leadTrim = s.replace(/^\s+/, "");
    var isFormulaRisk =
      !PLAIN_NUM_RE.test(s) &&
      (s.charAt(0) === "\t" ||
        s.charAt(0) === "\r" ||
        (leadTrim.length > 0 && "=+-@".indexOf(leadTrim.charAt(0)) !== -1));
    if (isFormulaRisk) {
      s = "'" + s;
    }
    if (s.indexOf('"') !== -1 || s.indexOf(",") !== -1 || s.indexOf("\n") !== -1 || s.indexOf("\r") !== -1) {
      return '"' + s.replace(/"/g, '""') + '"';
    }
    return s;
  }

  function formatNumberForLang(val, lang) {
    var n = Number(val);
    if (val === null || val === undefined || val === "" || !isFinite(n)) return "—";
    return n.toLocaleString(lang === "fr" ? "fr-CA" : "en-CA");
  }

  function formatFixedForLang(val, digits, lang) {
    if (val === null || val === undefined || val === "") return "—";
    var n = Number(val);
    if (!isFinite(n)) return "—";
    return n.toLocaleString(lang === "fr" ? "fr-CA" : "en-CA", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits
    });
  }

  function formatCadForLang(val, lang) {
    if (val === null || val === undefined || val === "") return "—";
    var n = Number(val);
    if (!isFinite(n)) return "—";
    var rounded = Math.round(n);
    var absStr = Math.abs(rounded).toLocaleString(lang === "fr" ? "fr-CA" : "en-CA");
    if (lang === "fr") {
      return (rounded < 0 ? "-" : "") + absStr + " $";
    }
    return (rounded < 0 ? "-$" : "$") + absStr;
  }

  function shortenCityLabel(city) {
    var s = String(city || "");
    if (s.indexOf("Ottawa-Gatineau") === 0) {
      return s.toLowerCase().indexOf("quebec part") !== -1 ? "Ottawa-Gatineau, QC" : "Ottawa-Gatineau, ON";
    }
    var map = [
      [", British Columbia", ", BC"],
      [", Alberta", ", AB"],
      [", Saskatchewan", ", SK"],
      [", Manitoba", ", MB"],
      [", Ontario", ", ON"],
      [", Quebec", ", QC"],
      [", Québec", ", QC"],
      [", New Brunswick", ", NB"],
      [", Nova Scotia", ", NS"],
      [", Prince Edward Island", ", PE"],
      [", Newfoundland and Labrador", ", NL"],
      [", Yukon", ", YT"],
      [", Northwest Territories", ", NT"],
      [", Nunavut", ", NU"]
    ];
    for (var i = 0; i < map.length; i += 1) {
      if (s.slice(-map[i][0].length) === map[i][0]) {
        return s.slice(0, s.length - map[i][0].length) + map[i][1];
      }
    }
    return s;
  }

  function sortRecordsByDate(records, dateField) {
    if (!Array.isArray(records) || !dateField || dateField === "__idx") {
      return Array.isArray(records) ? records.slice() : [];
    }
    return records
      .map(function (row, idx) {
        return { row: row, idx: idx, d: String(row && row[dateField] !== null && row[dateField] !== undefined ? row[dateField] : "") };
      })
      .sort(function (a, b) {
        if (a.d === b.d) return a.idx - b.idx;
        return a.d < b.d ? -1 : 1;
      })
      .map(function (item) {
        return item.row;
      });
  }

  function detectPanelEntityField(fields) {
    var candidates = ["geo", "location_name_en", "province", "jurisdiction", "city", "department"];
    for (var c = 0; c < candidates.length; c += 1) {
      for (var i = 0; i < fields.length; i += 1) {
        if (fields[i].name === candidates[c]) return candidates[c];
      }
    }
    return null;
  }

  function selectChartPlan(records, fields, forcedCol) {
    if (!Array.isArray(records) || !records.length || !Array.isArray(fields) || !fields.length) {
      return { mode: "none" };
    }
    var dateField = null;
    var numFields = [];
    var catField = null;
    for (var i = 0; i < fields.length; i += 1) {
      var f = fields[i];
      if (!dateField && (f.name === "date" || f.name.indexOf("date") !== -1)) dateField = f.name;
      if (f.type === "number" && !COUNTER_FIELDS[f.name] && numFields.length < 4) numFields.push(f.name);
      if (!catField && f.type === "string" && f.name !== "url" && f.name !== "notes") catField = f.name;
    }
    if (!numFields.length) {
      for (var nFallback = 0; nFallback < fields.length; nFallback += 1) {
        if (fields[nFallback].type === "number" && numFields.length < 4) numFields.push(fields[nFallback].name);
      }
    }

    if (forcedCol) {
      var chosen = null;
      for (var fc = 0; fc < fields.length; fc += 1) {
        if (fields[fc].name === forcedCol) {
          chosen = fields[fc];
          break;
        }
      }
      if (chosen && chosen.type === "number") {
        numFields = [chosen.name];
        if (!dateField) dateField = "__idx";
      } else if (chosen) {
        catField = chosen.name;
        numFields = [];
      }
    }

    if (dateField && numFields.length && records.length >= 2) {
      var ordered = sortRecordsByDate(records, dateField);
      var note = "";
      if (dateField !== "__idx") {
        var uniqueDates = {};
        var uniqueCount = 0;
        for (var u = 0; u < ordered.length; u += 1) {
          var dv = String(ordered[u][dateField] || "");
          if (dv && !uniqueDates[dv]) {
            uniqueDates[dv] = true;
            uniqueCount += 1;
          }
        }
        var isPanel = uniqueCount > 0 && ordered.length > uniqueCount * 1.4;
        if (isPanel) {
          var entityField = detectPanelEntityField(fields);
          if (entityField) {
            var canadaRows = ordered.filter(function (row) {
              var ev = String(row[entityField] || "").trim().toLowerCase();
              return ev === "canada" || ev === "ca";
            });
            if (canadaRows.length >= 2) {
              ordered = canadaRows;
              note = "Canada";
            } else {
              var latestDate = String(ordered[ordered.length - 1][dateField] || "");
              var latestSlice = ordered.filter(function (row) {
                return String(row[dateField] || "") === latestDate;
              });
              var barField = numFields[0];
              var latestPairs = [];
              var seenEnt = {};
              for (var lp = 0; lp < latestSlice.length; lp += 1) {
                var ent = String(latestSlice[lp][entityField] || "").trim();
                var val = Number(latestSlice[lp][barField]);
                if (!ent || seenEnt[ent] || !isFinite(val)) continue;
                seenEnt[ent] = true;
                latestPairs.push({ label: ent, value: val });
              }
              latestPairs.sort(function (a, b) { return b.value - a.value; });
              if (latestPairs.length >= 2) {
                return {
                  mode: "latest_bar",
                  entityField: entityField,
                  valueField: barField,
                  latestDate: latestDate,
                  pairs: latestPairs.slice(0, 8)
                };
              }
            }
          }
        }
      }
      return {
        mode: "timeseries",
        dateField: dateField,
        numFields: numFields,
        records: ordered,
        note: note
      };
    }

    if (catField) {
      return { mode: "category_bar", catField: catField, records: records };
    }
    return { mode: "none" };
  }

  if (typeof globalThis !== "undefined") {
    globalThis.__EYEEH_GOVDATA_PURE__ = {
      safeHttpsUrl: safeHttpsUrl,
      safeInternalPath: safeInternalPath,
      isValidDatasetId: isValidDatasetId,
      isValidJurCode: isValidJurCode,
      foldText: foldText,
      csvCell: csvCell,
      formatCadForLang: formatCadForLang,
      formatNumberForLang: formatNumberForLang,
      formatFixedForLang: formatFixedForLang,
      sortRecordsByDate: sortRecordsByDate,
      shortenCityLabel: shortenCityLabel,
      selectChartPlan: selectChartPlan
    };
  }

  if (typeof document === "undefined" || typeof window === "undefined") {
    return;
  }

  /* ---------- Browser Runtime Utilities ---------- */

  function currentLang() {
    return document.documentElement.lang === "fr" ? "fr" : "en";
  }

  function t(en, fr) {
    return currentLang() === "fr" ? fr : en;
  }

  function fmtNum(val) {
    return formatNumberForLang(val, currentLang());
  }

  function fmtFixed(val, digits) {
    return formatFixedForLang(val, digits, currentLang());
  }

  function formatCad(val) {
    return formatCadForLang(val, currentLang());
  }

  function tierLabel(tier) {
    var pair = TIER_MAP[String(tier || "").toLowerCase()];
    if (!pair) return String(tier || "");
    return currentLang() === "fr" ? pair[1] : pair[0];
  }

  function prefersReducedMotion() {
    try {
      return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    } catch (_err) {
      return false;
    }
  }

  function scrollToElement(el, block) {
    if (!el || typeof el.scrollIntoView !== "function") return;
    el.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: block || "start" });
  }

  function readPref(key, fallback) {
    try {
      return window.localStorage.getItem(key) || fallback;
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

  function clearNode(node) {
    while (node && node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function fetchJsonStrict(url, signal) {
    var opts = { method: "GET" };
    if (signal) {
      opts.signal = signal;
    } else if (typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function") {
      opts.signal = AbortSignal.timeout(15000);
    }
    return window.fetch(url, opts).then(function (res) {
      if (!res.ok) throw new Error("HTTP " + res.status);
      return res.json();
    });
  }

  function fetchShardsIndex() {
    if (!shardsIndexPromise) {
      shardsIndexPromise = fetchJsonStrict(API_ORIGIN + "/v1/catalog/shards-index.json").catch(function (err) {
        shardsIndexPromise = null;
        throw err;
      });
    }
    return shardsIndexPromise;
  }

  function fetchCatalogIndex() {
    if (!catalogPromise) {
      catalogPromise = fetchJsonStrict(API_ORIGIN + "/v1/catalog/index.json").catch(function (err) {
        catalogPromise = null;
        throw err;
      });
    }
    return catalogPromise;
  }

  function fetchSearchIndex() {
    if (!searchIndexPromise) {
      searchIndexPromise = fetchJsonStrict(API_ORIGIN + "/v1/catalog/search-index.json").catch(function (err) {
        searchIndexPromise = null;
        throw err;
      });
    }
    return searchIndexPromise;
  }

  function updateQueryParams(updates, pushHistory) {
    try {
      var nextUrl = new URL(window.location.href);
      var changed = false;
      for (var k in updates) {
        if (!Object.prototype.hasOwnProperty.call(updates, k)) continue;
        var val = updates[k];
        var prev = nextUrl.searchParams.get(k);
        if (val === null || val === undefined || val === "") {
          if (prev !== null) {
            nextUrl.searchParams.delete(k);
            changed = true;
          }
        } else if (prev !== String(val)) {
          nextUrl.searchParams.set(k, String(val));
          changed = true;
        }
      }
      if (!changed) return;
      if (pushHistory) {
        window.history.pushState(null, "", nextUrl.toString());
      } else {
        window.history.replaceState(null, "", nextUrl.toString());
      }
    } catch (_err) {
      /* ignore history errors */
    }
  }

  function updateTileAriaLabel(tile, lang) {
    var safeLang = lang === "fr" ? "fr" : "en";
    var title = tile.getAttribute("data-" + safeLang + "-title");
    if (!title) return;
    var code = tile.getAttribute("data-jur") || tile.getAttribute("data-heat-jur") || "";
    var heatVal = tile.getAttribute("data-heat-val") || "";
    var label = code ? title + " (" + code + ")" : title;
    if (heatVal) {
      label += (safeLang === "fr" ? " : " : ": ") + heatVal;
    }
    tile.setAttribute("title", label);
    tile.setAttribute("aria-label", label);
  }

  /* ---------- Language & Theme Switches ---------- */

  function applyLang(lang) {
    var safeLang = lang === "fr" ? "fr" : "en";
    document.documentElement.lang = safeLang;

    var docTitle = document.documentElement.getAttribute("data-" + safeLang + "-title");
    if (docTitle) {
      document.title = docTitle;
    }

    var nodes = document.querySelectorAll("[data-en][data-fr]");
    for (var i = 0; i < nodes.length; i += 1) {
      var el = nodes[i];
      var nextText = el.getAttribute("data-" + safeLang);
      if (nextText !== null) {
        el.textContent = nextText;
      }
    }

    var placeholders = document.querySelectorAll("[data-en-placeholder][data-fr-placeholder]");
    for (var p = 0; p < placeholders.length; p += 1) {
      var ph = placeholders[p].getAttribute("data-" + safeLang + "-placeholder");
      if (ph !== null) placeholders[p].setAttribute("placeholder", ph);
    }

    var ariaNodes = document.querySelectorAll("[data-en-aria-label][data-fr-aria-label]");
    for (var a = 0; a < ariaNodes.length; a += 1) {
      var al = ariaNodes[a].getAttribute("data-" + safeLang + "-aria-label");
      if (al !== null) ariaNodes[a].setAttribute("aria-label", al);
    }

    var tiles = document.querySelectorAll(".carto-tile[data-en-title][data-fr-title]");
    for (var j = 0; j < tiles.length; j += 1) {
      updateTileAriaLabel(tiles[j], safeLang);
    }

    var buttons = document.querySelectorAll(".lang-btn[data-lang-choice]");
    for (var k = 0; k < buttons.length; k += 1) {
      var btn = buttons[k];
      btn.setAttribute("aria-pressed", btn.getAttribute("data-lang-choice") === safeLang ? "true" : "false");
    }

    writePref(LANG_KEY, safeLang);
    for (var l = 0; l < langListeners.length; l += 1) {
      langListeners[l]();
    }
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

  function bindCopyButtons() {
    var buttons = document.querySelectorAll("[data-copy-target]");
    var feedback = document.getElementById("copy-feedback");
    for (var i = 0; i < buttons.length; i += 1) {
      buttons[i].addEventListener("click", function () {
        var targetId = this.getAttribute("data-copy-target");
        var codeEl = targetId ? document.getElementById(targetId) : null;
        if (!codeEl) return;
        var text = codeEl.textContent || "";
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard
            .writeText(text)
            .then(function () {
              if (feedback) feedback.textContent = t("Copied snippet to clipboard.", "Extrait copié dans le presse-papiers.");
            })
            .catch(function () {
              if (feedback) feedback.textContent = t("Copy manually by selecting the code block.", "Copiez manuellement en sélectionnant le bloc de code.");
            });
        } else if (feedback) {
          feedback.textContent = t("Copy manually by selecting the code block.", "Copiez manuellement en sélectionnant le bloc de code.");
        }
      });
    }
  }

  /* ---------- Live Catalog, Pulse & Federated Portals ---------- */

  function hydrateLiveCatalog() {
    if (typeof window.fetch !== "function") return;
    var probeStatus = document.getElementById("api-probe-status");
    var homeCount = document.getElementById("home-live-count");
    var loadedCatalog = null;
    var catalogFailed = false;

    function renderCatalogUi() {
      var isFr = currentLang() === "fr";
      if (catalogFailed) {
        if (probeStatus) {
          probeStatus.textContent = t(
            "Using local catalog seed (/assets/data/catalog-seed.json). Live API endpoint: " + API_ORIGIN + "/v1/catalog/index.json",
            "Utilisation du catalogue local (/assets/data/catalog-seed.json). Point d’accès API : " + API_ORIGIN + "/v1/catalog/index.json"
          );
        }
        return;
      }
      if (!loadedCatalog || !Array.isArray(loadedCatalog.datasets)) return;

      var liveCount = 0;
      var totalRecords = 0;
      var byId = {};
      for (var i = 0; i < loadedCatalog.datasets.length; i += 1) {
        var item = loadedCatalog.datasets[i];
        if (!item || !isValidDatasetId(item.dataset_id)) continue;
        byId[item.dataset_id] = item;
        if (item.status === "mirrored_live") {
          liveCount += 1;
          totalRecords += Number(item.record_count || 0);
        }
      }

      var allCards = document.querySelectorAll(".dataset-card[data-dataset-id]");
      for (var c = 0; c < allCards.length; c += 1) {
        var cid = allCards[c].getAttribute("data-dataset-id");
        var meta = cid ? byId[cid] : null;
        if (!meta || meta.status !== "mirrored_live") continue;
        var badge = allCards[c].querySelector('[data-status-badge="true"]');
        if (badge) {
          badge.classList.add("badge-live");
          var enTxt = "Live · " + formatNumberForLang(meta.record_count, "en") + " rows";
          var frTxt = "En direct · " + formatNumberForLang(meta.record_count, "fr") + " lignes";
          badge.setAttribute("data-en", enTxt);
          badge.setAttribute("data-fr", frTxt);
          badge.textContent = isFr ? frTxt : enTxt;
        }
      }

      if (probeStatus) {
        probeStatus.textContent = t(
          "Live API connected: " + liveCount + " of " + loadedCatalog.datasets.length + " datasets mirrored (" + fmtNum(totalRecords) + " normalized records) · Generated " + (loadedCatalog.generated_at || "recently") + ".",
          "API en direct connectée : " + liveCount + " sur " + loadedCatalog.datasets.length + " jeux copiés (" + fmtNum(totalRecords) + " enregistrements normalisés) · Généré " + (loadedCatalog.generated_at || "récemment") + "."
        );
      }
      if (homeCount) {
        homeCount.textContent = t(
          liveCount + " datasets mirrored live (" + fmtNum(totalRecords) + " normalized rows) via govdata-api.eyeeh.ca.",
          liveCount + " jeux copiés en direct (" + fmtNum(totalRecords) + " lignes normalisées) via govdata-api.eyeeh.ca."
        );
      }
      var pRecords = document.getElementById("pulse-records");
      if (pRecords) pRecords.textContent = fmtNum(totalRecords);
      var pBills = document.getElementById("pulse-bills");
      if (pBills && byId["ca-parl-bills"]) pBills.textContent = fmtNum(byId["ca-parl-bills"].record_count);
      var pRecalls = document.getElementById("pulse-recalls");
      if (pRecalls && byId["ca-recalls-safety"]) pRecalls.textContent = fmtNum(byId["ca-recalls-safety"].record_count);

      var jumpSel = document.getElementById("viewer-jump");
      if (jumpSel) {
        var viewerEl = document.getElementById("dataset-viewer");
        var activeDs = viewerEl && !viewerEl.hidden ? (viewerEl.getAttribute("data-active-dataset") || "") : "";
        if (!activeDs && viewerEl && !viewerEl.hidden) {
          var qsDs = new URLSearchParams(window.location.search).get("dataset") || "";
          if (isValidDatasetId(qsDs)) activeDs = qsDs;
        }
        var prevVal = jumpSel.value || activeDs;
        while (jumpSel.options.length > 1) jumpSel.remove(1);
        for (var j = 0; j < loadedCatalog.datasets.length; j += 1) {
          var ds = loadedCatalog.datasets[j];
          if (!ds || !isValidDatasetId(ds.dataset_id)) continue;
          var opt = document.createElement("option");
          opt.value = ds.dataset_id;
          var lbl = isFr ? (ds.title_fr || ds.title_en || ds.dataset_id) : (ds.title_en || ds.dataset_id);
          opt.textContent = "[" + (ds.jurisdiction || "") + "] " + lbl;
          jumpSel.appendChild(opt);
        }
        if (prevVal) jumpSel.value = prevVal;
      }
    }

    langListeners.push(renderCatalogUi);
    fetchCatalogIndex()
      .then(function (data) {
        loadedCatalog = data;
        catalogFailed = !data || !Array.isArray(data.datasets);
        renderCatalogUi();
      })
      .catch(function () {
        catalogFailed = true;
        renderCatalogUi();
      });
  }

  function hydratePulse() {
    var rateEl = document.getElementById("pulse-policy-rate");
    var fxEl = document.getElementById("pulse-fx");
    var cpiEl = document.getElementById("pulse-cpi");
    var yieldEl = document.getElementById("pulse-yield-10y");
    if (!rateEl && !fxEl && !cpiEl && !yieldEl) return;

    var pulseState = {
      rateVal: null,
      rateDate: "",
      fxVal: null,
      fxDate: "",
      cpiVal: null,
      cpiDate: "",
      yieldVal: null,
      yieldDate: ""
    };

    function renderPulseUi() {
      var prefix = t("As of ", "Au ");
      if (rateEl && pulseState.rateVal !== null) rateEl.textContent = fmtFixed(pulseState.rateVal, 2) + "%";
      if (fxEl && pulseState.fxVal !== null) fxEl.textContent = fmtFixed(pulseState.fxVal, 4);
      if (cpiEl && pulseState.cpiVal !== null) cpiEl.textContent = fmtFixed(pulseState.cpiVal, 1) + "%";
      if (yieldEl && pulseState.yieldVal !== null) yieldEl.textContent = fmtFixed(pulseState.yieldVal, 2) + "%";

      var pd = document.getElementById("pulse-policy-date");
      if (pd && pulseState.rateDate) pd.textContent = prefix + pulseState.rateDate;
      var fd = document.getElementById("pulse-fx-date");
      if (fd && pulseState.fxDate) fd.textContent = prefix + pulseState.fxDate;
      var cd = document.getElementById("pulse-cpi-date");
      if (cd && pulseState.cpiDate) cd.textContent = prefix + pulseState.cpiDate;
      var ys = document.getElementById("pulse-yield-sub");
      if (ys && pulseState.yieldDate) ys.textContent = prefix + pulseState.yieldDate;
    }

    langListeners.push(renderPulseUi);

    fetchJsonStrict(API_ORIGIN + "/v1/datasets/ca-boc-valet-rates/latest.json")
      .then(function (data) {
        if (!data || !Array.isArray(data.records)) return;
        var ordered = sortRecordsByDate(data.records, "date");
        for (var i = ordered.length - 1; i >= 0; i -= 1) {
          var row = ordered[i];
          if (pulseState.rateVal === null && row.policy_rate_pct !== null && row.policy_rate_pct !== undefined) {
            pulseState.rateVal = Number(row.policy_rate_pct);
            if (row.date) pulseState.rateDate = String(row.date);
          }
          if (pulseState.fxVal === null && row.usd_cad_fx !== null && row.usd_cad_fx !== undefined) {
            pulseState.fxVal = Number(row.usd_cad_fx);
            if (row.date) pulseState.fxDate = String(row.date);
          }
        }
        renderPulseUi();
      })
      .catch(function () {
        var pd = document.getElementById("pulse-policy-date");
        if (pd && !pulseState.rateDate) pd.textContent = t("Temporarily unavailable", "Temporairement indisponible");
      });

    if (cpiEl) {
      fetchJsonStrict(API_ORIGIN + "/v1/datasets/ca-boc-cpi-inflation/latest.json")
        .then(function (data) {
          if (!data || !Array.isArray(data.records)) return;
          var ordered = sortRecordsByDate(data.records, "date");
          for (var i = ordered.length - 1; i >= 0; i -= 1) {
            var row = ordered[i];
            if (row.cpi_total_pct !== null && row.cpi_total_pct !== undefined) {
              pulseState.cpiVal = Number(row.cpi_total_pct);
              if (row.date) pulseState.cpiDate = String(row.date);
              break;
            }
          }
          renderPulseUi();
        })
        .catch(function () {
          var cd = document.getElementById("pulse-cpi-date");
          if (cd && !pulseState.cpiDate) cd.textContent = t("Temporarily unavailable", "Temporairement indisponible");
        });
    }

    fetchJsonStrict(API_ORIGIN + "/v1/datasets/ca-boc-bond-yields/latest.json")
      .then(function (data) {
        if (!data || !Array.isArray(data.records)) return;
        var ordered = sortRecordsByDate(data.records, "date");
        for (var i = ordered.length - 1; i >= 0; i -= 1) {
          var row = ordered[i];
          if (yieldEl && row.yield_10y_pct !== null && row.yield_10y_pct !== undefined) {
            pulseState.yieldVal = Number(row.yield_10y_pct);
            if (row.date) pulseState.yieldDate = String(row.date);
            break;
          }
        }
        renderPulseUi();
      })
      .catch(function () {
        var ys = document.getElementById("pulse-yield-sub");
        if (ys && !pulseState.yieldDate) ys.textContent = t("Temporarily unavailable", "Temporairement indisponible");
      });
  }

  function hydrateFederatedPortals() {
    var homeStrip = document.getElementById("federated-strip");
    var expSection = document.getElementById("federated-explorer");
    if (!homeStrip && !expSection) return;

    var fedData = null;

    function renderFederated() {
      if (!fedData || !Array.isArray(fedData.portals)) return;
      var okPortals = fedData.portals.filter(function (p) {
        return p && p.status === "ok" && Array.isArray(p.samples) && p.samples.length > 0;
      });
      if (!okPortals.length) return;
      var isFr = currentLang() === "fr";

      if (homeStrip) {
        var sum = document.getElementById("federated-summary");
        var grid = document.getElementById("federated-grid");
        if (sum) {
          sum.textContent = t(
            okPortals.length + " of " + fedData.portals.length + " official Canadian portals actively sampled · Updated " + (fedData.generated_at || "recently") + ".",
            okPortals.length + " sur " + fedData.portals.length + " portails canadiens officiels échantillonnés · Mis à jour " + (fedData.generated_at || "récemment") + "."
          );
        }
        if (grid) {
          clearNode(grid);
          for (var i = 0; i < okPortals.length; i += 1) {
            var p = okPortals[i];
            var a = document.createElement("a");
            a.className = "portal-chip";
            a.href = safeHttpsUrl(p.portal_url) || "/portals/";
            a.rel = "noopener noreferrer";
            var jur = document.createElement("span");
            jur.className = "badge badge-jur";
            jur.textContent = p.jurisdiction || "";
            var nm = document.createElement("span");
            var pname = isFr ? (p.name_fr || p.name_en || p.portal_id) : (p.name_en || p.portal_id);
            nm.textContent = " " + pname + " (" + fmtNum(p.sampled_count) + ")";
            a.appendChild(jur);
            a.appendChild(nm);
            grid.appendChild(a);
          }
        }
        homeStrip.hidden = false;
      }

      if (expSection) {
        var expSum = document.getElementById("fed-exp-summary");
        var tbody = document.getElementById("fed-exp-tbody");
        if (expSum) {
          expSum.textContent = t(
            okPortals.length + " portals returned live catalog samples (up to 3 shown per portal).",
            okPortals.length + " portails ont retourné des échantillons en direct (jusqu’à 3 par portail)."
          );
        }
        if (tbody) {
          clearNode(tbody);
          for (var j = 0; j < okPortals.length; j += 1) {
            var portal = okPortals[j];
            var slice = portal.samples.slice(0, 3);
            var portalLabel = isFr ? (portal.name_fr || portal.name_en || portal.portal_id) : (portal.name_en || portal.portal_id);
            for (var s = 0; s < slice.length; s += 1) {
              var samp = slice[s];
              var tr = document.createElement("tr");
              var tdP = document.createElement("td");
              tdP.textContent = portalLabel;
              var tdJ = document.createElement("td");
              tdJ.textContent = portal.jurisdiction || "";
              var tdT = document.createElement("td");
              var titleText = samp.title || samp.name || samp.dataset_id || "—";
              var safeSampUrl = safeHttpsUrl(samp.url);
              if (safeSampUrl) {
                var link = document.createElement("a");
                link.href = safeSampUrl;
                link.rel = "noopener noreferrer";
                link.textContent = titleText;
                tdT.appendChild(link);
              } else {
                tdT.textContent = titleText;
              }
              var tdD = document.createElement("td");
              tdD.textContent = String(samp.modified || samp.updated_at || "—").slice(0, 10);
              tr.appendChild(tdP);
              tr.appendChild(tdJ);
              tr.appendChild(tdT);
              tr.appendChild(tdD);
              tbody.appendChild(tr);
            }
          }
        }
        expSection.hidden = false;
      }
    }

    langListeners.push(renderFederated);
    fetchJsonStrict(API_ORIGIN + "/v1/catalog/federated-portals.json")
      .then(function (data) {
        fedData = data;
        renderFederated();
      })
      .catch(function () {
        /* graceful static fallback */
      });
  }

  /* ---------- Metrics & SVG Charts ---------- */

  function renderMetrics(metricsEl, records, fields) {
    if (!metricsEl) return;
    clearNode(metricsEl);
    metricsEl.hidden = true;
    if (!records || !records.length) return;

    function addCard(label, value) {
      var card = document.createElement("div");
      card.className = "kpi-card";
      var l = document.createElement("span");
      l.className = "kpi-label";
      l.textContent = label;
      var v = document.createElement("span");
      v.className = "kpi-value kpi-value-sm";
      v.textContent = value;
      card.appendChild(l);
      card.appendChild(v);
      metricsEl.appendChild(card);
    }

    addCard(t("Rows", "Lignes"), fmtNum(records.length));
    addCard(t("Columns", "Colonnes"), fmtNum(fields.length));

    var dateField = null;
    var numField = null;
    for (var i = 0; i < fields.length; i += 1) {
      if (!dateField && fields[i].name.indexOf("date") !== -1) dateField = fields[i].name;
      if (!numField && fields[i].type === "number" && !COUNTER_FIELDS[fields[i].name]) numField = fields[i].name;
    }
    if (!numField) {
      for (var nf = 0; nf < fields.length; nf += 1) {
        if (fields[nf].type === "number") {
          numField = fields[nf].name;
          break;
        }
      }
    }

    var ordered = dateField ? sortRecordsByDate(records, dateField) : records;
    if (dateField) {
      var validDates = ordered
        .map(function (r) { return r[dateField]; })
        .filter(function (v) { return v !== null && v !== undefined && String(v).trim() !== ""; });
      if (validDates.length) {
        addCard(t("Date Range", "Période"), String(validDates[0]) + " → " + String(validDates[validDates.length - 1]));
      }
    }
    if (numField) {
      var entityField = detectPanelEntityField(fields);
      var sourceRows = ordered;
      if (entityField) {
        var canadaOnly = ordered.filter(function (row) {
          var ev = String(row[entityField] || "").trim().toLowerCase();
          return ev === "canada" || ev === "ca";
        });
        if (canadaOnly.length) sourceRows = canadaOnly;
      }
      var vals = [];
      for (var r = 0; r < sourceRows.length; r += 1) {
        var raw = sourceRows[r][numField];
        var n = Number(raw);
        if (raw !== null && raw !== undefined && raw !== "" && isFinite(n)) vals.push(n);
      }
      if (vals.length) {
        var minV = Math.min.apply(null, vals);
        var maxV = Math.max.apply(null, vals);
        var lastV = vals[vals.length - 1];
        var fmtVal = function (x) {
          return Math.abs(x) >= 1000 ? fmtNum(Math.round(x)) : fmtFixed(x, Math.abs(x) > 10 ? 2 : 3);
        };
        addCard(t("Latest ", "Dernier ") + numField, fmtVal(lastV));
        addCard("Min / Max", fmtVal(minV) + " / " + fmtVal(maxV));
      }
    }
    metricsEl.hidden = false;
  }

  function renderSvgBarChart(host, pairs, labelMaxLen, ariaLabel) {
    if (!host) return;
    clearNode(host);
    if (!pairs || !pairs.length) {
      var empty = document.createElement("p");
      empty.className = "hint-line";
      empty.textContent = t("No chart data available yet.", "Aucune donnée graphique disponible.");
      host.appendChild(empty);
      return;
    }
    var maxVal = 0;
    for (var i = 0; i < pairs.length; i += 1) {
      var v = Number(pairs[i].value);
      if (isFinite(v) && v > maxVal) maxVal = v;
    }
    if (maxVal <= 0) maxVal = 1;
    var w = 680;
    var rowH = 24;
    var h = pairs.length * rowH + 10;
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    svg.setAttribute("class", "chart-svg");
    svg.setAttribute("role", "img");
    var safeAria = ariaLabel || t("Horizontal bar chart", "Graphique à barres horizontales");
    svg.setAttribute("aria-label", safeAria);

    var svgTitle = document.createElementNS(SVG_NS, "title");
    svgTitle.textContent = safeAria;
    svg.appendChild(svgTitle);

    var cap = labelMaxLen || 30;
    for (var idx = 0; idx < pairs.length; idx += 1) {
      var p = pairs[idx];
      var y = idx * rowH + 6;
      var num = Number(p.value);
      var ratio = isFinite(num) && num > 0 ? num / maxVal : 0;
      var barW = ratio > 0 ? Math.max(4, ratio * 220) : 2;
      var fullLabel = String(p.label || "");
      var dispLabel = fullLabel.length > cap ? fullLabel.slice(0, cap - 1) + "…" : fullLabel;
      var dispVal = p.display || fmtNum(p.value);

      var lbl = document.createElementNS(SVG_NS, "text");
      lbl.setAttribute("x", "4");
      lbl.setAttribute("y", String(y + 13));
      lbl.setAttribute("class", "chart-label");
      lbl.textContent = dispLabel;
      svg.appendChild(lbl);

      var rect = document.createElementNS(SVG_NS, "rect");
      rect.setAttribute("x", "225");
      rect.setAttribute("y", String(y + 2));
      rect.setAttribute("width", barW.toFixed(1));
      rect.setAttribute("height", "14");
      rect.setAttribute("rx", "3");
      rect.setAttribute("class", "chart-bar");
      var tip = document.createElementNS(SVG_NS, "title");
      tip.textContent = fullLabel + ": " + dispVal;
      rect.appendChild(tip);
      svg.appendChild(rect);

      var valTxt = document.createElementNS(SVG_NS, "text");
      valTxt.setAttribute("x", String(233 + barW));
      valTxt.setAttribute("y", String(y + 13));
      valTxt.setAttribute("class", "chart-label");
      valTxt.textContent = dispVal;
      svg.appendChild(valTxt);
    }
    host.appendChild(svg);
  }

  function renderChart(chartWrap, chartHost, chartTitle, records, fields, forcedCol) {
    if (!chartHost) return;
    clearNode(chartHost);
    if (chartWrap) chartWrap.hidden = true;
    var plan = selectChartPlan(records, fields, forcedCol);
    if (plan.mode === "none") return;

    if (plan.mode === "latest_bar") {
      var barPairs = plan.pairs.map(function (item) {
        return {
          label: shortenCityLabel(item.label),
          value: item.value,
          display: fmtNum(item.value)
        };
      });
      var latestTitle = plan.valueField + " (" + plan.latestDate + ")";
      if (chartTitle) chartTitle.textContent = latestTitle;
      renderSvgBarChart(chartHost, barPairs, 28, latestTitle);
      if (chartWrap) chartWrap.hidden = false;
      return;
    }

    if (plan.mode === "timeseries") {
      var ordered = plan.records;
      var dateField = plan.dateField;
      var numFields = plan.numFields;
      var seriesList = [];
      var globalMin = Infinity;
      var globalMax = -Infinity;
      for (var s = 0; s < numFields.length; s += 1) {
        var nf = numFields[s];
        var pts = [];
        for (var p = 0; p < ordered.length; p += 1) {
          var raw = ordered[p][nf];
          if (raw === null || raw === undefined || raw === "") continue;
          var yVal = Number(raw);
          if (isFinite(yVal)) {
            pts.push({ idx: p, x: dateField === "__idx" ? "#" + (p + 1) : String(ordered[p][dateField] || ""), y: yVal });
            if (yVal < globalMin) globalMin = yVal;
            if (yVal > globalMax) globalMax = yVal;
          }
        }
        if (pts.length >= 2) seriesList.push({ name: nf, pts: pts });
      }
      if (seriesList.length && isFinite(globalMin) && isFinite(globalMax)) {
        var span = globalMax - globalMin || 1;
        var w = 680;
        var twoRowLegend = seriesList.length > 2 && seriesList.some(function (sr) { return sr.name.length > 14; });
        var topPad = twoRowLegend ? 38 : 26;
        var botPad = 24;
        var padX = 26;
        var h = twoRowLegend ? 178 : 165;
        var svg = document.createElementNS(SVG_NS, "svg");
        svg.setAttribute("viewBox", "0 0 " + w + " " + h);
        svg.setAttribute("class", "chart-svg");
        svg.setAttribute("role", "img");
        var ariaText = seriesList.map(function (x) { return x.name; }).join(", ") + " " + t("time series", "série chronologique");
        svg.setAttribute("aria-label", ariaText);
        var svgTitle = document.createElementNS(SVG_NS, "title");
        svgTitle.textContent = ariaText;
        svg.appendChild(svgTitle);

        var lineClasses = ["chart-line", "chart-line-2", "chart-line-3", "chart-line-4"];
        var perRow = twoRowLegend ? 2 : seriesList.length;
        var colStride = Math.floor((w - padX * 2) / Math.max(1, perRow));

        for (var si = 0; si < seriesList.length; si += 1) {
          var ser = seriesList[si];
          var dParts = [];
          for (var k = 0; k < ser.pts.length; k += 1) {
            var px = padX + (ser.pts[k].idx / Math.max(1, ordered.length - 1)) * (w - padX * 2);
            var py = h - botPad - ((ser.pts[k].y - globalMin) / span) * (h - topPad - botPad);
            dParts.push((k === 0 ? "M" : "L") + px.toFixed(1) + "," + py.toFixed(1));
          }
          var path = document.createElementNS(SVG_NS, "path");
          path.setAttribute("d", dParts.join(" "));
          path.setAttribute("class", lineClasses[si] || "chart-line");
          var pTitle = document.createElementNS(SVG_NS, "title");
          var firstPt = ser.pts[0];
          var lastPt = ser.pts[ser.pts.length - 1];
          pTitle.textContent = ser.name + ": " + firstPt.x + " (" + firstPt.y + ") → " + lastPt.x + " (" + lastPt.y + ")";
          path.appendChild(pTitle);
          svg.appendChild(path);

          var legRow = twoRowLegend ? Math.floor(si / 2) : 0;
          var legCol = twoRowLegend ? si % 2 : si;
          var leg = document.createElementNS(SVG_NS, "text");
          leg.setAttribute("x", String(padX + legCol * colStride));
          leg.setAttribute("y", String(14 + legRow * 15));
          leg.setAttribute("class", "chart-legend-" + ((si % 4) + 1));
          var maxLegChars = Math.max(10, Math.floor(colStride / 7.5));
          var legName = ser.name.length > maxLegChars ? ser.name.slice(0, maxLegChars - 1) + "…" : ser.name;
          leg.textContent = "■ " + legName;
          var legTip = document.createElementNS(SVG_NS, "title");
          legTip.textContent = ser.name;
          leg.appendChild(legTip);
          svg.appendChild(leg);
        }

        var fmtAxisVal = function (v) {
          return Math.abs(v) >= 1000 ? fmtNum(Math.round(v)) : fmtFixed(v, 3);
        };
        var startLbl = dateField === "__idx" ? "#1" : String(ordered[0][dateField] || "");
        var endLbl = dateField === "__idx" ? "#" + ordered.length : String(ordered[ordered.length - 1][dateField] || "");

        var tMin = document.createElementNS(SVG_NS, "text");
        tMin.setAttribute("x", String(padX));
        tMin.setAttribute("y", String(h - 6));
        tMin.setAttribute("class", "chart-label");
        tMin.textContent = (startLbl ? startLbl + " · " : "") + "min " + fmtAxisVal(globalMin);
        svg.appendChild(tMin);

        var tMax = document.createElementNS(SVG_NS, "text");
        tMax.setAttribute("x", String(w - padX));
        tMax.setAttribute("y", String(h - 6));
        tMax.setAttribute("text-anchor", "end");
        tMax.setAttribute("class", "chart-label");
        tMax.textContent = (endLbl ? endLbl + " · " : "") + "max " + fmtAxisVal(globalMax);
        svg.appendChild(tMax);

        if (chartTitle) {
          var suffix = plan.note ? " (" + plan.note + ")" : "";
          chartTitle.textContent = seriesList.map(function (x) { return x.name; }).join(" · ") + suffix;
        }
        chartHost.appendChild(svg);
        if (chartWrap) chartWrap.hidden = false;
        return;
      }
    }

    if (plan.mode === "category_bar" && plan.catField) {
      var catField = plan.catField;
      var counts = {};
      var emptyLbl = t("(empty)", "(vide)");
      for (var r = 0; r < records.length; r += 1) {
        var rawCat = records[r][catField];
        var key = rawCat ? String(rawCat).slice(0, 48) : emptyLbl;
        counts[key] = (counts[key] || 0) + 1;
      }
      var pairs = [];
      for (var ck in counts) {
        if (Object.prototype.hasOwnProperty.call(counts, ck)) pairs.push({ label: ck, value: counts[ck], display: fmtNum(counts[ck]) });
      }
      pairs.sort(function (a, b) { return b.value - a.value; });
      pairs = pairs.slice(0, 8);
      if (pairs.length < 2) return;

      var catTitle = t("Top values — ", "Principales valeurs — ") + catField;
      if (chartTitle) chartTitle.textContent = catTitle;
      renderSvgBarChart(chartHost, pairs, 30, t("Top categories by ", "Principales catégories par ") + catField);
      if (chartWrap) chartWrap.hidden = false;
    }
  }

  /* ---------- Interactive Dataset Viewer (/explore/) ---------- */

  function initDatasetViewer() {
    var viewer = document.getElementById("dataset-viewer");
    if (!viewer) return;

    var titleEl = document.getElementById("viewer-title");
    var summaryEl = document.getElementById("viewer-summary");
    var badgesEl = document.getElementById("viewer-badges");
    var metricsEl = document.getElementById("viewer-metrics");
    var shardsBar = document.getElementById("viewer-shards");
    var closeBtn = document.getElementById("viewer-close");
    var pubEl = document.getElementById("viewer-publisher");
    var mirEl = document.getElementById("viewer-mirrored");
    var licLink = document.getElementById("viewer-license-link");
    var upLink = document.getElementById("viewer-upstream-link");
    var attrEl = document.getElementById("viewer-attribution");
    var shaEl = document.getElementById("viewer-sha256");
    var copyShaBtn = document.getElementById("viewer-copy-sha");
    var copyStatus = document.getElementById("viewer-copy-status");
    var dlJson = document.getElementById("viewer-dl-json");
    var dlCsv = document.getElementById("viewer-dl-csv");
    var dlManifest = document.getElementById("viewer-dl-manifest");
    var exportBtn = document.getElementById("viewer-export-csv");
    var chartWrap = document.getElementById("viewer-chart-wrap");
    var chartTitle = document.getElementById("viewer-chart-title");
    var chartHost = document.getElementById("viewer-chart");
    var chartColSel = document.getElementById("viewer-chart-col");
    var jumpSel = document.getElementById("viewer-jump");
    var searchEl = document.getElementById("viewer-search");
    var pageSizeEl = document.getElementById("viewer-page-size");
    var statusEl = document.getElementById("viewer-status");
    var theadRow = document.getElementById("viewer-thead-row");
    var tbody = document.getElementById("viewer-tbody");
    var prevBtn = document.getElementById("viewer-prev");
    var nextBtn = document.getElementById("viewer-next");
    var pageLabel = document.getElementById("viewer-page-label");

    var state = {
      datasetId: "",
      manifest: null,
      fields: [],
      fieldsKey: "",
      records: [],
      filtered: [],
      sortKey: "",
      sortAsc: true,
      page: 1,
      pageSize: 25,
      latestSha256: "—",
      activeSha256: "—",
      shardsMatch: null,
      activeShardPartition: "",
      loadError: ""
    };

    var datasetReqSeq = 0;
    var shardReqSeq = 0;
    var datasetController = null;
    var shardController = null;
    var lastTriggerEl = null;

    function abortInFlight() {
      if (datasetController) {
        try { datasetController.abort(); } catch (_e) { /* ignore */ }
        datasetController = null;
      }
      if (shardController) {
        try { shardController.abort(); } catch (_e) { /* ignore */ }
        shardController = null;
      }
    }

    function updateHeaderSortIndicators() {
      var ths = theadRow.querySelectorAll("th[data-col-name]");
      for (var i = 0; i < ths.length; i += 1) {
        var th = ths[i];
        var col = th.getAttribute("data-col-name");
        var isActive = state.sortKey === col;
        th.setAttribute("aria-sort", isActive ? (state.sortAsc ? "ascending" : "descending") : "none");
        var arrow = th.querySelector(".sort-arrow");
        if (arrow) arrow.textContent = isActive ? (state.sortAsc ? "↑" : "↓") : "";
      }
    }

    function ensureTableHeader() {
      var nextKey = state.fields.map(function (f) { return f.name; }).join("|");
      if (nextKey === state.fieldsKey && theadRow.children.length === state.fields.length) {
        updateHeaderSortIndicators();
        return;
      }
      state.fieldsKey = nextKey;
      clearNode(theadRow);
      for (var h = 0; h < state.fields.length; h += 1) {
        var fld = state.fields[h];
        var th = document.createElement("th");
        th.setAttribute("scope", "col");
        th.setAttribute("data-col-name", fld.name);
        th.setAttribute("aria-sort", state.sortKey === fld.name ? (state.sortAsc ? "ascending" : "descending") : "none");
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "sort-btn";
        btn.setAttribute("data-sort-key", fld.name);
        var labelSpan = document.createElement("span");
        labelSpan.textContent = fld.name;
        var arrowSpan = document.createElement("span");
        arrowSpan.className = "sort-arrow";
        arrowSpan.setAttribute("aria-hidden", "true");
        arrowSpan.textContent = state.sortKey === fld.name ? (state.sortAsc ? "↑" : "↓") : "";
        btn.appendChild(labelSpan);
        btn.appendChild(arrowSpan);
        btn.addEventListener("click", function () {
          var nextCol = this.getAttribute("data-sort-key");
          if (state.sortKey === nextCol) state.sortAsc = !state.sortAsc;
          else {
            state.sortKey = nextCol;
            state.sortAsc = true;
          }
          state.page = 1;
          renderRows();
        });
        th.appendChild(btn);
        theadRow.appendChild(th);
      }
    }

    function renderManifestMeta() {
      if (!state.manifest) return;
      var m = state.manifest;
      var isFr = currentLang() === "fr";
      titleEl.textContent = isFr ? (m.title_fr || m.title_en) : m.title_en;
      summaryEl.textContent = isFr ? (m.summary_fr || m.summary_en || "") : (m.summary_en || "");
      pubEl.textContent = isFr ? (m.publisher_fr || m.publisher_en || "—") : (m.publisher_en || "—");
      mirEl.textContent = m.mirrored_at || "—";
      licLink.textContent = m.license_id || "—";
      licLink.href = safeHttpsUrl(m.license_url) || "https://open.canada.ca/";
      upLink.href = safeHttpsUrl(m.upstream_portal_url) || "https://open.canada.ca/";
      attrEl.textContent = isFr ? (m.attribution_fr || m.attribution_en || "") : (m.attribution_en || "");
      shaEl.textContent = state.activeSha256 || "—";

      clearNode(badgesEl);
      var b1 = document.createElement("span");
      b1.className = "badge badge-live";
      b1.textContent = t("Mirrored Live", "Copié en direct");
      var b2 = document.createElement("span");
      b2.className = "badge badge-jur";
      b2.textContent = m.jurisdiction || "";
      var b3 = document.createElement("span");
      b3.className = "badge badge-tier";
      b3.textContent = tierLabel(m.tier);
      badgesEl.appendChild(b1);
      badgesEl.appendChild(b2);
      badgesEl.appendChild(b3);
    }

    function renderShardsBar() {
      if (!shardsBar) return;
      clearNode(shardsBar);
      shardsBar.hidden = true;
      var match = state.shardsMatch;
      if (!match || !Array.isArray(match.shards) || !match.shards.length) return;
      var baseUrl = API_ORIGIN + "/v1/datasets/" + state.datasetId;

      var lbl = document.createElement("span");
      lbl.className = "sha-label";
      lbl.textContent = t("Shards:", "Partitions :");
      shardsBar.appendChild(lbl);

      function makeShardBtn(text, partitionKey, jsonUrl, csvUrl, shaHex, labelSuffix) {
        var safeJson = safeHttpsUrl(jsonUrl, API_ORIGIN);
        var safeCsv = safeHttpsUrl(csvUrl, API_ORIGIN);
        if (!safeJson) return;
        var isActive = state.activeShardPartition === partitionKey;
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "shard-btn";
        btn.setAttribute("aria-pressed", isActive ? "true" : "false");
        btn.textContent = text;
        btn.addEventListener("click", function () {
          if (shardController) {
            try { shardController.abort(); } catch (_e) { /* ignore */ }
          }
          shardReqSeq += 1;
          var myShardSeq = shardReqSeq;
          var myDatasetId = state.datasetId;
          shardController = typeof AbortController === "function" ? new AbortController() : null;

          state.activeShardPartition = partitionKey;
          var allB = shardsBar.querySelectorAll(".shard-btn");
          for (var bi = 0; bi < allB.length; bi += 1) allB[bi].setAttribute("aria-pressed", "false");
          btn.setAttribute("aria-pressed", "true");

          statusEl.textContent = t("Loading " + labelSuffix + "...", "Chargement de " + labelSuffix + "...");
          dlJson.href = safeJson;
          dlCsv.href = safeCsv || safeJson;
          dlJson.textContent = safeJson.split("/").pop() || "latest.json";
          dlCsv.textContent = (safeCsv || "").split("/").pop() || "latest.csv";
          state.activeSha256 = shaHex || state.latestSha256 || "—";
          shaEl.textContent = state.activeSha256;

          fetchJsonStrict(safeJson, shardController ? shardController.signal : undefined)
            .then(function (shData) {
              if (myShardSeq !== shardReqSeq || state.datasetId !== myDatasetId) return;
              state.fields = Array.isArray(shData.fields) ? shData.fields : state.fields;
              state.records = Array.isArray(shData.records) ? shData.records : [];
              state.page = 1;
              renderMetrics(metricsEl, state.records, state.fields);
              renderChart(chartWrap, chartHost, chartTitle, state.records, state.fields, chartColSel ? chartColSel.value : "");
              renderRows();
            })
            .catch(function (err) {
              if (err && err.name === "AbortError") return;
              if (myShardSeq !== shardReqSeq || state.datasetId !== myDatasetId) return;
              statusEl.textContent = t("Failed to load shard " + labelSuffix + ".", "Échec du chargement de la partition " + labelSuffix + ".");
            });
        });
        shardsBar.appendChild(btn);
      }

      makeShardBtn(t("Latest", "Plus récent"), "", baseUrl + "/latest.json", baseUrl + "/latest.csv", state.latestSha256, "latest.json");
      for (var p = 0; p < match.shards.length; p += 1) {
        var sh = match.shards[p];
        makeShardBtn(
          sh.partition + " (" + fmtNum(sh.record_count) + ")",
          String(sh.partition || ""),
          sh.json_url,
          sh.csv_url,
          sh.sha256_json || "—",
          t("shard ", "partition ") + sh.partition
        );
      }
      shardsBar.hidden = false;
    }

    function renderRows() {
      var q = foldText((searchEl ? searchEl.value : "").trim());
      state.filtered = state.records.filter(function (row) {
        if (!q) return true;
        for (var i = 0; i < state.fields.length; i += 1) {
          var v = row[state.fields[i].name];
          if (v !== null && v !== undefined && foldText(v).indexOf(q) !== -1) return true;
        }
        return false;
      });

      if (state.sortKey) {
        var sk = state.sortKey;
        var dir = state.sortAsc ? 1 : -1;
        state.filtered.sort(function (a, b) {
          var av = a[sk];
          var bv = b[sk];
          if (av === bv) return 0;
          if (av === null || av === undefined || av === "") return 1;
          if (bv === null || bv === undefined || bv === "") return -1;
          var an = Number(av);
          var bn = Number(bv);
          if (isFinite(an) && isFinite(bn)) return (an - bn) * dir;
          return String(av).localeCompare(String(bv)) * dir;
        });
      }

      var totalPages = Math.max(1, Math.ceil(state.filtered.length / state.pageSize));
      if (state.page > totalPages) state.page = totalPages;
      var start = (state.page - 1) * state.pageSize;
      var slice = state.filtered.slice(start, start + state.pageSize);

      ensureTableHeader();

      clearNode(tbody);
      var srcLinkText = t("Source link", "Lien source");
      for (var r = 0; r < slice.length; r += 1) {
        var row = slice[r];
        var tr = document.createElement("tr");
        for (var c = 0; c < state.fields.length; c += 1) {
          var key = state.fields[c].name;
          var td = document.createElement("td");
          var val = row[key];
          var safeRowUrl = key === "url" ? safeHttpsUrl(val) : "";
          if (safeRowUrl) {
            var a = document.createElement("a");
            a.href = safeRowUrl;
            a.rel = "noopener noreferrer";
            a.textContent = srcLinkText;
            td.appendChild(a);
          } else {
            td.textContent = val === null || val === undefined ? "—" : String(val);
          }
          tr.appendChild(td);
        }
        tbody.appendChild(tr);
      }

      statusEl.textContent = t(
        "Showing " + fmtNum(slice.length) + " of " + fmtNum(state.filtered.length) + " matching rows (" + fmtNum(state.records.length) + " total mirrored).",
        fmtNum(slice.length) + " sur " + fmtNum(state.filtered.length) + " lignes correspondantes (" + fmtNum(state.records.length) + " au total)."
      );
      pageLabel.textContent = t("Page ", "Page ") + state.page + " / " + totalPages;
      prevBtn.disabled = state.page <= 1;
      nextBtn.disabled = state.page >= totalPages;
      if (exportBtn) exportBtn.disabled = !state.fields.length || !state.filtered.length;
    }

    function refreshViewerLanguage() {
      if (viewer.hidden || !state.datasetId) return;
      if (state.loadError) {
        titleEl.textContent = state.datasetId + " — " + t("Mirror Not Yet Available", "Miroir non disponible");
        statusEl.textContent = t(
          "Could not load mirrored data (" + state.loadError + ").",
          "Impossible de charger les données copiées (" + state.loadError + ")."
        );
        return;
      }
      if (state.manifest) {
        renderManifestMeta();
        renderMetrics(metricsEl, state.records, state.fields);
        renderChart(chartWrap, chartHost, chartTitle, state.records, state.fields, chartColSel ? chartColSel.value : "");
        renderShardsBar();
        renderRows();
      }
    }

    function openDataset(datasetId, opts) {
      var options = opts || {};
      if (!isValidDatasetId(datasetId)) return;

      abortInFlight();
      datasetReqSeq += 1;
      shardReqSeq += 1;
      var mySeq = datasetReqSeq;
      datasetController = typeof AbortController === "function" ? new AbortController() : null;
      var sig = datasetController ? datasetController.signal : undefined;

      state.datasetId = datasetId;
      state.manifest = null;
      state.fields = [];
      state.fieldsKey = "";
      state.records = [];
      state.filtered = [];
      state.sortKey = "";
      state.sortAsc = true;
      state.page = 1;
      state.latestSha256 = "—";
      state.activeSha256 = "—";
      state.shardsMatch = null;
      state.activeShardPartition = "";
      state.loadError = "";

      if (searchEl) searchEl.value = "";
      copyStatus.textContent = "";
      viewer.setAttribute("data-active-dataset", datasetId);
      viewer.hidden = false;
      if (jumpSel) jumpSel.value = datasetId;
      titleEl.textContent = t("Loading " + datasetId + "...", "Chargement de " + datasetId + "...");
      summaryEl.textContent = "";
      pubEl.textContent = "—";
      mirEl.textContent = "—";
      licLink.textContent = "—";
      licLink.href = "https://open.canada.ca/";
      upLink.href = "https://open.canada.ca/";
      attrEl.textContent = "";
      shaEl.textContent = "—";
      statusEl.textContent = t(
        "Fetching manifest and normalized shard from govdata-api.eyeeh.ca...",
        "Récupération du manifeste et des données normalisées sur govdata-api.eyeeh.ca..."
      );
      clearNode(theadRow);
      clearNode(tbody);
      clearNode(badgesEl);
      if (shardsBar) {
        clearNode(shardsBar);
        shardsBar.hidden = true;
      }
      if (exportBtn) exportBtn.disabled = true;

      var baseUrl = API_ORIGIN + "/v1/datasets/" + datasetId;
      dlJson.href = baseUrl + "/latest.json";
      dlCsv.href = baseUrl + "/latest.csv";
      dlManifest.href = baseUrl + "/manifest.json";
      dlJson.textContent = "latest.json";
      dlCsv.textContent = "latest.csv";

      if (!options.fromPopstate) {
        updateQueryParams({ dataset: datasetId }, !options.initialLoad);
      }

      scrollToElement(viewer, "start");
      if (options.moveFocus && titleEl && typeof titleEl.focus === "function") {
        titleEl.focus({ preventScroll: true });
      }

      Promise.all([
        fetchJsonStrict(baseUrl + "/manifest.json", sig),
        fetchJsonStrict(baseUrl + "/latest.json", sig)
      ])
        .then(function (pair) {
          if (mySeq !== datasetReqSeq) return;
          var manifest = pair[0];
          var data = pair[1];
          state.manifest = manifest;

          var jsonArt = null;
          if (Array.isArray(manifest.artifacts)) {
            for (var a = 0; a < manifest.artifacts.length; a += 1) {
              if (manifest.artifacts[a].format === "json") {
                jsonArt = manifest.artifacts[a];
                break;
              }
            }
          }
          state.latestSha256 = jsonArt && jsonArt.sha256 ? jsonArt.sha256 : "—";
          state.activeSha256 = state.latestSha256;

          renderManifestMeta();

          state.fields = Array.isArray(data.fields) ? data.fields : [];
          state.records = Array.isArray(data.records) ? data.records : [];
          if (jumpSel) jumpSel.value = datasetId;
          if (chartColSel) {
            clearNode(chartColSel);
            var autoOpt = document.createElement("option");
            autoOpt.value = "";
            autoOpt.setAttribute("data-en", "Auto");
            autoOpt.setAttribute("data-fr", "Automatique");
            autoOpt.textContent = t("Auto", "Automatique");
            chartColSel.appendChild(autoOpt);
            for (var cf = 0; cf < state.fields.length; cf += 1) {
              if (state.fields[cf].name === "url" || state.fields[cf].name === "notes") continue;
              var opt = document.createElement("option");
              opt.value = state.fields[cf].name;
              opt.textContent = state.fields[cf].name + " (" + state.fields[cf].type + ")";
              chartColSel.appendChild(opt);
            }
          }
          renderMetrics(metricsEl, state.records, state.fields);
          renderChart(chartWrap, chartHost, chartTitle, state.records, state.fields, "");
          renderRows();

          if (shardsBar) {
            fetchShardsIndex()
              .then(function (si) {
                if (mySeq !== datasetReqSeq || !si || !Array.isArray(si.datasets)) return;
                var match = null;
                for (var s = 0; s < si.datasets.length; s += 1) {
                  if (si.datasets[s].dataset_id === datasetId) {
                    match = si.datasets[s];
                    break;
                  }
                }
                state.shardsMatch = match;
                renderShardsBar();
              })
              .catch(function () {
                /* shards optional */
              });
          }
        })
        .catch(function (err) {
          if (err && err.name === "AbortError") return;
          if (mySeq !== datasetReqSeq) return;
          state.loadError = String((err && err.message) || err);
          titleEl.textContent = datasetId + " — " + t("Mirror Not Yet Available", "Miroir non disponible");
          statusEl.textContent = t(
            "Could not load mirrored data from " + baseUrl + " (" + state.loadError + ").",
            "Impossible de charger les données copiées depuis " + baseUrl + " (" + state.loadError + ")."
          );
          chartWrap.hidden = true;
          if (metricsEl) metricsEl.hidden = true;
        });
    }

    function closeViewer(fromPopstate) {
      abortInFlight();
      datasetReqSeq += 1;
      shardReqSeq += 1;
      state.datasetId = "";
      viewer.removeAttribute("data-active-dataset");
      viewer.hidden = true;
      if (jumpSel) jumpSel.value = "";
      if (!fromPopstate) {
        updateQueryParams({ dataset: "" }, true);
      }
      var exploreSearch = document.getElementById("explore-q");
      if (lastTriggerEl && lastTriggerEl.isConnected && !lastTriggerEl.closest("[hidden]") && typeof lastTriggerEl.focus === "function") {
        lastTriggerEl.focus();
      } else if (exploreSearch && exploreSearch.isConnected && typeof exploreSearch.focus === "function") {
        exploreSearch.focus();
      }
      lastTriggerEl = null;
    }

    var inspectBtns = document.querySelectorAll("[data-inspect-id]");
    for (var i = 0; i < inspectBtns.length; i += 1) {
      inspectBtns[i].addEventListener("click", function (ev) {
        ev.preventDefault();
        lastTriggerEl = this;
        openDataset(this.getAttribute("data-inspect-id"), { moveFocus: true });
      });
    }
    if (closeBtn) {
      closeBtn.addEventListener("click", function () {
        closeViewer(false);
      });
    }
    if (chartColSel) {
      chartColSel.addEventListener("change", function () {
        renderChart(chartWrap, chartHost, chartTitle, state.records, state.fields, chartColSel.value);
      });
    }
    if (jumpSel) {
      jumpSel.addEventListener("change", function () {
        if (jumpSel.value) openDataset(jumpSel.value, { moveFocus: true });
      });
    }
    if (searchEl) searchEl.addEventListener("input", function () { state.page = 1; renderRows(); });
    if (pageSizeEl) pageSizeEl.addEventListener("change", function () { state.pageSize = Number(pageSizeEl.value) || 25; state.page = 1; renderRows(); });
    if (prevBtn) prevBtn.addEventListener("click", function () { if (state.page > 1) { state.page -= 1; renderRows(); } });
    if (nextBtn) nextBtn.addEventListener("click", function () { state.page += 1; renderRows(); });
    if (copyShaBtn) {
      copyShaBtn.addEventListener("click", function () {
        var text = shaEl.textContent || "";
        if (!text || text === "—") return;
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard
            .writeText(text)
            .then(function () { copyStatus.textContent = t("Copied!", "Copié !"); })
            .catch(function () { copyStatus.textContent = t("Select & copy manually.", "Sélectionnez et copiez manuellement."); });
        } else {
          copyStatus.textContent = t("Select & copy manually.", "Sélectionnez et copiez manuellement.");
        }
      });
    }
    if (exportBtn) {
      exportBtn.addEventListener("click", function () {
        if (!state.fields.length || !state.filtered.length) return;
        var names = state.fields.map(function (f) { return f.name; });
        var lines = [names.map(csvCell).join(",")];
        for (var r = 0; r < state.filtered.length; r += 1) {
          var row = state.filtered[r];
          lines.push(names.map(function (n) { return csvCell(row[n]); }).join(","));
        }
        var blob = new Blob([lines.join("\n") + "\n"], { type: "text/csv;charset=utf-8" });
        var url = URL.createObjectURL(blob);
        var link = document.createElement("a");
        link.href = url;
        link.download = (state.datasetId || "dataset") + "-filtered.csv";
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        window.setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      });
    }

    window.addEventListener("popstate", function () {
      var req = new URLSearchParams(window.location.search).get("dataset");
      if (req && isValidDatasetId(req)) {
        if (req !== state.datasetId || viewer.hidden) {
          openDataset(req, { fromPopstate: true });
        }
      } else if (!viewer.hidden) {
        closeViewer(true);
      }
    });

    langListeners.push(refreshViewerLanguage);

    var requested = new URLSearchParams(window.location.search).get("dataset");
    if (requested) openDataset(requested, { initialLoad: true });
  }

  /* ---------- Explore & Static Table Filters ---------- */

  function initExploreFilters() {
    var form = document.getElementById("explore-filter-form");
    var grid = document.getElementById("explore-grid");
    var status = document.getElementById("explore-status");
    if (!form || !grid || !status) return;

    var qInput = document.getElementById("explore-q");
    var domainSel = document.getElementById("explore-domain");
    var tierSel = document.getElementById("explore-tier");
    var jurSel = document.getElementById("explore-jur");
    var kindSel = document.getElementById("explore-kind");
    var cadenceSel = document.getElementById("explore-cadence");
    var resetBtn = document.getElementById("explore-reset");
    var cards = Array.prototype.slice.call(grid.querySelectorAll(".dataset-card"));

    var params = new URLSearchParams(window.location.search);
    if (params.get("q") && qInput) qInput.value = params.get("q");
    if (params.get("domain") && domainSel) domainSel.value = params.get("domain");
    if (params.get("tier") && tierSel) tierSel.value = params.get("tier");
    if (params.get("jur") && jurSel) jurSel.value = params.get("jur");
    if (params.get("kind") && kindSel) kindSel.value = params.get("kind");
    if (params.get("cadence") && cadenceSel) cadenceSel.value = params.get("cadence");

    function update(syncUrl) {
      var rawQ = (qInput ? qInput.value : "").trim();
      var q = foldText(rawQ);
      var dom = domainSel ? domainSel.value : "";
      var tier = tierSel ? tierSel.value : "";
      var jur = jurSel ? jurSel.value : "";
      var kind = kindSel ? kindSel.value : "";
      var cad = cadenceSel ? cadenceSel.value : "";
      var shown = 0;
      for (var i = 0; i < cards.length; i += 1) {
        var card = cards[i];
        var match = true;
        if (dom && card.getAttribute("data-domain") !== dom) match = false;
        if (tier && card.getAttribute("data-tier") !== tier) match = false;
        if (jur && card.getAttribute("data-jur") !== jur) match = false;
        if (kind && card.getAttribute("data-kind") !== kind) match = false;
        if (cad && card.getAttribute("data-cadence") !== cad) match = false;
        if (q && foldText(card.textContent || "").indexOf(q) === -1) match = false;
        card.hidden = !match;
        if (match) shown += 1;
      }
      status.textContent = t(
        "Showing " + fmtNum(shown) + " of " + fmtNum(cards.length) + " datasets.",
        fmtNum(shown) + " sur " + fmtNum(cards.length) + " jeux de données affichés."
      );
      if (syncUrl) {
        updateQueryParams({ q: rawQ, domain: dom, tier: tier, jur: jur, kind: kind, cadence: cad }, false);
      }
    }

    var controls = [qInput, domainSel, tierSel, jurSel, kindSel, cadenceSel];
    for (var i = 0; i < controls.length; i += 1) {
      if (controls[i]) {
        controls[i].addEventListener("input", function () { update(true); });
        controls[i].addEventListener("change", function () { update(true); });
      }
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        if (qInput) qInput.value = "";
        if (domainSel) domainSel.value = "";
        if (tierSel) tierSel.value = "";
        if (jurSel) jurSel.value = "";
        if (kindSel) kindSel.value = "";
        if (cadenceSel) cadenceSel.value = "";
        update(true);
      });
    }
    form.addEventListener("submit", function (ev) { ev.preventDefault(); update(true); });
    langListeners.push(function () { update(false); });
    update(false);
  }

  function initTableFilters(formId, tableId, statusId, qId, tierId, thirdId, thirdAttr, resetId, nounEn, nounFr) {
    var form = document.getElementById(formId);
    var table = document.getElementById(tableId);
    var status = document.getElementById(statusId);
    if (!form || !table || !status) return;

    var qInput = document.getElementById(qId);
    var tierSel = document.getElementById(tierId);
    var thirdSel = document.getElementById(thirdId);
    var resetBtn = document.getElementById(resetId);
    var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));

    function update() {
      var q = foldText((qInput ? qInput.value : "").trim());
      var tier = tierSel ? tierSel.value : "";
      var third = thirdSel ? thirdSel.value : "";
      var shown = 0;
      for (var i = 0; i < rows.length; i += 1) {
        var row = rows[i];
        var match = true;
        if (tier && row.getAttribute("data-tier") !== tier) match = false;
        if (third && row.getAttribute(thirdAttr) !== third) match = false;
        if (q && foldText(row.textContent || "").indexOf(q) === -1) match = false;
        row.hidden = !match;
        if (match) shown += 1;
      }
      status.textContent = t(
        "Showing " + fmtNum(shown) + " of " + fmtNum(rows.length) + " " + nounEn + ".",
        fmtNum(shown) + " sur " + fmtNum(rows.length) + " " + nounFr + " affichés."
      );
    }

    var controls = [qInput, tierSel, thirdSel];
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
        if (thirdSel) thirdSel.value = "";
        update();
      });
    }
    form.addEventListener("submit", function (ev) { ev.preventDefault(); update(); });
    langListeners.push(update);
    update();
  }

  /* ---------- Global Instant Search (Home) ---------- */

  function initGlobalSearch() {
    var input = document.getElementById("home-q");
    var domainSel = document.getElementById("home-domain");
    var jurSel = document.getElementById("home-jur");
    var resultsBox = document.getElementById("global-search-results");
    if (!input || !resultsBox) return;

    var timer = null;
    var searchSeq = 0;

    var kindLabels = {
      dataset: ["Dataset", "Jeu"],
      mp: ["MP / Riding", "Député / Circ."],
      bill: ["Bill", "Projet de loi"],
      lmia_employer: ["LMIA Employer", "Employeur EIMT"],
      recipient: ["Recipient", "Bénéficiaire"],
      charity: ["Charity", "Organisme"]
    };

    function runSearch() {
      var rawQ = (input.value || "").trim();
      var q = foldText(rawQ);
      var domFilter = domainSel ? domainSel.value : "";
      var jurFilter = jurSel ? jurSel.value : "";

      if (q.length < 2) {
        searchSeq += 1;
        resultsBox.hidden = true;
        clearNode(resultsBox);
        return;
      }

      searchSeq += 1;
      var mySeq = searchSeq;

      fetchSearchIndex()
        .then(function (data) {
          if (mySeq !== searchSeq) return;
          if ((input.value || "").trim().length < 2) {
            resultsBox.hidden = true;
            clearNode(resultsBox);
            return;
          }
          if (!data || !Array.isArray(data.items)) return;

          var scored = [];
          for (var i = 0; i < data.items.length; i += 1) {
            var it = data.items[i];
            if (jurFilter && it.jur && it.jur !== jurFilter) continue;
            if (domFilter) {
              var itemDom = typeof it.domain === "string" ? it.domain : "";
              if (itemDom) {
                if (itemDom !== domFilter) continue;
              } else if (it.kind === "dataset") {
                var subLow = foldText(it.subtitle || "");
                if (subLow.indexOf(domFilter) !== 0) continue;
              } else {
                continue;
              }
            }
            var titleFold = foldText(it.title || "");
            var hay = titleFold + " " + foldText(it.subtitle || "") + " " + foldText(it.jur || "");
            var idx = hay.indexOf(q);
            if (idx === -1) continue;
            var score = titleFold === q ? 0 : (titleFold.indexOf(q) === 0 ? 1 : (titleFold.indexOf(q) !== -1 ? 2 : 3));
            scored.push({ item: it, score: score, order: i });
          }

          scored.sort(function (a, b) {
            if (a.score !== b.score) return a.score - b.score;
            return a.order - b.order;
          });

          // Per-kind diversity: take up to 3 per kind first, then fill to 12
          var matches = [];
          var kindCounts = {};
          var overflow = [];
          for (var s = 0; s < scored.length; s += 1) {
            var cand = scored[s].item;
            var k = cand.kind || "other";
            var cnt = kindCounts[k] || 0;
            if (cnt < 3 && matches.length < 12) {
              kindCounts[k] = cnt + 1;
              matches.push(cand);
            } else {
              overflow.push(cand);
            }
          }
          for (var ov = 0; ov < overflow.length && matches.length < 12; ov += 1) {
            matches.push(overflow[ov]);
          }

          clearNode(resultsBox);
          var header = document.createElement("p");
          header.className = "hint-line";
          var isFr = currentLang() === "fr";
          header.textContent = matches.length
            ? t(
                "Showing " + matches.length + " of " + fmtNum(scored.length) + " instant match(es) across " + fmtNum(data.count) + " indexed entities:",
                matches.length + " sur " + fmtNum(scored.length) + " résultat(s) instantané(s) parmi " + fmtNum(data.count) + " entrées indexées :"
              )
            : t(
                'No instant matches for "' + rawQ + '".',
                "Aucun résultat instantané pour « " + rawQ + " »."
              );
          resultsBox.appendChild(header);

          if (matches.length) {
            var list = document.createElement("ul");
            list.className = "global-search-list";
            for (var m = 0; m < matches.length; m += 1) {
              var item = matches[m];
              var li = document.createElement("li");
              var a = document.createElement("a");
              a.className = "global-search-item";
              a.href = safeInternalPath(item.href) || "/explore/";
              var badge = document.createElement("span");
              badge.className = "badge badge-tier";
              var pair = kindLabels[item.kind] || [item.kind || "Item", item.kind || "Élément"];
              badge.textContent = isFr ? pair[1] : pair[0];
              var textWrap = document.createElement("span");
              textWrap.className = "global-search-text";
              var strong = document.createElement("strong");
              strong.textContent = item.title || "";
              var sub = document.createElement("span");
              sub.className = "cell-sub";
              sub.textContent = item.subtitle || "";
              textWrap.appendChild(strong);
              textWrap.appendChild(sub);
              a.appendChild(badge);
              a.appendChild(textWrap);
              li.appendChild(a);
              list.appendChild(li);
            }
            resultsBox.appendChild(list);
          }
          resultsBox.hidden = false;
        })
        .catch(function () {
          if (mySeq !== searchSeq) return;
          clearNode(resultsBox);
          var errP = document.createElement("p");
          errP.className = "hint-line";
          errP.textContent = t(
            "Instant search index is temporarily unavailable. Press Explore to search datasets directly.",
            "L’index de recherche instantanée est temporairement indisponible. Cliquez sur Explorer pour rechercher directement."
          );
          resultsBox.appendChild(errP);
          resultsBox.hidden = false;
        });
    }

    function scheduleSearch() {
      if (timer) window.clearTimeout(timer);
      timer = window.setTimeout(runSearch, 150);
    }

    input.addEventListener("input", scheduleSearch);
    if (domainSel) domainSel.addEventListener("change", runSearch);
    if (jurSel) jurSel.addEventListener("change", runSearch);
    langListeners.push(runSearch);
  }

  /* ---------- Parliament Hub (/parliament/) ---------- */

  function hydrateParliament() {
    var tbody = document.getElementById("mp-tbody");
    if (!tbody) return;

    var qInput = document.getElementById("mp-q");
    var partySel = document.getElementById("mp-party");
    var provSel = document.getElementById("mp-prov");
    var sortSel = document.getElementById("mp-sort");
    var resetBtn = document.getElementById("mp-reset");
    var statusEl = document.getElementById("mp-status");
    var dossierPanel = document.getElementById("mp-dossier");
    var dossierClose = document.getElementById("mp-dossier-close");
    var dossierHeading = document.getElementById("mp-dossier-name");

    var params = new URLSearchParams(window.location.search);
    if (params.get("q") && qInput) qInput.value = params.get("q");
    var initParty = params.get("party") || "";
    var initProv = params.get("prov") || "";
    if (params.get("sort") && sortSel) sortSel.value = params.get("sort");
    var initMp = params.get("mp") || "";

    var parlData = null;
    var parlFailed = false;
    var allMembers = [];
    var partyAvg = {};
    var nationalMedian = 0;
    var activeMp = null;
    var lastMpTrigger = null;

    function openDossier(mp, opts) {
      var options = opts || {};
      if (!dossierPanel || !mp) return;
      activeMp = mp;
      var badges = document.getElementById("mp-dossier-badges");
      var nm = document.getElementById("mp-dossier-name");
      var sub = document.getElementById("mp-dossier-sub");
      var kpis = document.getElementById("mp-dossier-kpis");
      var note = document.getElementById("mp-dossier-note");

      if (badges) {
        clearNode(badges);
        var bp = document.createElement("span");
        bp.className = "badge badge-tier";
        bp.textContent = mp.party || t("Independent", "Indépendant");
        var bpr = document.createElement("span");
        bpr.className = "badge badge-jur";
        bpr.textContent = mp.province || "";
        badges.appendChild(bp);
        badges.appendChild(bpr);
        if (mp.period) {
          var bpe = document.createElement("span");
          bpe.className = "badge badge-live";
          bpe.textContent = mp.period;
          badges.appendChild(bpe);
        }
      }
      if (nm) nm.textContent = mp.name || t("MP", "Député(e)");
      if (sub) {
        sub.textContent = (mp.constituency || "") + " · " + t("Term start: ", "Début du mandat : ") + (mp.start_date || "—");
      }
      if (kpis) {
        clearNode(kpis);
        var cards = [
          [t("Salaries", "Salaires"), formatCad(mp.salaries_cad)],
          [t("Travel", "Déplacements"), formatCad(mp.travel_cad)],
          [t("Hospitality", "Accueil"), formatCad(mp.hospitality_cad)],
          [t("Contracts", "Contrats"), formatCad(mp.contracts_cad)],
          [t("Total Spend", "Dépense totale"), formatCad(mp.total_cad)]
        ];
        for (var i = 0; i < cards.length; i += 1) {
          var c = document.createElement("div");
          c.className = "kpi-card";
          var lbl = document.createElement("span");
          lbl.className = "kpi-label";
          lbl.textContent = cards[i][0];
          var val = document.createElement("span");
          val.className = "kpi-value kpi-value-sm";
          val.textContent = cards[i][1];
          c.appendChild(lbl);
          c.appendChild(val);
          kpis.appendChild(c);
        }
      }
      if (note) {
        var vsMed = mp.vs_national_median_pct;
        var caucus = partyAvg[mp.party];
        var parts = [];
        if (vsMed !== null && vsMed !== undefined) {
          parts.push((vsMed >= 0 ? "+" : "") + vsMed + "% " + t("vs. national median", "p/r à la médiane nationale") + " (" + formatCad(nationalMedian) + ")");
        }
        if (caucus) parts.push(t("Caucus average: ", "Moyenne du caucus : ") + formatCad(caucus));
        note.textContent = parts.join(" · ") || t("No quarterly expense row published for this seat yet.", "Aucune dépense trimestrielle publiée pour ce siège.");
      }

      dossierPanel.hidden = false;
      if (!options.fromPopstate) {
        var mpKey = mp.person_id || mp.name || "";
        if (mpKey) updateQueryParams({ mp: mpKey }, !options.initialLoad);
      }
      if (options.scroll !== false) {
        scrollToElement(dossierPanel, "nearest");
      }
      if (options.moveFocus && dossierHeading && typeof dossierHeading.focus === "function") {
        dossierHeading.focus({ preventScroll: true });
      }
    }

    function closeDossier(fromPopstate) {
      activeMp = null;
      if (dossierPanel) dossierPanel.hidden = true;
      if (!fromPopstate) updateQueryParams({ mp: "" }, true);
      if (lastMpTrigger && lastMpTrigger.isConnected && typeof lastMpTrigger.focus === "function") {
        lastMpTrigger.focus();
      } else if (qInput && qInput.isConnected && typeof qInput.focus === "function") {
        qInput.focus();
      }
      lastMpTrigger = null;
    }

    function renderPartySummary() {
      if (!parlData) return;
      var sum = parlData.summary || {};
      var setTxt = function (id, txt) { var el = document.getElementById(id); if (el) el.textContent = txt; };
      setTxt("parl-kpi-mps", sum.total_mps ? fmtNum(sum.total_mps) : "—");
      if (sum.total_quarterly_spend_cad) {
        var millions = fmtFixed(Number(sum.total_quarterly_spend_cad) / 1e6, 1);
        setTxt("parl-kpi-spend", currentLang() === "fr" ? millions + " M $" : "$" + millions + "M");
      } else {
        setTxt("parl-kpi-spend", "—");
      }
      setTxt(
        "parl-kpi-period",
        sum.expense_period ? sum.expense_period + " · " + t("CAD total", "Total $ CA") : t("CAD total", "Total $ CA")
      );
      setTxt("parl-kpi-median", sum.median_mp_spend_cad ? formatCad(sum.median_mp_spend_cad) : "—");
      setTxt("parl-kpi-bills", sum.active_bills_count ? fmtNum(sum.active_bills_count) : "—");
      setTxt("parl-kpi-votes", sum.recorded_votes_count ? fmtNum(sum.recorded_votes_count) : "—");

      var partySeats = parlData.party_seats || [];
      var partyPairs = [];
      for (var p = 0; p < partySeats.length; p += 1) {
        var seatCount = Number(partySeats[p].seats || 0);
        var seatWord = currentLang() === "fr" ? (seatCount === 1 ? "siège" : "sièges") : (seatCount === 1 ? "seat" : "seats");
        partyPairs.push({
          label: partySeats[p].party,
          value: seatCount,
          display: seatCount + " " + seatWord + " · " + t("avg ", "moy. ") + formatCad(partySeats[p].avg_spend_cad)
        });
      }
      renderSvgBarChart(
        document.getElementById("parl-party-chart"),
        partyPairs,
        28,
        t("House of Commons seats and average quarterly spend by party", "Sièges à la Chambre des communes et dépense moyenne par parti")
      );
    }

    function renderMembers(syncUrl) {
      if (parlFailed) {
        if (statusEl) {
          statusEl.textContent = t(
            "Parliament dossiers endpoint is temporarily unavailable.",
            "Le point d’accès des dossiers parlementaires est temporairement indisponible."
          );
        }
        return;
      }
      if (!parlData) return;

      var rawQ = (qInput ? qInput.value : "").trim();
      var q = foldText(rawQ);
      var party = partySel ? partySel.value : "";
      var prov = provSel ? provSel.value : "";
      var sortKey = sortSel ? sortSel.value : "total_desc";

      var filtered = allMembers.filter(function (m) {
        if (party && m.party !== party) return false;
        if (prov && m.province !== prov) return false;
        if (q) {
          var hay = foldText((m.name || "") + " " + (m.constituency || "") + " " + (m.province || "") + " " + (m.party || ""));
          if (hay.indexOf(q) === -1) return false;
        }
        return true;
      });
      filtered.sort(function (a, b) {
        if (sortKey === "name_asc") return String(a.name || "").localeCompare(String(b.name || ""));
        if (sortKey === "travel_desc") return (Number(b.travel_cad) || -1) - (Number(a.travel_cad) || -1);
        if (sortKey === "contracts_desc") return (Number(b.contracts_cad) || -1) - (Number(a.contracts_cad) || -1);
        return (Number(b.total_cad) || -1) - (Number(a.total_cad) || -1);
      });
      clearNode(tbody);
      for (var i = 0; i < filtered.length; i += 1) {
        (function (mp) {
          var tr = document.createElement("tr");
          tr.className = "clickable-row";

          var tdName = document.createElement("td");
          var nameBtn = document.createElement("button");
          nameBtn.type = "button";
          nameBtn.className = "table-action-btn";
          nameBtn.textContent = mp.name || "—";
          nameBtn.addEventListener("click", function (ev) {
            ev.stopPropagation();
            lastMpTrigger = nameBtn;
            openDossier(mp, { moveFocus: true });
          });
          tdName.appendChild(nameBtn);
          tr.appendChild(tdName);

          var vals = [
            mp.constituency || "—",
            mp.province || "—",
            mp.party || "—",
            formatCad(mp.salaries_cad),
            formatCad(mp.travel_cad),
            formatCad(mp.total_cad)
          ];
          for (var c = 0; c < vals.length; c += 1) {
            var td = document.createElement("td");
            td.textContent = vals[c];
            tr.appendChild(td);
          }
          tr.addEventListener("click", function () {
            lastMpTrigger = nameBtn;
            openDossier(mp, { moveFocus: true });
          });
          tbody.appendChild(tr);
        })(filtered[i]);
      }
      if (statusEl) {
        statusEl.textContent = t(
          "Showing " + fmtNum(filtered.length) + " of " + fmtNum(allMembers.length) + " sitting MPs. Select any MP to open the dossier.",
          fmtNum(filtered.length) + " sur " + fmtNum(allMembers.length) + " députés affichés. Sélectionnez un député pour ouvrir le dossier."
        );
      }
      if (syncUrl) {
        updateQueryParams({ q: rawQ, party: party, prov: prov, sort: sortKey === "total_desc" ? "" : sortKey }, false);
      }
    }

    function findMpByParam(mpParam) {
      if (!mpParam) return null;
      var target = foldText(mpParam);
      for (var i = 0; i < allMembers.length; i += 1) {
        if (String(allMembers[i].person_id || "") === mpParam) return allMembers[i];
        if (foldText(allMembers[i].name || "") === target) return allMembers[i];
      }
      return null;
    }

    if (dossierClose) {
      dossierClose.addEventListener("click", function () { closeDossier(false); });
    }
    var controls = [qInput, partySel, provSel, sortSel];
    for (var i = 0; i < controls.length; i += 1) {
      if (controls[i]) {
        controls[i].addEventListener("input", function () { renderMembers(true); });
        controls[i].addEventListener("change", function () { renderMembers(true); });
      }
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        if (qInput) qInput.value = "";
        if (partySel) partySel.value = "";
        if (provSel) provSel.value = "";
        if (sortSel) sortSel.value = "total_desc";
        renderMembers(true);
      });
    }
    var form = document.getElementById("mp-filter-form");
    if (form) form.addEventListener("submit", function (ev) { ev.preventDefault(); renderMembers(true); });

    window.addEventListener("popstate", function () {
      var mpParam = new URLSearchParams(window.location.search).get("mp");
      if (mpParam) {
        var found = findMpByParam(mpParam);
        if (found) openDossier(found, { fromPopstate: true });
      } else if (dossierPanel && !dossierPanel.hidden) {
        closeDossier(true);
      }
    });

    langListeners.push(function () {
      renderPartySummary();
      renderMembers(false);
      if (activeMp && dossierPanel && !dossierPanel.hidden) {
        openDossier(activeMp, { fromPopstate: true, scroll: false });
      }
    });

    fetchJsonStrict(API_ORIGIN + "/v1/catalog/parliament-dossiers.json")
      .then(function (data) {
        if (!data) throw new Error("Empty payload");
        parlData = data;
        var sum = data.summary || {};
        nationalMedian = Number(sum.median_mp_spend_cad || 0);

        var partySeats = data.party_seats || [];
        for (var p = 0; p < partySeats.length; p += 1) {
          partyAvg[partySeats[p].party] = partySeats[p].avg_spend_cad;
          if (partySel) {
            var opt = document.createElement("option");
            opt.value = partySeats[p].party;
            opt.textContent = partySeats[p].party + " (" + partySeats[p].seats + ")";
            partySel.appendChild(opt);
          }
        }
        if (initParty && partySel) partySel.value = initParty;

        var provSeats = data.province_seats || [];
        if (provSel) {
          var sortedProvs = provSeats.map(function (x) { return x.province; }).sort();
          for (var pr = 0; pr < sortedProvs.length; pr += 1) {
            var popt = document.createElement("option");
            popt.value = sortedProvs[pr];
            popt.textContent = sortedProvs[pr];
            provSel.appendChild(popt);
          }
          if (initProv) provSel.value = initProv;
        }

        allMembers = Array.isArray(data.members) ? data.members : [];
        renderPartySummary();
        renderMembers(false);

        if (initMp) {
          var found = findMpByParam(initMp);
          if (found) openDossier(found, { initialLoad: true, scroll: true });
        }

        var vbody = document.getElementById("votes-tbody");
        if (vbody && Array.isArray(data.recent_votes)) {
          clearNode(vbody);
          for (var v = 0; v < data.recent_votes.length; v += 1) {
            var vt = data.recent_votes[v];
            var vtr = document.createElement("tr");
            var vvals = [
              String(vt.vote_number || "—"),
              String(vt.date || "—"),
              String(vt.bill_number || "—"),
              String(vt.vote_result || "—"),
              String(vt.yeas !== null && vt.yeas !== undefined ? vt.yeas : "—") + " / " + String(vt.nays !== null && vt.nays !== undefined ? vt.nays : "—"),
              String(vt.subject || "—")
            ];
            for (var vc = 0; vc < vvals.length; vc += 1) {
              var vtd = document.createElement("td");
              vtd.textContent = vvals[vc];
              vtr.appendChild(vtd);
            }
            vbody.appendChild(vtr);
          }
        }
      })
      .catch(function () {
        parlFailed = true;
        renderMembers(false);
      });
  }

  /* ---------- Immigration Hub (/immigration/) ---------- */

  function hydrateImmigration() {
    var lmiaBody = document.getElementById("lmia-tbody");
    if (!lmiaBody) return;

    var qInput = document.getElementById("lmia-q");
    var provSel = document.getElementById("lmia-prov");
    var streamSel = document.getElementById("lmia-stream");
    var resetBtn = document.getElementById("lmia-reset");
    var statusEl = document.getElementById("lmia-status");

    var params = new URLSearchParams(window.location.search);
    if (params.get("q") && qInput) qInput.value = params.get("q");
    var initProv = params.get("prov") || "";
    var initStream = params.get("stream") || "";

    var immData = null;
    var immFailed = false;
    var lmiaRows = [];

    function renderImmigrationCharts() {
      if (!immData) return;
      var ly = immData.latest_year || {};
      var setTxt = function (id, txt) { var el = document.getElementById(id); if (el) el.textContent = txt; };
      var yrPrefix = t("Year ", "Année ");
      setTxt("imm-kpi-pr", ly.pr_total ? fmtNum(ly.pr_total) : "—");
      setTxt("imm-kpi-pr-yr", ly.pr_year ? yrPrefix + ly.pr_year + " (IRCC)" : "IRCC");
      setTxt("imm-kpi-study", ly.study_permits_total ? fmtNum(ly.study_permits_total) : "—");
      setTxt("imm-kpi-study-yr", ly.study_year ? yrPrefix + ly.study_year + " (IRCC)" : "IRCC");
      setTxt("imm-kpi-work", ly.work_permits_total ? fmtNum(ly.work_permits_total) : "—");
      setTxt("imm-kpi-work-yr", ly.work_year ? yrPrefix + ly.work_year + " (IRCC)" : "IRCC");
      setTxt("imm-kpi-asylum", ly.asylum_claims_total ? fmtNum(ly.asylum_claims_total) : "—");
      setTxt("imm-kpi-asylum-yr", ly.asylum_year ? yrPrefix + ly.asylum_year + " (IRCC)" : "IRCC");
      setTxt("imm-kpi-lmia", ly.lmia_approved_positions_sum ? fmtNum(ly.lmia_approved_positions_sum) : "—");
      setTxt(
        "imm-kpi-lmia-sub",
        ly.lmia_top_employers_count ? fmtNum(ly.lmia_top_employers_count) + t(" top rows", " principales lignes") : t("ESDC TFWP", "EDSC PTET")
      );

      var series = Array.isArray(immData.annual_series) ? immData.annual_series : [];
      var trendHost = document.getElementById("imm-trend-chart");
      var trendWrap = document.getElementById("imm-trend-wrap");
      if (trendHost && series.length >= 2) {
        var chartRows = series.map(function (s) {
          return {
            date: String(s.year),
            pr: s.pr_total,
            study: s.study_permits_total,
            work_imp: s.work_permits_total,
            asylum: s.asylum_claims_total
          };
        });
        var chartFields = [
          { name: "date", type: "string" },
          { name: "pr", type: "number" },
          { name: "study", type: "number" },
          { name: "work_imp", type: "number" },
          { name: "asylum", type: "number" }
        ];
        // Pass null for chartTitle so #imm-trend-h / #imm-trend-sub bilingual headings are never clobbered
        renderChart(trendWrap, trendHost, null, chartRows, chartFields, "");
      }

      renderSvgBarChart(
        document.getElementById("imm-countries-chart"),
        (immData.top_pr_countries || []).slice(0, 12).map(function (x) {
          return { label: x.label, value: x.total, display: fmtNum(x.total) };
        }),
        30,
        t("Top permanent resident countries of citizenship", "Principaux pays de citoyenneté des résidents permanents")
      );

      renderSvgBarChart(
        document.getElementById("imm-prov-chart"),
        (immData.pr_by_province || []).slice(0, 12).map(function (x) {
          return { label: x.label, value: x.total, display: fmtNum(x.total) };
        }),
        30,
        t("Permanent residents by province", "Résidents permanents par province")
      );

      var asylumGrid = document.getElementById("imm-asylum-chips");
      if (asylumGrid && Array.isArray(immData.asylum_by_office)) {
        clearNode(asylumGrid);
        for (var a = 0; a < immData.asylum_by_office.length; a += 1) {
          var item = immData.asylum_by_office[a];
          var chip = document.createElement("span");
          chip.className = "portal-chip";
          var b = document.createElement("span");
          b.className = "badge badge-jur";
          b.textContent = fmtNum(item.total || 0);
          var sp = document.createElement("span");
          sp.textContent = " " + item.label;
          chip.appendChild(b);
          chip.appendChild(sp);
          asylumGrid.appendChild(chip);
        }
      }
    }

    function renderLmia(syncUrl) {
      if (immFailed) {
        if (statusEl) {
          statusEl.textContent = t(
            "Immigration summary endpoint is temporarily unavailable.",
            "Le point d’accès du sommaire en immigration est temporairement indisponible."
          );
        }
        return;
      }
      if (!immData) return;

      var rawQ = (qInput ? qInput.value : "").trim();
      var q = foldText(rawQ);
      var prov = provSel ? provSel.value : "";
      var strm = streamSel ? streamSel.value : "";
      var filtered = lmiaRows.filter(function (r) {
        if (prov && r.province !== prov) return false;
        if (strm && r.program_stream !== strm) return false;
        if (q) {
          var hay = foldText((r.employer || "") + " " + (r.occupation || "") + " " + (r.province || "") + " " + (r.program_stream || ""));
          if (hay.indexOf(q) === -1) return false;
        }
        return true;
      });
      clearNode(lmiaBody);
      for (var i = 0; i < filtered.length; i += 1) {
        var r = filtered[i];
        var tr = document.createElement("tr");
        var vals = [
          r.province || "—",
          r.program_stream || "—",
          r.employer || "—",
          r.occupation || "—",
          r.approved_lmias !== null && r.approved_lmias !== undefined ? fmtNum(r.approved_lmias) : "—",
          r.approved_positions !== null && r.approved_positions !== undefined ? fmtNum(r.approved_positions) : "—"
        ];
        for (var c = 0; c < vals.length; c += 1) {
          var td = document.createElement("td");
          td.textContent = vals[c];
          tr.appendChild(td);
        }
        lmiaBody.appendChild(tr);
      }
      if (statusEl) {
        statusEl.textContent = t(
          "Showing " + fmtNum(filtered.length) + " of " + fmtNum(lmiaRows.length) + " top LMIA employer disclosures.",
          fmtNum(filtered.length) + " sur " + fmtNum(lmiaRows.length) + " employeurs EIMT affichés."
        );
      }
      if (syncUrl) {
        updateQueryParams({ q: rawQ, prov: prov, stream: strm }, false);
      }
    }

    var controls = [qInput, provSel, streamSel];
    for (var i = 0; i < controls.length; i += 1) {
      if (controls[i]) {
        controls[i].addEventListener("input", function () { renderLmia(true); });
        controls[i].addEventListener("change", function () { renderLmia(true); });
      }
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        if (qInput) qInput.value = "";
        if (provSel) provSel.value = "";
        if (streamSel) streamSel.value = "";
        renderLmia(true);
      });
    }
    var form = document.getElementById("lmia-filter-form");
    if (form) form.addEventListener("submit", function (ev) { ev.preventDefault(); renderLmia(true); });

    langListeners.push(function () {
      renderImmigrationCharts();
      renderLmia(false);
    });

    fetchJsonStrict(API_ORIGIN + "/v1/catalog/immigration-summary.json")
      .then(function (data) {
        if (!data) throw new Error("Empty payload");
        immData = data;
        lmiaRows = Array.isArray(data.top_lmia_employers) ? data.top_lmia_employers : [];
        var provs = {};
        var streams = {};
        for (var j = 0; j < lmiaRows.length; j += 1) {
          if (lmiaRows[j].province) provs[lmiaRows[j].province] = true;
          if (lmiaRows[j].program_stream) streams[lmiaRows[j].program_stream] = true;
        }
        if (provSel) {
          Object.keys(provs).sort().forEach(function (pk) {
            var o = document.createElement("option");
            o.value = pk;
            o.textContent = pk;
            provSel.appendChild(o);
          });
          if (initProv) provSel.value = initProv;
        }
        if (streamSel) {
          Object.keys(streams).sort().forEach(function (sk) {
            var o = document.createElement("option");
            o.value = sk;
            o.textContent = sk;
            streamSel.appendChild(o);
          });
          if (initStream) streamSel.value = initStream;
        }
        renderImmigrationCharts();
        renderLmia(false);
      })
      .catch(function () {
        immFailed = true;
        renderLmia(false);
      });
  }

  /* ---------- Compare Scorecard & Heat-Map (/compare/) ---------- */

  function hydrateCompareScorecard() {
    var grid = document.getElementById("heatmap-grid");
    var metricSel = document.getElementById("heatmap-metric");
    var tbody = document.getElementById("scorecard-tbody");
    var statusEl = document.getElementById("heatmap-status");
    if (!grid || !tbody) return;

    var params = new URLSearchParams(window.location.search);
    var initMetric = params.get("metric");
    if (initMetric && metricSel) {
      for (var mi = 0; mi < metricSel.options.length; mi += 1) {
        if (metricSel.options[mi].value === initMetric) {
          metricSel.value = initMetric;
          break;
        }
      }
    }

    var jurRows = [];
    var scorecardFailed = false;

    var fmtMetric = {
      population: function (v) { return v >= 1e6 ? fmtFixed(v / 1e6, 2) + "M" : fmtNum(Math.round(v / 1e3)) + "k"; },
      csi_overall: function (v) { return fmtFixed(v, 1); },
      pr_per_1k: function (v) { return fmtFixed(v, 1); },
      housing_starts: function (v) { return v >= 1e3 ? fmtFixed(v / 1e3, 1) + "k" : fmtNum(Math.round(v)); },
      avg_rent_2br_cad: function (v) { return formatCad(v); },
      mp_seats: function (v) { return fmtNum(Math.round(v)); },
      lmia_positions: function (v) { return fmtNum(v); }
    };

    function renderScorecardTable() {
      if (!jurRows.length) return;
      clearNode(tbody);
      var isFr = currentLang() === "fr";
      for (var i = 0; i < jurRows.length; i += 1) {
        var j = jurRows[i];
        var tr = document.createElement("tr");
        var tdJur = document.createElement("td");
        var codeLow = String(j.code || "").toLowerCase();
        var nameTxt = j.code + " — " + (isFr ? (j.name_fr || j.name_en) : j.name_en);
        if (isValidJurCode(codeLow)) {
          var a = document.createElement("a");
          a.href = "/jurisdictions/" + codeLow + "/";
          a.textContent = nameTxt;
          tdJur.appendChild(a);
        } else {
          tdJur.textContent = nameTxt;
        }
        tr.appendChild(tdJur);
        var popStr = j.population
          ? fmtNum(j.population) + (j.pop_yoy_pct !== null && j.pop_yoy_pct !== undefined ? " (" + (j.pop_yoy_pct >= 0 ? "+" : "") + fmtNum(j.pop_yoy_pct) + "%)" : "")
          : "—";
        var vals = [
          popStr,
          j.csi_overall !== null && j.csi_overall !== undefined ? fmtNum(j.csi_overall) : "—",
          j.housing_starts !== null && j.housing_starts !== undefined ? fmtNum(j.housing_starts) : "—",
          j.avg_rent_2br_cad !== null && j.avg_rent_2br_cad !== undefined ? formatCad(j.avg_rent_2br_cad) : "—",
          j.pr_per_1k !== null && j.pr_per_1k !== undefined ? fmtNum(j.pr_per_1k) : "—",
          fmtNum(j.lmia_positions || 0),
          fmtNum(j.mp_seats || 0)
        ];
        for (var c = 0; c < vals.length; c += 1) {
          var td = document.createElement("td");
          td.textContent = vals[c];
          tr.appendChild(td);
        }
        tbody.appendChild(tr);
      }
    }

    function paintHeatmap(syncUrl) {
      if (scorecardFailed) {
        if (statusEl) {
          statusEl.textContent = t(
            "Provincial scorecard endpoint is temporarily unavailable.",
            "Le point d’accès du tableau de bord provincial est temporairement indisponible."
          );
        }
        return;
      }
      if (!jurRows.length) return;
      var key = metricSel ? metricSel.value : "population";
      if (syncUrl) {
        updateQueryParams({ metric: key === "population" ? "" : key }, false);
      }
      var byCode = {};
      var vals = [];
      for (var i = 0; i < jurRows.length; i += 1) {
        var row = jurRows[i];
        byCode[row.code] = row;
        var v = row[key];
        if (row.code !== "CA" && v !== null && v !== undefined && isFinite(Number(v))) vals.push(Number(v));
      }
      vals.sort(function (a, b) { return a - b; });
      var minV = vals.length ? vals[0] : 0;
      var maxV = vals.length ? vals[vals.length - 1] : 1;
      var span = maxV - minV || 1;
      var tiles = grid.querySelectorAll("[data-heat-jur]");
      var lang = currentLang();
      for (var tIdx = 0; tIdx < tiles.length; tIdx += 1) {
        var tile = tiles[tIdx];
        var code = tile.getAttribute("data-heat-jur");
        var rec = byCode[code];
        for (var h = 1; h <= 5; h += 1) tile.classList.remove("heat-" + h);
        var valSpan = tile.querySelector(".heat-val");
        if (!rec || rec[key] === null || rec[key] === undefined || !isFinite(Number(rec[key]))) {
          if (valSpan) valSpan.textContent = "—";
          tile.setAttribute("data-heat-val", t("No data", "Aucune donnée"));
          updateTileAriaLabel(tile, lang);
          continue;
        }
        var num = Number(rec[key]);
        var formatted = fmtMetric[key] ? fmtMetric[key](num) : String(num);
        if (valSpan) valSpan.textContent = formatted;
        tile.setAttribute("data-heat-val", formatted);
        updateTileAriaLabel(tile, lang);
        if (code === "CA") {
          tile.classList.add("tile-tier-federal");
        } else {
          var norm = (num - minV) / span;
          var bucket = Math.min(5, Math.max(1, Math.floor(norm * 5) + 1));
          tile.classList.add("heat-" + bucket);
        }
      }
      if (statusEl) {
        var optLabel = metricSel && metricSel.options[metricSel.selectedIndex] ? metricSel.options[metricSel.selectedIndex].textContent : key;
        statusEl.textContent = t(
          "Showing " + optLabel + " across Canada + 13 provinces/territories.",
          "Affichage de « " + optLabel + " » pour le Canada et les 13 provinces et territoires."
        );
      }
    }

    if (metricSel) metricSel.addEventListener("change", function () { paintHeatmap(true); });
    langListeners.push(function () {
      renderScorecardTable();
      paintHeatmap(false);
    });

    fetchJsonStrict(API_ORIGIN + "/v1/catalog/provincial-scorecard.json")
      .then(function (data) {
        if (!data || !Array.isArray(data.jurisdictions)) throw new Error("Invalid payload");
        jurRows = data.jurisdictions;
        renderScorecardTable();
        paintHeatmap(false);
      })
      .catch(function () {
        scorecardFailed = true;
        paintHeatmap(false);
      });
  }

  /* ---------- Change Ledger & Deleted Records (/changes/) ---------- */

  function hydrateChanges() {
    var monBody = document.getElementById("mon-tbody");
    var delBody = document.getElementById("del-tbody");
    var runsBody = document.getElementById("runs-tbody");
    if (!monBody || !delBody) return;

    var qInput = document.getElementById("del-q");
    var dsSel = document.getElementById("del-ds");
    var resetBtn = document.getElementById("del-reset");
    var delStatus = document.getElementById("del-status");

    var allDeleted = [];
    var histData = null;
    var delFailed = false;
    var histFailed = false;
    var loaded = false;

    function renderDeleted() {
      if (!loaded) return;
      clearNode(delBody);
      if (delFailed) {
        var trErr = document.createElement("tr");
        var tdErr = document.createElement("td");
        tdErr.colSpan = 5;
        tdErr.className = "hint-line";
        tdErr.textContent = t(
          "Could not load the deleted-records archive from govdata-api.eyeeh.ca. Please reload to retry.",
          "Impossible de charger l’archive des suppressions depuis govdata-api.eyeeh.ca. Veuillez recharger pour réessayer."
        );
        trErr.appendChild(tdErr);
        delBody.appendChild(trErr);
        if (delStatus) {
          delStatus.textContent = t(
            "Deleted-records archive endpoint is temporarily unavailable.",
            "Le point d’accès de l’archive des suppressions est temporairement indisponible."
          );
        }
        return;
      }

      var q = foldText((qInput ? qInput.value : "").trim());
      var ds = dsSel ? dsSel.value : "";
      var filtered = allDeleted.filter(function (r) {
        if (ds && r.dataset_id !== ds) return false;
        if (q) {
          var hay = foldText((r.dataset_id || "") + " " + (r.label || "") + " " + (r.detail || ""));
          if (hay.indexOf(q) === -1) return false;
        }
        return true;
      });

      if (!filtered.length) {
        var trE = document.createElement("tr");
        var tdE = document.createElement("td");
        tdE.colSpan = 5;
        tdE.className = "hint-line";
        tdE.textContent = allDeleted.length
          ? t("No archived records match the current filter.", "Aucun enregistrement archivé ne correspond au filtre.")
          : t(
              "Baseline initialized — zero upstream records have been removed since tracking began. Any record removed from a monitored dataset in future sync runs will be preserved here automatically.",
              "Référence initialisée — aucun enregistrement officiel n’a été retiré depuis le début du suivi. Toute suppression future sera archivée ici automatiquement."
            );
        trE.appendChild(tdE);
        delBody.appendChild(trE);
      } else {
        for (var i = 0; i < filtered.length; i += 1) {
          var rec = filtered[i];
          var tr = document.createElement("tr");
          var vals = [
            rec.dataset_id || "—",
            rec.label || "—",
            rec.detail || "—",
            String(rec.last_seen_at || "—").slice(0, 10),
            String(rec.detected_at || "—").slice(0, 10)
          ];
          for (var c = 0; c < vals.length; c += 1) {
            var td = document.createElement("td");
            td.textContent = vals[c];
            tr.appendChild(td);
          }
          delBody.appendChild(tr);
        }
      }
      if (delStatus) {
        delStatus.textContent = t(
          "Showing " + fmtNum(filtered.length) + " of " + fmtNum(allDeleted.length) + " archived removed record(s).",
          fmtNum(filtered.length) + " sur " + fmtNum(allDeleted.length) + " enregistrement(s) retiré(s) archivé(s)."
        );
      }
    }

    function renderHistoryTables() {
      if (!loaded) return;
      var setTxt = function (id, txt) { var el = document.getElementById(id); if (el) el.textContent = txt; };
      if (histFailed || !histData) {
        clearNode(monBody);
        var trM = document.createElement("tr");
        var tdM = document.createElement("td");
        tdM.colSpan = 7;
        tdM.className = "hint-line";
        tdM.textContent = t(
          "Change-history endpoint is temporarily unavailable.",
          "Le point d’accès de l’historique des changements est temporairement indisponible."
        );
        trM.appendChild(tdM);
        monBody.appendChild(trM);
        return;
      }
      if (histData.summary) {
        setTxt("chg-kpi-datasets", fmtNum(histData.summary.monitored_datasets || 0));
        setTxt("chg-kpi-rows", fmtNum(histData.summary.fingerprinted_rows || 0));
        setTxt("chg-kpi-added", fmtNum(histData.summary.added_this_run || 0));
        setTxt("chg-kpi-modified", fmtNum(histData.summary.modified_this_run || 0));
        setTxt("chg-kpi-deleted", fmtNum(histData.summary.total_archived_deleted || 0));
      }
      if (Array.isArray(histData.monitored)) {
        clearNode(monBody);
        for (var i = 0; i < histData.monitored.length; i += 1) {
          var m = histData.monitored[i];
          var tr = document.createElement("tr");
          var vals = [
            m.dataset_id,
            Array.isArray(m.key_fields) ? m.key_fields.join(", ") : "—",
            fmtNum(m.rows || 0),
            fmtNum(m.added || 0),
            fmtNum(m.modified || 0),
            fmtNum(m.removed || 0),
            String(m.checked_at || "—").slice(0, 19).replace("T", " ")
          ];
          for (var c = 0; c < vals.length; c += 1) {
            var td = document.createElement("td");
            td.textContent = vals[c];
            tr.appendChild(td);
          }
          monBody.appendChild(tr);
        }
      }
      if (runsBody && Array.isArray(histData.runs)) {
        clearNode(runsBody);
        for (var ri = 0; ri < histData.runs.length; ri += 1) {
          var rn = histData.runs[ri];
          var rtr = document.createElement("tr");
          var rvals = [
            String(rn.run_at || "—").slice(0, 19).replace("T", " "),
            fmtNum(rn.monitored_datasets || 0),
            fmtNum(rn.fingerprinted_rows || 0),
            fmtNum(rn.added || 0),
            fmtNum(rn.modified || 0),
            fmtNum(rn.removed || 0)
          ];
          for (var rc = 0; rc < rvals.length; rc += 1) {
            var rtd = document.createElement("td");
            rtd.textContent = rvals[rc];
            rtr.appendChild(rtd);
          }
          runsBody.appendChild(rtr);
        }
      }
    }

    var ctrls = [qInput, dsSel];
    for (var k = 0; k < ctrls.length; k += 1) {
      if (ctrls[k]) {
        ctrls[k].addEventListener("input", renderDeleted);
        ctrls[k].addEventListener("change", renderDeleted);
      }
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        if (qInput) qInput.value = "";
        if (dsSel) dsSel.value = "";
        renderDeleted();
      });
    }
    var form = document.getElementById("del-filter-form");
    if (form) form.addEventListener("submit", function (ev) { ev.preventDefault(); renderDeleted(); });

    langListeners.push(function () {
      renderHistoryTables();
      renderDeleted();
    });

    var histP = fetchJsonStrict(API_ORIGIN + "/v1/catalog/change-history.json")
      .then(function (data) { return { ok: true, data: data }; })
      .catch(function () { return { ok: false, data: null }; });
    var delP = fetchJsonStrict(API_ORIGIN + "/v1/catalog/deleted-records.json")
      .then(function (data) { return { ok: true, data: data }; })
      .catch(function () { return { ok: false, data: null }; });

    Promise.all([histP, delP]).then(function (pair) {
      loaded = true;
      histFailed = !pair[0].ok || !pair[0].data;
      histData = pair[0].data;
      delFailed = !pair[1].ok || !pair[1].data || !Array.isArray(pair[1].data.records);
      allDeleted = delFailed ? [] : pair[1].data.records;

      if (dsSel && histData && Array.isArray(histData.monitored)) {
        for (var i = 0; i < histData.monitored.length; i += 1) {
          var o = document.createElement("option");
          o.value = histData.monitored[i].dataset_id;
          o.textContent = histData.monitored[i].dataset_id;
          dsSel.appendChild(o);
        }
      }
      renderHistoryTables();
      renderDeleted();
    });
  }

  /* ---------- Live Civic & Economic Briefings (/insights/) ---------- */

  function hydrateInsights() {
    if (!document.getElementById("insight-macro")) return;

    var insState = {
      rateVal: null,
      rateDate: "",
      cpiVal: null,
      cpiTrimVal: null,
      cpiDate: "",
      usdVal: null,
      eurVal: null,
      fxDate: "",
      spreadBps: null,
      yields: null,
      bills: null,
      billsFailed: false,
      recalls: null,
      aqhi: null,
      audit: null,
      auditFailed: false,
      scorecard: null
    };

    function renderInsightsUi() {
      var isFr = currentLang() === "fr";
      var asOf = t("As of ", "Au ");
      var setTxt = function (id, txt) { var el = document.getElementById(id); if (el) el.textContent = txt; };

      if (insState.rateVal !== null) setTxt("ins-rate", fmtFixed(insState.rateVal, 2) + "%");
      if (insState.rateDate) setTxt("ins-rate-d", asOf + insState.rateDate);
      if (insState.cpiVal !== null) setTxt("ins-cpi", fmtFixed(insState.cpiVal, 1) + "%");
      if (insState.cpiTrimVal !== null) setTxt("ins-cpi-trim", fmtFixed(insState.cpiTrimVal, 1) + "%");
      if (insState.cpiDate) setTxt("ins-cpi-d", asOf + insState.cpiDate);
      if (insState.usdVal !== null) setTxt("ins-usd", fmtFixed(insState.usdVal, 4));
      if (insState.eurVal !== null) setTxt("ins-eur", fmtFixed(insState.eurVal, 4));
      if (insState.fxDate) setTxt("ins-fx-d", asOf + insState.fxDate);
      if (insState.spreadBps !== null) {
        setTxt("ins-spread", (insState.spreadBps >= 0 ? "+" : "") + fmtNum(insState.spreadBps) + t(" bps", " pb"));
      }

      if (insState.yields) {
        var yHost = document.getElementById("ins-yield-chart");
        var yWrap = yHost ? yHost.parentElement : null;
        if (yHost && yWrap) {
          // Pass null for chartTitle so bilingual #ins-yield-title is preserved
          renderChart(yWrap, yHost, null, insState.yields.records, insState.yields.fields || [], "");
        }
      }

      var parlSum = document.getElementById("ins-parl-summary");
      if (insState.billsFailed) {
        if (parlSum) parlSum.textContent = t("LEGISinfo bills feed is temporarily unavailable.", "Le flux LEGISinfo des projets de loi est temporairement indisponible.");
      } else if (insState.bills) {
        if (parlSum) {
          parlSum.textContent = t(
            fmtNum(insState.bills.length) + " federal bills tracked from Parliament of Canada LEGISinfo.",
            fmtNum(insState.bills.length) + " projets de loi fédéraux suivis via LEGISinfo du Parlement du Canada."
          );
        }
        var pHost = document.getElementById("ins-parl-chart");
        var pWrap = pHost ? pHost.parentElement : null;
        if (pHost && pWrap) {
          renderChart(pWrap, pHost, null, insState.bills, [{ name: "status", type: "string" }], "status");
        }
      }

      if (insState.aqhi) {
        var grid = document.getElementById("ins-aqhi-grid");
        if (grid) {
          clearNode(grid);
          var seen = {};
          var shown = 0;
          for (var i = 0; i < insState.aqhi.length && shown < 18; i += 1) {
            var r = insState.aqhi[i];
            var name = isFr ? (r.location_name_fr || r.location_name_en) : (r.location_name_en || r.location_name_fr);
            var val = Number(r.aqhi);
            if (!name || seen[name] || !isFinite(val)) continue;
            seen[name] = true;
            shown += 1;
            var chip = document.createElement("span");
            chip.className = "portal-chip";
            var badge = document.createElement("span");
            badge.className = val >= 7 ? "badge badge-aqhi-high" : (val >= 4 ? "badge badge-aqhi-mod" : "badge badge-live");
            badge.textContent = fmtFixed(val, 1);
            chip.appendChild(badge);
            var nm = document.createElement("span");
            nm.textContent = " " + name;
            chip.appendChild(nm);
            grid.appendChild(chip);
          }
        }
      }

      var sumEl = document.getElementById("ins-audit-summary");
      if (insState.auditFailed) {
        if (sumEl) sumEl.textContent = t("Automated audit flags endpoint is temporarily unavailable.", "Le point d’accès des alertes d’audit est temporairement indisponible.");
      } else if (insState.audit) {
        var d = insState.audit;
        var s = d.summary || {};
        if (sumEl) {
          sumEl.textContent = t(
            "Detected " + fmtNum(s.changes_detected || 0) + " dataset changes, " + fmtNum(s.mp_spending_outliers || 0) + " MP spending outliers (>2x median), " + fmtNum(s.high_gov_charities || 0) + " top government-funded charities, and " + fmtNum(s.freshness_flags || 0) + " freshness checks.",
            fmtNum(s.changes_detected || 0) + " changements de jeux détectés, " + fmtNum(s.mp_spending_outliers || 0) + " écarts de dépenses de députés (>2x médiane), " + fmtNum(s.high_gov_charities || 0) + " organismes financés et " + fmtNum(s.freshness_flags || 0) + " vérifications de fraîcheur."
          );
        }
        var outList = document.getElementById("ins-audit-outliers");
        if (outList) {
          clearNode(outList);
          var outs = Array.isArray(d.mp_outliers) ? d.mp_outliers.slice(0, 8) : [];
          if (!outs.length) {
            var emptyO = document.createElement("li");
            emptyO.textContent = t(
              "No sitting MPs exceeded 2x the national median in the latest quarter.",
              "Aucun député en exercice n’a dépassé 2 fois la médiane nationale au dernier trimestre."
            );
            outList.appendChild(emptyO);
          } else {
            for (var oi = 0; oi < outs.length; oi += 1) {
              var o = outs[oi];
              var li = document.createElement("li");
              var a = document.createElement("a");
              a.href = "/parliament/?mp=" + encodeURIComponent(o.name || "") + "&q=" + encodeURIComponent(o.constituency || o.name || "");
              a.textContent = o.name + " (" + o.constituency + ")";
              li.appendChild(a);
              li.appendChild(document.createTextNode(" — " + formatCad(o.total_cad) + " (+" + fmtNum(o.vs_median_pct) + "% " + t("vs. median", "p/r médiane") + ")"));
              outList.appendChild(li);
            }
          }
        }
        var chList = document.getElementById("ins-audit-charities");
        if (chList) {
          clearNode(chList);
          var chs = Array.isArray(d.high_gov_charities) ? d.high_gov_charities.slice(0, 8) : [];
          for (var j = 0; j < chs.length; j += 1) {
            var ch = chs[j];
            var cli = document.createElement("li");
            var labelPrefix = ch.legal_name ? ch.legal_name + " (" + ch.bn + ")" : t("BN ", "NE ") + ch.bn;
            cli.textContent =
              labelPrefix +
              " — " +
              formatCad(ch.total_gov_cad) +
              " " +
              t("gov", "gouv.") +
              " (" +
              fmtNum(ch.gov_share_pct) +
              "% " +
              t("of ", "sur ") +
              formatCad(ch.total_rev_cad) +
              " " +
              t("rev", "rev.") +
              ")";
            chList.appendChild(cli);
          }
        }
        var frList = document.getElementById("ins-audit-freshness");
        if (frList) {
          clearNode(frList);
          var frs = Array.isArray(d.freshness_flags) ? d.freshness_flags.slice(0, 10) : [];
          for (var k = 0; k < frs.length; k += 1) {
            var fl = frs[k];
            var fli = document.createElement("li");
            var fb = document.createElement("span");
            fb.className = fl.status === "ok" ? "badge badge-live" : "badge badge-aqhi-mod";
            fb.textContent = fl.status;
            fli.appendChild(fb);
            fli.appendChild(document.createTextNode(" " + fl.dataset_id + " — " + fl.detail));
            frList.appendChild(fli);
          }
        }
      }

      if (insState.scorecard) {
        var sc = insState.scorecard;
        var ca = null;
        for (var ci = 0; ci < sc.jurisdictions.length; ci += 1) {
          if (sc.jurisdictions[ci].code === "CA") {
            ca = sc.jurisdictions[ci];
            break;
          }
        }
        if (ca) {
          var hasPopYoy = ca.pop_yoy_pct !== null && ca.pop_yoy_pct !== undefined && isFinite(Number(ca.pop_yoy_pct));
          if (ca.population) setTxt("ins-pop", fmtNum(ca.population));
          if (ca.pop_date) {
            setTxt(
              "ins-pop-d",
              asOf +
                ca.pop_date +
                (hasPopYoy
                  ? " (" + (Number(ca.pop_yoy_pct) >= 0 ? "+" : "") + fmtNum(ca.pop_yoy_pct) + "% " + t("YoY", "sur 1 an") + ")"
                  : "")
            );
          }
          if (ca.csi_overall !== null && ca.csi_overall !== undefined) setTxt("ins-csi", fmtNum(ca.csi_overall));
          if (ca.csi_year) setTxt("ins-csi-d", t("Year ", "Année ") + ca.csi_year + " (StatCan)");
          if (ca.housing_starts !== null && ca.housing_starts !== undefined) setTxt("ins-hs", fmtNum(ca.housing_starts));
          if (ca.housing_starts_date) setTxt("ins-hs-d", asOf + ca.housing_starts_date + " SAAR");
          if (ca.nhpi_index !== null && ca.nhpi_index !== undefined) setTxt("ins-nhpi", fmtNum(ca.nhpi_index));
          if (ca.nhpi_date) setTxt("ins-nhpi-d", asOf + ca.nhpi_date + " (2016-12=100)");
        }
        var rentCities = Array.isArray(sc.top_rent_cities) ? sc.top_rent_cities.slice(0, 12) : [];
        var perMo = t("/mo", "/mois");
        renderSvgBarChart(
          document.getElementById("ins-rent-chart"),
          rentCities.map(function (c) {
            return { label: shortenCityLabel(c.city), value: Number(c.rent_cad || 0), display: formatCad(c.rent_cad || 0) + perMo };
          }),
          30,
          t("Top 12 highest average 2-bedroom rents by Canadian city", "12 villes canadiennes aux loyers 2 chambres les plus élevés")
        );
      }
    }

    langListeners.push(renderInsightsUi);

    function fetchDataset(id) {
      return fetchJsonStrict(API_ORIGIN + "/v1/datasets/" + id + "/latest.json");
    }

    fetchDataset("ca-boc-valet-rates")
      .then(function (d) {
        if (!d || !Array.isArray(d.records)) return;
        var ordered = sortRecordsByDate(d.records, "date");
        for (var i = ordered.length - 1; i >= 0; i -= 1) {
          var r = ordered[i];
          if (insState.rateVal === null && r.policy_rate_pct !== null && r.policy_rate_pct !== undefined) {
            insState.rateVal = Number(r.policy_rate_pct);
            if (r.date) insState.rateDate = String(r.date);
            break;
          }
        }
        renderInsightsUi();
      })
      .catch(function () { /* keep static fallback */ });

    fetchDataset("ca-boc-cpi-inflation")
      .then(function (d) {
        if (!d || !Array.isArray(d.records)) return;
        var ordered = sortRecordsByDate(d.records, "date");
        for (var i = ordered.length - 1; i >= 0; i -= 1) {
          var r = ordered[i];
          if (r.cpi_total_pct !== null && r.cpi_total_pct !== undefined) {
            insState.cpiVal = Number(r.cpi_total_pct);
            if (r.cpi_trim_pct !== null && r.cpi_trim_pct !== undefined) insState.cpiTrimVal = Number(r.cpi_trim_pct);
            if (r.date) insState.cpiDate = String(r.date);
            break;
          }
        }
        renderInsightsUi();
      })
      .catch(function () { /* keep static fallback */ });

    fetchDataset("ca-boc-fx-basket")
      .then(function (d) {
        if (!d || !Array.isArray(d.records)) return;
        var ordered = sortRecordsByDate(d.records, "date");
        for (var i = ordered.length - 1; i >= 0; i -= 1) {
          var r = ordered[i];
          if (r.usd_cad_fx !== null && r.usd_cad_fx !== undefined) {
            insState.usdVal = Number(r.usd_cad_fx);
            if (r.eur_cad_fx !== null && r.eur_cad_fx !== undefined) insState.eurVal = Number(r.eur_cad_fx);
            if (r.date) insState.fxDate = String(r.date);
            break;
          }
        }
        renderInsightsUi();
      })
      .catch(function () { /* keep static fallback */ });

    fetchDataset("ca-boc-bond-yields")
      .then(function (d) {
        if (!d || !Array.isArray(d.records)) return;
        insState.yields = d;
        var ordered = sortRecordsByDate(d.records, "date");
        for (var i = ordered.length - 1; i >= 0; i -= 1) {
          var r = ordered[i];
          if (r.yield_10y_pct !== null && r.yield_2y_pct !== null && r.yield_10y_pct !== undefined && r.yield_2y_pct !== undefined) {
            insState.spreadBps = Math.round((Number(r.yield_10y_pct) - Number(r.yield_2y_pct)) * 100);
            break;
          }
        }
        renderInsightsUi();
      })
      .catch(function () { /* keep static fallback */ });

    fetchDataset("ca-parl-bills")
      .then(function (d) {
        if (!d || !Array.isArray(d.records)) throw new Error("Empty bills");
        insState.bills = d.records;
        var tbody = document.getElementById("ins-parl-tbody");
        if (tbody) {
          clearNode(tbody);
          var sorted = d.records
            .slice()
            .sort(function (a, b) { return String(b.latest_activity || "").localeCompare(String(a.latest_activity || "")); })
            .slice(0, 8);
          for (var i = 0; i < sorted.length; i += 1) {
            var b = sorted[i];
            var tr = document.createElement("tr");
            var vals = [b.bill_number || "—", b.title || "—", b.status || "—", b.latest_activity || "—"];
            for (var c = 0; c < vals.length; c += 1) {
              var td = document.createElement("td");
              td.textContent = String(vals[c]);
              tr.appendChild(td);
            }
            tbody.appendChild(tr);
          }
        }
        renderInsightsUi();
      })
      .catch(function () {
        insState.billsFailed = true;
        renderInsightsUi();
      });

    fetchDataset("ca-recalls-safety")
      .then(function (d) {
        var list = document.getElementById("ins-recalls-list");
        if (!list || !d || !Array.isArray(d.records)) return;
        clearNode(list);
        var slice = d.records
          .slice()
          .sort(function (a, b) { return String(b.published || "").localeCompare(String(a.published || "")); })
          .slice(0, 8);
        for (var i = 0; i < slice.length; i += 1) {
          var r = slice[i];
          var li = document.createElement("li");
          var safeRecUrl = safeHttpsUrl(r.url);
          if (safeRecUrl) {
            var a = document.createElement("a");
            a.href = safeRecUrl;
            a.rel = "noopener noreferrer";
            a.textContent = r.title || t("Recall", "Rappel");
            li.appendChild(a);
          } else {
            li.textContent = r.title || t("Recall", "Rappel");
          }
          if (r.published) {
            var sp = document.createElement("span");
            sp.className = "hint-line";
            sp.textContent = " (" + r.published + ")";
            li.appendChild(sp);
          }
          list.appendChild(li);
        }
      })
      .catch(function () { /* keep static fallback */ });

    fetchDataset("ca-eccc-aqhi-realtime")
      .then(function (d) {
        if (!d || !Array.isArray(d.records)) return;
        insState.aqhi = d.records;
        renderInsightsUi();
      })
      .catch(function () { /* keep static fallback */ });

    fetchJsonStrict(API_ORIGIN + "/v1/catalog/audit-flags.json")
      .then(function (d) {
        if (!d) throw new Error("Empty audit");
        insState.audit = d;
        renderInsightsUi();
      })
      .catch(function () {
        insState.auditFailed = true;
        renderInsightsUi();
      });

    fetchJsonStrict(API_ORIGIN + "/v1/catalog/provincial-scorecard.json")
      .then(function (d) {
        if (!d || !Array.isArray(d.jurisdictions)) return;
        insState.scorecard = d;
        renderInsightsUi();
      })
      .catch(function () { /* keep static fallback */ });
  }

  /* ---------- Historical Shards Directory (/api/) ---------- */

  function hydrateShardsDirectory() {
    var tbody = document.getElementById("shards-tbody");
    var sumEl = document.getElementById("shards-summary");
    if (!tbody) return;

    var shardsData = null;
    var shardsFailed = false;

    function renderShardsDir() {
      if (shardsFailed) {
        if (sumEl) {
          sumEl.textContent = t(
            "Historical shards index is temporarily unavailable.",
            "L’index des partitions historiques est temporairement indisponible."
          );
        }
        return;
      }
      if (!shardsData || !Array.isArray(shardsData.datasets)) return;
      var s = shardsData.summary || {};
      if (sumEl) {
        sumEl.textContent = t(
          fmtNum(s.sharded_datasets || 0) + " sharded datasets · " + fmtNum(s.total_shards || 0) + " total partitions (" + fmtNum(s.immutable_shards || 0) + " immutable closed years).",
          fmtNum(s.sharded_datasets || 0) + " jeux partitionnés · " + fmtNum(s.total_shards || 0) + " partitions (" + fmtNum(s.immutable_shards || 0) + " années closes immuables)."
        );
      }
      clearNode(tbody);
      for (var i = 0; i < shardsData.datasets.length; i += 1) {
        var ds = shardsData.datasets[i];
        if (!ds || !isValidDatasetId(ds.dataset_id)) continue;
        var list = Array.isArray(ds.shards) ? ds.shards : [];
        for (var j = 0; j < list.length; j += 1) {
          var sh = list[j];
          var safeJson = safeHttpsUrl(sh.json_url, API_ORIGIN);
          var safeCsv = safeHttpsUrl(sh.csv_url, API_ORIGIN);
          var tr = document.createElement("tr");
          var tdDs = document.createElement("td");
          var aDs = document.createElement("a");
          aDs.href = "/explore/?dataset=" + encodeURIComponent(ds.dataset_id);
          aDs.textContent = ds.dataset_id;
          tdDs.appendChild(aDs);
          var tdP = document.createElement("td");
          tdP.textContent = String(sh.partition || "—");
          var tdR = document.createElement("td");
          tdR.textContent = fmtNum(sh.record_count || 0);
          var tdC = document.createElement("td");
          var badge = document.createElement("span");
          badge.className = sh.immutable ? "badge badge-live" : "badge badge-tier";
          badge.textContent = sh.immutable ? t("immutable (1y)", "immuable (1 an)") : t("mutable (5m)", "mutable (5 min)");
          tdC.appendChild(badge);
          var tdDl = document.createElement("td");
          if (safeJson) {
            var aj = document.createElement("a");
            aj.href = safeJson;
            aj.rel = "noopener noreferrer";
            aj.textContent = "JSON";
            tdDl.appendChild(aj);
          }
          if (safeJson && safeCsv) {
            tdDl.appendChild(document.createTextNode(" · "));
          }
          if (safeCsv) {
            var ac = document.createElement("a");
            ac.href = safeCsv;
            ac.rel = "noopener noreferrer";
            ac.textContent = "CSV";
            tdDl.appendChild(ac);
          }
          if (!safeJson && !safeCsv) {
            tdDl.textContent = "—";
          }
          tr.appendChild(tdDs);
          tr.appendChild(tdP);
          tr.appendChild(tdR);
          tr.appendChild(tdC);
          tr.appendChild(tdDl);
          tbody.appendChild(tr);
        }
      }
    }

    langListeners.push(renderShardsDir);
    fetchShardsIndex()
      .then(function (data) {
        if (!data || !Array.isArray(data.datasets)) throw new Error("Invalid shards index");
        shardsData = data;
        renderShardsDir();
      })
      .catch(function () {
        shardsFailed = true;
        renderShardsDir();
      });
  }

  /* ---------- Bootstrap ---------- */

  applyTheme(readPref(THEME_KEY, "system"));
  applyLang(readPref(LANG_KEY, "en"));
  bindSwitches();
  bindCopyButtons();
  initGlobalSearch();
  initExploreFilters();
  initTableFilters("portal-filter-form", "portals-table", "portal-status", "portal-q", "portal-tier", "portal-jur", "data-jur", "portal-reset", "portals", "portails");
  initTableFilters("compare-filter-form", "compare-table", "compare-status", "compare-q", "compare-tier", "compare-protocol", "data-protocol", "compare-reset", "jurisdictions", "juridictions");
  initDatasetViewer();
  hydrateLiveCatalog();
  hydratePulse();
  hydrateFederatedPortals();
  hydrateParliament();
  hydrateImmigration();
  hydrateCompareScorecard();
  hydrateChanges();
  hydrateShardsDirectory();
  hydrateInsights();
})();
