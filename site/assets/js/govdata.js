/* EyeEh GovData — Pure Vanilla JS (Zero-XSS: textContent/createElement/createElementNS only) */
(function () {
  "use strict";

  var API_ORIGIN = "https://govdata-api.eyeeh.ca";
  var LANG_KEY = "eyeeh_govdata_lang";
  var THEME_KEY = "eyeeh_govdata_theme";
  var SVG_NS = "http://www.w3.org/2000/svg";
  var langListeners = [];
  var catalogPromise = null;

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
              if (feedback) feedback.textContent = "Copied snippet to clipboard.";
            })
            .catch(function () {
              if (feedback) feedback.textContent = "Copy manually by selecting the code block.";
            });
        } else if (feedback) {
          feedback.textContent = "Copy manually by selecting the code block.";
        }
      });
    }
  }

  function fetchCatalogIndex() {
    if (!catalogPromise) {
      catalogPromise = window
        .fetch(API_ORIGIN + "/v1/catalog/index.json", { method: "GET" })
        .then(function (res) { return res.ok ? res.json() : null; })
        .catch(function () { return null; });
    }
    return catalogPromise;
  }

  function hydrateLiveCatalog() {
    if (typeof window.fetch !== "function") return;
    var probeStatus = document.getElementById("api-probe-status");
    fetchCatalogIndex()
      .then(function (data) {
        if (!data || !Array.isArray(data.datasets)) return;
        var liveCount = 0;
        var totalRecords = 0;
        var byId = {};
        for (var i = 0; i < data.datasets.length; i += 1) {
          var item = data.datasets[i];
          if (!item || !item.dataset_id) continue;
          byId[item.dataset_id] = item;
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
            liveCount + " datasets mirrored live (" + totalRecords + " normalized rows) via govdata-api.eyeeh.ca.";
        }
        var pRecords = document.getElementById("pulse-records");
        if (pRecords) pRecords.textContent = totalRecords.toLocaleString("en-CA");
        var pBills = document.getElementById("pulse-bills");
        if (pBills && byId["ca-parl-bills"]) pBills.textContent = String(byId["ca-parl-bills"].record_count || "—");
        var pRecalls = document.getElementById("pulse-recalls");
        if (pRecalls && byId["ca-recalls-safety"]) pRecalls.textContent = String(byId["ca-recalls-safety"].record_count || "—");

        var jumpSel = document.getElementById("viewer-jump");
        if (jumpSel && jumpSel.options.length <= 1) {
          for (var j = 0; j < data.datasets.length; j += 1) {
            var ds = data.datasets[j];
            var opt = document.createElement("option");
            opt.value = ds.dataset_id;
            opt.textContent = "[" + ds.jurisdiction + "] " + (ds.title_en || ds.dataset_id);
            jumpSel.appendChild(opt);
          }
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

  function hydratePulse() {
    var rateEl = document.getElementById("pulse-policy-rate");
    var fxEl = document.getElementById("pulse-fx");
    var cpiEl = document.getElementById("pulse-cpi");
    var yieldEl = document.getElementById("pulse-yield-10y");
    if (!rateEl && !fxEl && !cpiEl && !yieldEl) return;

    window
      .fetch(API_ORIGIN + "/v1/datasets/ca-boc-valet-rates/latest.json")
      .then(function (r) {
        return r.ok ? r.json() : null;
      })
      .then(function (data) {
        if (!data || !Array.isArray(data.records)) return;
        for (var i = data.records.length - 1; i >= 0; i -= 1) {
          var row = data.records[i];
          if (rateEl && rateEl.textContent === "—" && row.policy_rate_pct !== null && row.policy_rate_pct !== undefined) {
            rateEl.textContent = Number(row.policy_rate_pct).toFixed(2) + "%";
            var pd = document.getElementById("pulse-policy-date");
            if (pd && row.date) pd.textContent = "As of " + row.date;
          }
          if (fxEl && fxEl.textContent === "—" && row.usd_cad_fx !== null && row.usd_cad_fx !== undefined) {
            fxEl.textContent = Number(row.usd_cad_fx).toFixed(4);
            var fd = document.getElementById("pulse-fx-date");
            if (fd && row.date) fd.textContent = "As of " + row.date;
          }
        }
      })
      .catch(function () {
        /* ignore offline */
      });

    if (cpiEl) {
      window
        .fetch(API_ORIGIN + "/v1/datasets/ca-boc-cpi-inflation/latest.json")
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) {
          if (!data || !Array.isArray(data.records)) return;
          for (var i = data.records.length - 1; i >= 0; i -= 1) {
            var row = data.records[i];
            if (row.cpi_total_pct !== null && row.cpi_total_pct !== undefined) {
              cpiEl.textContent = Number(row.cpi_total_pct).toFixed(1) + "%";
              var cd = document.getElementById("pulse-cpi-date");
              if (cd && row.date) cd.textContent = "As of " + row.date;
              break;
            }
          }
        })
        .catch(function () { /* ignore offline */ });
    }

    window
      .fetch(API_ORIGIN + "/v1/datasets/ca-boc-bond-yields/latest.json")
      .then(function (r) {
        return r.ok ? r.json() : null;
      })
      .then(function (data) {
        if (!data || !Array.isArray(data.records)) return;
        for (var i = data.records.length - 1; i >= 0; i -= 1) {
          var row = data.records[i];
          if (yieldEl && row.yield_10y_pct !== null && row.yield_10y_pct !== undefined) {
            yieldEl.textContent = Number(row.yield_10y_pct).toFixed(2) + "%";
            var ys = document.getElementById("pulse-yield-sub");
            if (ys && row.date) ys.textContent = "As of " + row.date;
            break;
          }
        }
      })
      .catch(function () {
        /* ignore offline */
      });
  }

  function hydrateFederatedPortals() {
    var homeStrip = document.getElementById("federated-strip");
    var expSection = document.getElementById("federated-explorer");
    if (!homeStrip && !expSection) return;

    window
      .fetch(API_ORIGIN + "/v1/catalog/federated-portals.json")
      .then(function (r) {
        return r.ok ? r.json() : null;
      })
      .then(function (data) {
        if (!data || !Array.isArray(data.portals)) return;
        var okPortals = data.portals.filter(function (p) {
          return p && p.status === "ok" && Array.isArray(p.samples) && p.samples.length > 0;
        });
        if (!okPortals.length) return;

        if (homeStrip) {
          var sum = document.getElementById("federated-summary");
          var grid = document.getElementById("federated-grid");
          if (sum) {
            sum.textContent =
              okPortals.length +
              " of " +
              data.portals.length +
              " official Canadian portals actively sampled · Updated " +
              (data.generated_at || "recently") +
              ".";
          }
          if (grid) {
            clearNode(grid);
            for (var i = 0; i < okPortals.length; i += 1) {
              var p = okPortals[i];
              var a = document.createElement("a");
              a.className = "portal-chip";
              a.href = p.portal_url && p.portal_url.indexOf("https://") === 0 ? p.portal_url : "/portals/";
              a.rel = "noopener noreferrer";
              var jur = document.createElement("span");
              jur.className = "badge badge-jur";
              jur.textContent = p.jurisdiction || "";
              var nm = document.createElement("span");
              nm.textContent = " " + (p.name_en || p.portal_id) + " (" + p.sampled_count + ")";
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
            expSum.textContent =
              okPortals.length + " portals returned live catalog samples (up to 3 shown per portal).";
          }
          if (tbody) {
            clearNode(tbody);
            for (var j = 0; j < okPortals.length; j += 1) {
              var portal = okPortals[j];
              var slice = portal.samples.slice(0, 3);
              for (var s = 0; s < slice.length; s += 1) {
                var samp = slice[s];
                var tr = document.createElement("tr");
                var tdP = document.createElement("td");
                tdP.textContent = portal.name_en || portal.portal_id;
                var tdJ = document.createElement("td");
                tdJ.textContent = portal.jurisdiction || "";
                var tdT = document.createElement("td");
                var titleText = samp.title || samp.name || samp.dataset_id || "—";
                if (samp.url && typeof samp.url === "string" && samp.url.indexOf("https://") === 0) {
                  var link = document.createElement("a");
                  link.href = samp.url;
                  link.rel = "noopener noreferrer";
                  link.textContent = titleText;
                  tdT.appendChild(link);
                } else {
                  tdT.textContent = titleText;
                }
                var tdD = document.createElement("td");
                tdD.textContent = (samp.modified || samp.updated_at || "—").slice(0, 10);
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
      })
      .catch(function () {
        /* graceful static fallback */
      });
  }

  function csvCell(val) {
    var s = val === null || val === undefined ? "" : String(val);
    if (s.indexOf('"') !== -1 || s.indexOf(",") !== -1 || s.indexOf("\n") !== -1) {
      return '"' + s.replace(/"/g, '""') + '"';
    }
    return s;
  }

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

    addCard("Rows", String(records.length));
    addCard("Columns", String(fields.length));

    var dateField = null;
    var numField = null;
    for (var i = 0; i < fields.length; i += 1) {
      if (!dateField && fields[i].name.indexOf("date") !== -1) dateField = fields[i].name;
      if (!numField && fields[i].type === "number") numField = fields[i].name;
    }
    if (dateField) {
      var firstD = records[0][dateField];
      var lastD = records[records.length - 1][dateField];
      if (firstD && lastD) addCard("Date Range", String(firstD) + " → " + String(lastD));
    }
    if (numField) {
      var vals = [];
      for (var r = 0; r < records.length; r += 1) {
        var n = Number(records[r][numField]);
        if (records[r][numField] !== null && records[r][numField] !== "" && !isNaN(n)) vals.push(n);
      }
      if (vals.length) {
        var minV = Math.min.apply(null, vals);
        var maxV = Math.max.apply(null, vals);
        var lastV = vals[vals.length - 1];
        addCard("Latest " + numField, lastV.toFixed(lastV > 10 ? 2 : 3));
        addCard("Min / Max", minV.toFixed(minV > 10 ? 2 : 3) + " / " + maxV.toFixed(maxV > 10 ? 2 : 3));
      }
    }
    metricsEl.hidden = false;
  }

  function renderChart(chartWrap, chartHost, chartTitle, records, fields, forcedCol) {
    clearNode(chartHost);
    chartWrap.hidden = true;
    if (!records || !records.length || !fields || !fields.length) return;

    var dateField = null;
    var numFields = [];
    var catField = null;
    for (var i = 0; i < fields.length; i += 1) {
      var f = fields[i];
      if (!dateField && (f.name === "date" || f.name.indexOf("date") !== -1)) dateField = f.name;
      if (f.type === "number" && numFields.length < 4) numFields.push(f.name);
      if (!catField && f.type === "string" && f.name !== "url" && f.name !== "notes") catField = f.name;
    }

    if (forcedCol) {
      var chosen = null;
      for (var fc = 0; fc < fields.length; fc += 1) {
        if (fields[fc].name === forcedCol) { chosen = fields[fc]; break; }
      }
      if (chosen && chosen.type === "number") {
        numFields = [chosen.name];
        if (!dateField) {
          var valsOnly = [];
          for (var vr = 0; vr < records.length; vr += 1) {
            var vn = Number(records[vr][chosen.name]);
            if (records[vr][chosen.name] !== null && records[vr][chosen.name] !== "" && !isNaN(vn)) valsOnly.push({ idx: vr, x: String(vr + 1), y: vn });
          }
          if (valsOnly.length >= 2) {
            dateField = "__idx";
          }
        }
      } else if (chosen) {
        catField = chosen.name;
        numFields = [];
      }
    }

    if (dateField && numFields.length && records.length >= 2) {
      var seriesList = [];
      var globalMin = Infinity;
      var globalMax = -Infinity;
      for (var s = 0; s < numFields.length; s += 1) {
        var nf = numFields[s];
        var pts = [];
        for (var p = 0; p < records.length; p += 1) {
          var raw = records[p][nf];
          if (raw === null || raw === undefined || raw === "") continue;
          var yVal = Number(raw);
          if (!isNaN(yVal)) {
            pts.push({ idx: p, x: String(records[p][dateField] || ""), y: yVal });
            if (yVal < globalMin) globalMin = yVal;
            if (yVal > globalMax) globalMax = yVal;
          }
        }
        if (pts.length >= 2) seriesList.push({ name: nf, pts: pts });
      }
      if (seriesList.length && isFinite(globalMin) && isFinite(globalMax)) {
        var span = globalMax - globalMin || 1;
        var w = 680;
        var h = 165;
        var pad = 26;
        var svg = document.createElementNS(SVG_NS, "svg");
        svg.setAttribute("viewBox", "0 0 " + w + " " + h);
        svg.setAttribute("class", "chart-svg");
        svg.setAttribute("role", "img");
        svg.setAttribute("aria-label", numFields.join(", ") + " time series");

        var lineClasses = ["chart-line", "chart-line-2", "chart-line-3", "chart-line-4"];
        for (var si = 0; si < seriesList.length; si += 1) {
          var ser = seriesList[si];
          var dParts = [];
          for (var k = 0; k < ser.pts.length; k += 1) {
            var px = pad + (ser.pts[k].idx / Math.max(1, records.length - 1)) * (w - pad * 2);
            var py = h - pad - ((ser.pts[k].y - globalMin) / span) * (h - pad * 2);
            dParts.push((k === 0 ? "M" : "L") + px.toFixed(1) + "," + py.toFixed(1));
          }
          var path = document.createElementNS(SVG_NS, "path");
          path.setAttribute("d", dParts.join(" "));
          path.setAttribute("class", lineClasses[si] || "chart-line");
          svg.appendChild(path);

          var leg = document.createElementNS(SVG_NS, "text");
          leg.setAttribute("x", String(pad + si * 130));
          leg.setAttribute("y", "14");
          leg.setAttribute("class", "chart-legend-" + ((si % 4) + 1));
          leg.textContent = "■ " + ser.name;
          svg.appendChild(leg);
        }

        var tMin = document.createElementNS(SVG_NS, "text");
        tMin.setAttribute("x", String(pad));
        tMin.setAttribute("y", String(h - 6));
        tMin.setAttribute("class", "chart-label");
        tMin.textContent = (records[0][dateField] || "") + " · min " + globalMin.toFixed(3);
        svg.appendChild(tMin);

        var tMax = document.createElementNS(SVG_NS, "text");
        tMax.setAttribute("x", String(w - pad));
        tMax.setAttribute("y", String(h - 6));
        tMax.setAttribute("text-anchor", "end");
        tMax.setAttribute("class", "chart-label");
        tMax.textContent = (records[records.length - 1][dateField] || "") + " · max " + globalMax.toFixed(3);
        svg.appendChild(tMax);

        chartTitle.textContent = seriesList.map(function (x) { return x.name; }).join(" · ");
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
      if (Object.prototype.hasOwnProperty.call(counts, ck)) pairs.push({ label: ck, count: counts[ck] });
    }
    pairs.sort(function (a, b) { return b.count - a.count; });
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
    if (!viewer) return;

    var titleEl = document.getElementById("viewer-title");
    var summaryEl = document.getElementById("viewer-summary");
    var badgesEl = document.getElementById("viewer-badges");
    var metricsEl = document.getElementById("viewer-metrics");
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

    var state = { datasetId: "", fields: [], records: [], filtered: [], sortKey: "", sortAsc: true, page: 1, pageSize: 25 };

    function renderRows() {
      var q = (searchEl ? searchEl.value : "").trim().toLowerCase();
      state.filtered = state.records.filter(function (row) {
        if (!q) return true;
        for (var i = 0; i < state.fields.length; i += 1) {
          var v = row[state.fields[i].name];
          if (v !== null && v !== undefined && String(v).toLowerCase().indexOf(q) !== -1) return true;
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
        th.setAttribute("aria-sort", state.sortKey === fld.name ? (state.sortAsc ? "ascending" : "descending") : "none");
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "sort-btn";
        btn.textContent = fld.name + (state.sortKey === fld.name ? (state.sortAsc ? " ↑" : " ↓") : "");
        btn.setAttribute("data-sort-key", fld.name);
        btn.addEventListener("click", function () {
          var nextKey = this.getAttribute("data-sort-key");
          if (state.sortKey === nextKey) state.sortAsc = !state.sortAsc;
          else { state.sortKey = nextKey; state.sortAsc = true; }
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

      statusEl.textContent = "Showing " + slice.length + " of " + state.filtered.length + " matching rows (" + state.records.length + " total mirrored).";
      pageLabel.textContent = "Page " + state.page + " / " + totalPages;
      prevBtn.disabled = state.page <= 1;
      nextBtn.disabled = state.page >= totalPages;
    }

    function openDataset(datasetId) {
      if (!datasetId || !/^[a-z0-9-]+$/.test(datasetId)) return;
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
        window.fetch(baseUrl + "/manifest.json").then(function (r) { if (!r.ok) throw new Error("manifest HTTP " + r.status); return r.json(); }),
        window.fetch(baseUrl + "/latest.json").then(function (r) { if (!r.ok) throw new Error("data HTTP " + r.status); return r.json(); }),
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
          if (manifest.license_url && manifest.license_url.indexOf("https://") === 0) licLink.href = manifest.license_url;
          if (manifest.upstream_portal_url && manifest.upstream_portal_url.indexOf("https://") === 0) upLink.href = manifest.upstream_portal_url;
          attrEl.textContent = isFr ? manifest.attribution_fr || manifest.attribution_en : manifest.attribution_en;

          var jsonArt = null;
          if (Array.isArray(manifest.artifacts)) {
            for (var a = 0; a < manifest.artifacts.length; a += 1) {
              if (manifest.artifacts[a].format === "json") { jsonArt = manifest.artifacts[a]; break; }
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
          if (jumpSel) jumpSel.value = datasetId;
          if (chartColSel) {
            clearNode(chartColSel);
            var autoOpt = document.createElement("option");
            autoOpt.value = "";
            autoOpt.textContent = "Auto";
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
        })
        .catch(function (err) {
          titleEl.textContent = datasetId + " — Mirror Not Yet Available";
          statusEl.textContent = "Could not load mirrored data from " + baseUrl + " (" + String(err.message || err) + ").";
          chartWrap.hidden = true;
          if (metricsEl) metricsEl.hidden = true;
        });
    }

    var inspectBtns = document.querySelectorAll("[data-inspect-id]");
    for (var i = 0; i < inspectBtns.length; i += 1) {
      inspectBtns[i].addEventListener("click", function (ev) {
        ev.preventDefault();
        openDataset(this.getAttribute("data-inspect-id"));
      });
    }
    if (closeBtn) closeBtn.addEventListener("click", function () { viewer.hidden = true; });
    if (chartColSel) {
      chartColSel.addEventListener("change", function () {
        renderChart(chartWrap, chartHost, chartTitle, state.records, state.fields, chartColSel.value);
      });
    }
    if (jumpSel) {
      jumpSel.addEventListener("change", function () {
        if (jumpSel.value) openDataset(jumpSel.value);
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
          navigator.clipboard.writeText(text).then(function () { copyStatus.textContent = "Copied!"; }).catch(function () { copyStatus.textContent = "Select & copy manually."; });
        } else { copyStatus.textContent = "Select & copy manually."; }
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
        URL.revokeObjectURL(url);
      });
    }

    var requested = new URLSearchParams(window.location.search).get("dataset");
    if (requested) openDataset(requested);
  }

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

    function update() {
      var q = (qInput ? qInput.value : "").trim().toLowerCase();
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
        if (q && (card.textContent || "").toLowerCase().indexOf(q) === -1) match = false;
        card.hidden = !match;
        if (match) shown += 1;
      }
      var isFr = currentLang() === "fr";
      status.textContent = isFr
        ? shown + " sur " + cards.length + " jeux de données affichés."
        : "Showing " + shown + " of " + cards.length + " datasets.";
    }

    var controls = [qInput, domainSel, tierSel, jurSel, kindSel, cadenceSel];
    for (var i = 0; i < controls.length; i += 1) {
      if (controls[i]) { controls[i].addEventListener("input", update); controls[i].addEventListener("change", update); }
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        if (qInput) qInput.value = "";
        if (domainSel) domainSel.value = "";
        if (tierSel) tierSel.value = "";
        if (jurSel) jurSel.value = "";
        if (kindSel) kindSel.value = "";
        if (cadenceSel) cadenceSel.value = "";
        update();
      });
    }
    form.addEventListener("submit", function (ev) { ev.preventDefault(); update(); });
    langListeners.push(update);
    update();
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
      var q = (qInput ? qInput.value : "").trim().toLowerCase();
      var tier = tierSel ? tierSel.value : "";
      var third = thirdSel ? thirdSel.value : "";
      var shown = 0;
      for (var i = 0; i < rows.length; i += 1) {
        var row = rows[i];
        var match = true;
        if (tier && row.getAttribute("data-tier") !== tier) match = false;
        if (third && row.getAttribute(thirdAttr) !== third) match = false;
        if (q && (row.textContent || "").toLowerCase().indexOf(q) === -1) match = false;
        row.hidden = !match;
        if (match) shown += 1;
      }
      var isFr = currentLang() === "fr";
      status.textContent = isFr
        ? shown + " sur " + rows.length + " " + nounFr + " affichés."
        : "Showing " + shown + " of " + rows.length + " " + nounEn + ".";
    }

    var controls = [qInput, tierSel, thirdSel];
    for (var i = 0; i < controls.length; i += 1) {
      if (controls[i]) { controls[i].addEventListener("input", update); controls[i].addEventListener("change", update); }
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

  function hydrateInsights() {
    if (!document.getElementById("insight-macro")) return;

    function fetchJson(id) {
      return window.fetch(API_ORIGIN + "/v1/datasets/" + id + "/latest.json").then(function (r) {
        return r.ok ? r.json() : null;
      }).catch(function () { return null; });
    }

    fetchJson("ca-boc-valet-rates").then(function (d) {
      if (!d || !Array.isArray(d.records)) return;
      for (var i = d.records.length - 1; i >= 0; i -= 1) {
        var r = d.records[i];
        var el = document.getElementById("ins-rate");
        if (el && el.textContent === "—" && r.policy_rate_pct !== null && r.policy_rate_pct !== undefined) {
          el.textContent = Number(r.policy_rate_pct).toFixed(2) + "%";
          var dt = document.getElementById("ins-rate-d");
          if (dt && r.date) dt.textContent = "As of " + r.date;
          break;
        }
      }
    });

    fetchJson("ca-boc-cpi-inflation").then(function (d) {
      if (!d || !Array.isArray(d.records)) return;
      for (var i = d.records.length - 1; i >= 0; i -= 1) {
        var r = d.records[i];
        if (r.cpi_total_pct !== null && r.cpi_total_pct !== undefined) {
          var c = document.getElementById("ins-cpi");
          var t = document.getElementById("ins-cpi-trim");
          var dt = document.getElementById("ins-cpi-d");
          if (c) c.textContent = Number(r.cpi_total_pct).toFixed(1) + "%";
          if (t && r.cpi_trim_pct !== null && r.cpi_trim_pct !== undefined) t.textContent = Number(r.cpi_trim_pct).toFixed(1) + "%";
          if (dt && r.date) dt.textContent = "As of " + r.date;
          break;
        }
      }
    });

    fetchJson("ca-boc-fx-basket").then(function (d) {
      if (!d || !Array.isArray(d.records)) return;
      for (var i = d.records.length - 1; i >= 0; i -= 1) {
        var r = d.records[i];
        if (r.usd_cad_fx !== null && r.usd_cad_fx !== undefined) {
          var u = document.getElementById("ins-usd");
          var e = document.getElementById("ins-eur");
          var dt = document.getElementById("ins-fx-d");
          if (u) u.textContent = Number(r.usd_cad_fx).toFixed(4);
          if (e && r.eur_cad_fx !== null && r.eur_cad_fx !== undefined) e.textContent = Number(r.eur_cad_fx).toFixed(4);
          if (dt && r.date) dt.textContent = "As of " + r.date;
          break;
        }
      }
    });

    fetchJson("ca-boc-bond-yields").then(function (d) {
      if (!d || !Array.isArray(d.records)) return;
      var host = document.getElementById("ins-yield-chart");
      var title = document.getElementById("ins-yield-title");
      var wrap = host ? host.parentElement : null;
      if (host && title && wrap) renderChart(wrap, host, title, d.records, d.fields || [], "");
      for (var i = d.records.length - 1; i >= 0; i -= 1) {
        var r = d.records[i];
        if (r.yield_10y_pct !== null && r.yield_2y_pct !== null && r.yield_10y_pct !== undefined && r.yield_2y_pct !== undefined) {
          var sp = document.getElementById("ins-spread");
          if (sp) {
            var bps = Math.round((Number(r.yield_10y_pct) - Number(r.yield_2y_pct)) * 100);
            sp.textContent = (bps >= 0 ? "+" : "") + bps + " bps";
          }
          break;
        }
      }
    });

    fetchJson("ca-parl-bills").then(function (d) {
      if (!d || !Array.isArray(d.records)) return;
      var sum = document.getElementById("ins-parl-summary");
      if (sum) sum.textContent = d.records.length + " federal bills tracked from Parliament of Canada LEGISinfo.";
      var host = document.getElementById("ins-parl-chart");
      var wrap = host ? host.parentElement : null;
      if (host && wrap) {
        renderChart(wrap, host, document.createElement("h3"), d.records, [{ name: "status", type: "string" }], "status");
      }
      var tbody = document.getElementById("ins-parl-tbody");
      if (tbody) {
        clearNode(tbody);
        var sorted = d.records.slice().sort(function (a, b) {
          return String(b.latest_activity || "").localeCompare(String(a.latest_activity || ""));
        }).slice(0, 8);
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
    });

    fetchJson("ca-recalls-safety").then(function (d) {
      var list = document.getElementById("ins-recalls-list");
      if (!list || !d || !Array.isArray(d.records)) return;
      clearNode(list);
      var slice = d.records.slice(0, 8);
      for (var i = 0; i < slice.length; i += 1) {
        var r = slice[i];
        var li = document.createElement("li");
        if (r.url && typeof r.url === "string" && r.url.indexOf("https://") === 0) {
          var a = document.createElement("a");
          a.href = r.url;
          a.rel = "noopener noreferrer";
          a.textContent = r.title || "Recall";
          li.appendChild(a);
        } else {
          li.textContent = r.title || "Recall";
        }
        if (r.published) {
          var sp = document.createElement("span");
          sp.className = "hint-line";
          sp.textContent = " (" + r.published + ")";
          li.appendChild(sp);
        }
        list.appendChild(li);
      }
    });

    fetchJson("ca-eccc-aqhi-realtime").then(function (d) {
      var grid = document.getElementById("ins-aqhi-grid");
      if (!grid || !d || !Array.isArray(d.records)) return;
      clearNode(grid);
      var seen = {};
      var shown = 0;
      for (var i = 0; i < d.records.length && shown < 18; i += 1) {
        var r = d.records[i];
        var name = r.location_name_en || r.location_name_fr;
        var val = Number(r.aqhi);
        if (!name || seen[name] || isNaN(val)) continue;
        seen[name] = true;
        shown += 1;
        var chip = document.createElement("span");
        chip.className = "portal-chip";
        var badge = document.createElement("span");
        badge.className = val >= 7 ? "badge badge-aqhi-high" : (val >= 4 ? "badge badge-aqhi-mod" : "badge badge-live");
        badge.textContent = val.toFixed(1);
        chip.appendChild(badge);
        var nm = document.createElement("span");
        nm.textContent = " " + name;
        chip.appendChild(nm);
        grid.appendChild(chip);
      }
    });
  }

  applyTheme(readPref(THEME_KEY, "system"));
  applyLang(readPref(LANG_KEY, "en"));
  bindSwitches();
  bindCopyButtons();
  initExploreFilters();
  initTableFilters("portal-filter-form", "portals-table", "portal-status", "portal-q", "portal-tier", "portal-jur", "data-jur", "portal-reset", "portals", "portails");
  initTableFilters("compare-filter-form", "compare-table", "compare-status", "compare-q", "compare-tier", "compare-protocol", "data-protocol", "compare-reset", "jurisdictions", "juridictions");
  initDatasetViewer();
  hydrateLiveCatalog();
  hydratePulse();
  hydrateFederatedPortals();
  hydrateInsights();
})();
