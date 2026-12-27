/* EyeEh GovData — Pure Vanilla JS (Zero-XSS: textContent/createElement/createElementNS only) */
(function () {
  "use strict";

  var API_ORIGIN = "https://govdata-api.eyeeh.ca";
  var LANG_KEY = "eyeeh_govdata_lang";
  var THEME_KEY = "eyeeh_govdata_theme";
  var SVG_NS = "http://www.w3.org/2000/svg";

  var liveCatalogById = {};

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

  function currentLang() {
    return document.documentElement.lang === "fr" ? "fr" : "en";
  }

  function clearNode(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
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

  function hydrateLiveCatalog() {
    if (typeof window.fetch !== "function") {
      return;
    }
    var probeStatus = document.getElementById("api-probe-status");
    window
      .fetch(API_ORIGIN + "/v1/catalog/index.json", { method: "GET" })
      .then(function (res) {
        return res.ok ? res.json() : null;
      })
      .then(function (data) {
        if (!data || !Array.isArray(data.datasets)) {
          return;
        }
        var liveCount = 0;
        var totalRecords = 0;
        for (var i = 0; i < data.datasets.length; i += 1) {
          var item = data.datasets[i];
          if (!item || !item.dataset_id) continue;
          liveCatalogById[item.dataset_id] = item;
          if (item.status === "mirrored_live") {
            liveCount += 1;
            totalRecords += Number(item.record_count || 0);
          }
          var cards = document.querySelectorAll('.dataset-card[data-dataset-id="' + item.dataset_id + '"]');
          for (var c = 0; c < cards.length; c += 1) {
            var badge = cards[c].querySelector('[data-status-badge="true"]');
            if (badge && item.status === "mirrored_live") {
              badge.classList.add("badge-live");
              badge.textContent = "Live · " + item.record_count + " rows";
              badge.setAttribute("data-en", "Live · " + item.record_count + " rows");
              badge.setAttribute("data-fr", "En direct · " + item.record_count + " lignes");
            }
          }
        }
        if (probeStatus) {
          probeStatus.textContent =
            "Live API connected: " +
            liveCount +
            " of " +
            data.datasets.length +
            " datasets mirrored (" +
            totalRecords +
            " normalized records) · Generated " +
            (data.generated_at || "recently") +
            ".";
        }
        var homeCount = document.getElementById("home-live-count");
        if (homeCount) {
          homeCount.textContent =
            liveCount +
            " datasets mirrored live (" +
            totalRecords +
            " normalized rows) via govdata-api.eyeeh.ca.";
        }
      })
      .catch(function () {
        if (probeStatus) {
          probeStatus.textContent =
            "Using local catalog seed (/assets/data/catalog-seed.json). Live API endpoint: " +
            API_ORIGIN +
            "/v1/catalog/index.json";
        }
      });
  }

  function csvCell(val) {
    var s = val === null || val === undefined ? "" : String(val);
    if (s.indexOf('"') !== -1 || s.indexOf(",") !== -1 || s.indexOf("\n") !== -1) {
      return '"' + s.replace(/"/g, '""') + '"';
    }
    return s;
  }

  function renderChart(chartWrap, chartHost, chartTitle, records, fields) {
    clearNode(chartHost);
    chartWrap.hidden = true;
    if (!records || !records.length || !fields || !fields.length) {
      return;
    }

    var dateField = null;
    var numField = null;
    var catField = null;
    for (var i = 0; i < fields.length; i += 1) {
      var f = fields[i];
      if (!dateField && (f.name === "date" || f.name.indexOf("date") !== -1)) dateField = f.name;
      if (!numField && f.type === "number") numField = f.name;
      if (!catField && f.type === "string" && f.name !== "url" && f.name !== "notes") catField = f.name;
    }

    if (dateField && numField && records.length >= 2) {
      var pts = [];
      for (var p = 0; p < records.length; p += 1) {
        var yVal = Number(records[p][numField]);
        if (!isNaN(yVal)) {
          pts.push({ x: String(records[p][dateField] || ""), y: yVal });
        }
      }
      if (pts.length >= 2) {
        var minY = pts[0].y;
        var maxY = pts[0].y;
        for (var m = 1; m < pts.length; m += 1) {
          if (pts[m].y < minY) minY = pts[m].y;
          if (pts[m].y > maxY) maxY = pts[m].y;
        }
        var span = maxY - minY || 1;
        var w = 680;
        var h = 150;
        var pad = 22;
        var dParts = [];
        for (var k = 0; k < pts.length; k += 1) {
          var px = pad + (k / (pts.length - 1)) * (w - pad * 2);
          var py = h - pad - ((pts[k].y - minY) / span) * (h - pad * 2);
          dParts.push((k === 0 ? "M" : "L") + px.toFixed(1) + "," + py.toFixed(1));
        }
        var svg = document.createElementNS(SVG_NS, "svg");
        svg.setAttribute("viewBox", "0 0 " + w + " " + h);
        svg.setAttribute("class", "chart-svg");
        svg.setAttribute("role", "img");
        svg.setAttribute("aria-label", numField + " time series");
        var path = document.createElementNS(SVG_NS, "path");
        path.setAttribute("d", dParts.join(" "));
        path.setAttribute("class", "chart-line");
        svg.appendChild(path);

        var tMin = document.createElementNS(SVG_NS, "text");
        tMin.setAttribute("x", String(pad));
        tMin.setAttribute("y", String(h - 4));
        tMin.setAttribute("class", "chart-label");
        tMin.textContent = pts[0].x + " · min " + minY.toFixed(4);
        svg.appendChild(tMin);

        var tMax = document.createElementNS(SVG_NS, "text");
        tMax.setAttribute("x", String(w - pad));
        tMax.setAttribute("y", "14");
        tMax.setAttribute("text-anchor", "end");
        tMax.setAttribute("class", "chart-label");
        tMax.textContent = pts[pts.length - 1].x + " · max " + maxY.toFixed(4);
        svg.appendChild(tMax);

        chartTitle.textContent = numField + " (" + pts.length + " observations)";
        chartHost.appendChild(svg);
        chartWrap.hidden = false;
        return;
      }
    }

    if (!catField) return;
    var counts = {};
    for (var r = 0; r < records.length; r += 1) {
      var rawCat = records[r][catField];
      var key = rawCat ? String(rawCat).slice(0, 36) : "(empty)";
      counts[key] = (counts[key] || 0) + 1;
    }
    var pairs = [];
    for (var ck in counts) {
      if (Object.prototype.hasOwnProperty.call(counts, ck)) {
        pairs.push({ label: ck, count: counts[ck] });
      }
    }
    pairs.sort(function (a, b) {
      return b.count - a.count;
    });
    pairs = pairs.slice(0, 8);
    if (pairs.length < 2) return;

    var maxCount = pairs[0].count || 1;
    var bw = 680;
    var rowH = 24;
    var bh = pairs.length * rowH + 10;
    var bSvg = document.createElementNS(SVG_NS, "svg");
    bSvg.setAttribute("viewBox", "0 0 " + bw + " " + bh);
    bSvg.setAttribute("class", "chart-svg");
    bSvg.setAttribute("role", "img");
    bSvg.setAttribute("aria-label", "Top categories by " + catField);

    for (var idx = 0; idx < pairs.length; idx += 1) {
      var y = idx * rowH + 6;
      var barW = Math.max(4, (pairs[idx].count / maxCount) * 340);

      var lbl = document.createElementNS(SVG_NS, "text");
      lbl.setAttribute("x", "4");
      lbl.setAttribute("y", String(y + 13));
      lbl.setAttribute("class", "chart-label");
      lbl.textContent = pairs[idx].label;
      bSvg.appendChild(lbl);

      var rect = document.createElementNS(SVG_NS, "rect");
      rect.setAttribute("x", "280");
      rect.setAttribute("y", String(y + 2));
      rect.setAttribute("width", barW.toFixed(1));
      rect.setAttribute("height", "14");
      rect.setAttribute("rx", "3");
      rect.setAttribute("class", "chart-bar");
      bSvg.appendChild(rect);

      var cnt = document.createElementNS(SVG_NS, "text");
      cnt.setAttribute("x", String(288 + barW));
      cnt.setAttribute("y", String(y + 13));
      cnt.setAttribute("class", "chart-label");
      cnt.textContent = String(pairs[idx].count);
      bSvg.appendChild(cnt);
    }

    chartTitle.textContent = "Top values — " + catField;
    chartHost.appendChild(bSvg);
    chartWrap.hidden = false;
  }

  function initDatasetViewer() {
    var viewer = document.getElementById("dataset-viewer");
    if (!viewer) {
      return;
    }

    var titleEl = document.getElementById("viewer-title");
    var summaryEl = document.getElementById("viewer-summary");
    var badgesEl = document.getElementById("viewer-badges");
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
      fields: [],
      records: [],
      filtered: [],
      sortKey: "",
      sortAsc: true,
      page: 1,
      pageSize: 25,
    };

    function renderRows() {
      var q = (searchEl ? searchEl.value : "").trim().toLowerCase();
      state.filtered = state.records.filter(function (row) {
        if (!q) return true;
        for (var i = 0; i < state.fields.length; i += 1) {
          var v = row[state.fields[i].name];
          if (v !== null && v !== undefined && String(v).toLowerCase().indexOf(q) !== -1) {
            return true;
          }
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
          if (!isNaN(an) && !isNaN(bn)) return (an - bn) * dir;
          return String(av).localeCompare(String(bv)) * dir;
        });
      }

      var totalPages = Math.max(1, Math.ceil(state.filtered.length / state.pageSize));
      if (state.page > totalPages) state.page = totalPages;
      var start = (state.page - 1) * state.pageSize;
      var slice = state.filtered.slice(start, start + state.pageSize);

      clearNode(theadRow);
      for (var h = 0; h < state.fields.length; h += 1) {
        var fld = state.fields[h];
        var th = document.createElement("th");
        th.setAttribute("scope", "col");
        th.setAttribute(
          "aria-sort",
          state.sortKey === fld.name ? (state.sortAsc ? "ascending" : "descending") : "none"
        );
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "sort-btn";
        btn.textContent = fld.name + (state.sortKey === fld.name ? (state.sortAsc ? " ↑" : " ↓") : "");
        btn.setAttribute("data-sort-key", fld.name);
        btn.addEventListener("click", function () {
          var nextKey = this.getAttribute("data-sort-key");
          if (state.sortKey === nextKey) {
            state.sortAsc = !state.sortAsc;
          } else {
            state.sortKey = nextKey;
            state.sortAsc = true;
          }
          state.page = 1;
          renderRows();
        });
        th.appendChild(btn);
        theadRow.appendChild(th);
      }

      clearNode(tbody);
      for (var r = 0; r < slice.length; r += 1) {
        var row = slice[r];
        var tr = document.createElement("tr");
        for (var c = 0; c < state.fields.length; c += 1) {
          var key = state.fields[c].name;
          var td = document.createElement("td");
          var val = row[key];
          if (key === "url" && typeof val === "string" && val.indexOf("https://") === 0) {
            var a = document.createElement("a");
            a.href = val;
            a.rel = "noopener noreferrer";
            a.textContent = "Source link";
            td.appendChild(a);
          } else {
            td.textContent = val === null || val === undefined ? "—" : String(val);
          }
          tr.appendChild(td);
        }
        tbody.appendChild(tr);
      }

      statusEl.textContent =
        "Showing " + slice.length + " of " + state.filtered.length + " matching rows (" + state.records.length + " total mirrored).";
      pageLabel.textContent = "Page " + state.page + " / " + totalPages;
      prevBtn.disabled = state.page <= 1;
      nextBtn.disabled = state.page >= totalPages;
    }

    function openDataset(datasetId) {
      if (!datasetId || !/^[a-z0-9-]+$/.test(datasetId)) {
        return;
      }
      state.datasetId = datasetId;
      state.page = 1;
      state.sortKey = "";
      state.sortAsc = true;
      if (searchEl) searchEl.value = "";
      copyStatus.textContent = "";
      viewer.hidden = false;
      titleEl.textContent = "Loading " + datasetId + "...";
      statusEl.textContent = "Fetching manifest and normalized shard from govdata-api.eyeeh.ca...";
      clearNode(theadRow);
      clearNode(tbody);
      clearNode(badgesEl);

      var baseUrl = API_ORIGIN + "/v1/datasets/" + datasetId;
      dlJson.href = baseUrl + "/latest.json";
      dlCsv.href = baseUrl + "/latest.csv";
      dlManifest.href = baseUrl + "/manifest.json";

      try {
        var nextUrl = new URL(window.location.href);
        nextUrl.searchParams.set("dataset", datasetId);
        window.history.replaceState(null, "", nextUrl.toString());
      } catch (_err) {
        /* ignore history errors */
      }

      viewer.scrollIntoView({ behavior: "smooth", block: "start" });

      Promise.all([
        window.fetch(baseUrl + "/manifest.json").then(function (r) {
          if (!r.ok) throw new Error("manifest HTTP " + r.status);
          return r.json();
        }),
        window.fetch(baseUrl + "/latest.json").then(function (r) {
          if (!r.ok) throw new Error("data HTTP " + r.status);
          return r.json();
        }),
      ])
        .then(function (pair) {
          var manifest = pair[0];
          var data = pair[1];
          var isFr = currentLang() === "fr";
          titleEl.textContent = isFr ? manifest.title_fr || manifest.title_en : manifest.title_en;
          summaryEl.textContent = isFr ? manifest.summary_fr || manifest.summary_en : manifest.summary_en;
          pubEl.textContent = isFr ? manifest.publisher_fr || manifest.publisher_en : manifest.publisher_en;
          mirEl.textContent = manifest.mirrored_at || "—";
          licLink.textContent = manifest.license_id || "—";
          if (manifest.license_url && manifest.license_url.indexOf("https://") === 0) {
            licLink.href = manifest.license_url;
          }
          if (manifest.upstream_portal_url && manifest.upstream_portal_url.indexOf("https://") === 0) {
            upLink.href = manifest.upstream_portal_url;
          }
          attrEl.textContent = isFr ? manifest.attribution_fr || manifest.attribution_en : manifest.attribution_en;

          var jsonArt = null;
          if (Array.isArray(manifest.artifacts)) {
            for (var a = 0; a < manifest.artifacts.length; a += 1) {
              if (manifest.artifacts[a].format === "json") {
                jsonArt = manifest.artifacts[a];
                break;
              }
            }
          }
          shaEl.textContent = jsonArt && jsonArt.sha256 ? jsonArt.sha256 : "—";

          var b1 = document.createElement("span");
          b1.className = "badge badge-live";
          b1.textContent = "Mirrored Live";
          var b2 = document.createElement("span");
          b2.className = "badge badge-jur";
          b2.textContent = manifest.jurisdiction || "";
          var b3 = document.createElement("span");
          b3.className = "badge badge-tier";
          b3.textContent = manifest.tier || "";
          badgesEl.appendChild(b1);
          badgesEl.appendChild(b2);
          badgesEl.appendChild(b3);

          state.fields = Array.isArray(data.fields) ? data.fields : [];
          state.records = Array.isArray(data.records) ? data.records : [];
          renderChart(chartWrap, chartHost, chartTitle, state.records, state.fields);
          renderRows();
        })
        .catch(function (err) {
          titleEl.textContent = datasetId + " — Mirror Not Yet Available";
          statusEl.textContent =
            "Could not load mirrored data from " + baseUrl + " (" + String(err.message || err) + ").";
          chartWrap.hidden = true;
        });
    }

    var inspectBtns = document.querySelectorAll("[data-inspect-id]");
    for (var i = 0; i < inspectBtns.length; i += 1) {
      inspectBtns[i].addEventListener("click", function (ev) {
        ev.preventDefault();
        openDataset(this.getAttribute("data-inspect-id"));
      });
    }

    if (closeBtn) {
      closeBtn.addEventListener("click", function () {
        viewer.hidden = true;
      });
    }
    if (searchEl) {
      searchEl.addEventListener("input", function () {
        state.page = 1;
        renderRows();
      });
    }
    if (pageSizeEl) {
      pageSizeEl.addEventListener("change", function () {
        state.pageSize = Number(pageSizeEl.value) || 25;
        state.page = 1;
        renderRows();
      });
    }
    if (prevBtn) {
      prevBtn.addEventListener("click", function () {
        if (state.page > 1) {
          state.page -= 1;
          renderRows();
        }
      });
    }
    if (nextBtn) {
      nextBtn.addEventListener("click", function () {
        state.page += 1;
        renderRows();
      });
    }
    if (copyShaBtn) {
      copyShaBtn.addEventListener("click", function () {
        var text = shaEl.textContent || "";
        if (!text || text === "—") return;
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard
            .writeText(text)
            .then(function () {
              copyStatus.textContent = "Copied!";
            })
            .catch(function () {
              copyStatus.textContent = "Select & copy manually.";
            });
        } else {
          copyStatus.textContent = "Select & copy manually.";
        }
      });
    }
    if (exportBtn) {
      exportBtn.addEventListener("click", function () {
        if (!state.fields.length || !state.filtered.length) return;
        var names = state.fields.map(function (f) {
          return f.name;
        });
        var lines = [names.map(csvCell).join(",")];
        for (var r = 0; r < state.filtered.length; r += 1) {
          var row = state.filtered[r];
          lines.push(
            names
              .map(function (n) {
                return csvCell(row[n]);
              })
              .join(",")
          );
        }
        var blob = new Blob([lines.join("\n") + "\n"], { type: "text/csv;charset=utf-8" });
        var url = URL.createObjectURL(blob);
        var link = document.createElement("a");
        link.href = url;
        link.download = (state.datasetId || "dataset") + "-filtered.csv";
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(url);
      });
    }

    var params = new URLSearchParams(window.location.search);
    var requested = params.get("dataset");
    if (requested) {
      openDataset(requested);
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

      var isFr = currentLang() === "fr";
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
      var isFr = currentLang() === "fr";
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

  applyTheme(readPref(THEME_KEY, "system"));
  applyLang(readPref(LANG_KEY, "en"));
  bindSwitches();
  initExploreFilters();
  initPortalFilters();
  initDatasetViewer();
  hydrateLiveCatalog();
})();
