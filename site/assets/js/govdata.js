/* EyeEh GovData — Pure Vanilla JS (Zero-XSS: textContent/createElement/createElementNS only) */
(function () {
  "use strict";

  var API_ORIGIN = "https://govdata-api.eyeeh.ca";
  var LANG_KEY = "eyeeh_govdata_lang";
  var THEME_KEY = "eyeeh_govdata_theme";
  var SVG_NS = "http://www.w3.org/2000/svg";
  var langListeners = [];
  var catalogPromise = null;
  var searchIndexPromise = null;
  var shardsIndexPromise = null;

  function fetchShardsIndex() {
    if (!shardsIndexPromise) {
      shardsIndexPromise = window
        .fetch(API_ORIGIN + "/v1/catalog/shards-index.json", { method: "GET" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .catch(function () { return null; });
    }
    return shardsIndexPromise;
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

        var fmtAxisVal = function (v) {
          return Math.abs(v) >= 1000 ? Math.round(v).toLocaleString("en-CA") : v.toFixed(3);
        };
        var tMin = document.createElementNS(SVG_NS, "text");
        tMin.setAttribute("x", String(pad));
        tMin.setAttribute("y", String(h - 6));
        tMin.setAttribute("class", "chart-label");
        tMin.textContent = (records[0][dateField] || "") + " · min " + fmtAxisVal(globalMin);
        svg.appendChild(tMin);

        var tMax = document.createElementNS(SVG_NS, "text");
        tMax.setAttribute("x", String(w - pad));
        tMax.setAttribute("y", String(h - 6));
        tMax.setAttribute("text-anchor", "end");
        tMax.setAttribute("class", "chart-label");
        tMax.textContent = (records[records.length - 1][dateField] || "") + " · max " + fmtAxisVal(globalMax);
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

          if (shardsBar) {
            clearNode(shardsBar);
            shardsBar.hidden = true;
            fetchShardsIndex().then(function (si) {
              if (!si || !Array.isArray(si.datasets) || state.datasetId !== datasetId) return;
              var match = null;
              for (var s = 0; s < si.datasets.length; s += 1) {
                if (si.datasets[s].dataset_id === datasetId) { match = si.datasets[s]; break; }
              }
              if (!match || !Array.isArray(match.shards) || !match.shards.length) return;
              var lbl = document.createElement("span");
              lbl.className = "sha-label";
              lbl.textContent = "Shards:";
              shardsBar.appendChild(lbl);

              function makeShardBtn(text, isActive, jsonUrl, csvUrl, labelSuffix) {
                var btn = document.createElement("button");
                btn.type = "button";
                btn.className = "shard-btn";
                btn.setAttribute("aria-pressed", isActive ? "true" : "false");
                btn.textContent = text;
                btn.addEventListener("click", function () {
                  var allB = shardsBar.querySelectorAll(".shard-btn");
                  for (var bi = 0; bi < allB.length; bi += 1) allB[bi].setAttribute("aria-pressed", "false");
                  btn.setAttribute("aria-pressed", "true");
                  statusEl.textContent = "Loading " + labelSuffix + "...";
                  dlJson.href = jsonUrl;
                  dlCsv.href = csvUrl;
                  dlJson.textContent = jsonUrl.split("/").pop() || "latest.json";
                  dlCsv.textContent = csvUrl.split("/").pop() || "latest.csv";
                  window.fetch(jsonUrl).then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); }).then(function (shData) {
                    state.fields = Array.isArray(shData.fields) ? shData.fields : state.fields;
                    state.records = Array.isArray(shData.records) ? shData.records : [];
                    state.page = 1;
                    renderMetrics(metricsEl, state.records, state.fields);
                    renderChart(chartWrap, chartHost, chartTitle, state.records, state.fields, "");
                    renderRows();
                  }).catch(function () {
                    statusEl.textContent = "Failed to load shard " + labelSuffix + ".";
                  });
                });
                shardsBar.appendChild(btn);
              }

              makeShardBtn("Latest", true, baseUrl + "/latest.json", baseUrl + "/latest.csv", "latest.json");
              for (var p = 0; p < match.shards.length; p += 1) {
                var sh = match.shards[p];
                makeShardBtn(
                  sh.partition + " (" + sh.record_count + ")",
                  false,
                  sh.json_url,
                  sh.csv_url,
                  "shard " + sh.partition
                );
              }
              shardsBar.hidden = false;
            });
          }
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

  function renderSvgBarChart(host, pairs, labelMaxLen) {
    if (!host) return;
    clearNode(host);
    if (!pairs || !pairs.length) {
      var empty = document.createElement("p");
      empty.className = "hint-line";
      empty.textContent = "No chart data available yet.";
      host.appendChild(empty);
      return;
    }
    var maxVal = 0;
    for (var i = 0; i < pairs.length; i += 1) {
      if (pairs[i].value > maxVal) maxVal = pairs[i].value;
    }
    if (maxVal <= 0) maxVal = 1;
    var w = 680;
    var rowH = 24;
    var h = pairs.length * rowH + 10;
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    svg.setAttribute("class", "chart-svg");
    svg.setAttribute("role", "img");
    var cap = labelMaxLen || 32;
    for (var idx = 0; idx < pairs.length; idx += 1) {
      var p = pairs[idx];
      var y = idx * rowH + 6;
      var barW = Math.max(4, (p.value / maxVal) * 220);
      var lbl = document.createElementNS(SVG_NS, "text");
      lbl.setAttribute("x", "4");
      lbl.setAttribute("y", String(y + 13));
      lbl.setAttribute("class", "chart-label");
      lbl.textContent = String(p.label || "").slice(0, cap);
      svg.appendChild(lbl);
      var rect = document.createElementNS(SVG_NS, "rect");
      rect.setAttribute("x", "225");
      rect.setAttribute("y", String(y + 2));
      rect.setAttribute("width", barW.toFixed(1));
      rect.setAttribute("height", "14");
      rect.setAttribute("rx", "3");
      rect.setAttribute("class", "chart-bar");
      svg.appendChild(rect);
      var valTxt = document.createElementNS(SVG_NS, "text");
      valTxt.setAttribute("x", String(233 + barW));
      valTxt.setAttribute("y", String(y + 13));
      valTxt.setAttribute("class", "chart-label");
      valTxt.textContent = p.display || String(p.value);
      svg.appendChild(valTxt);
    }
    host.appendChild(svg);
  }

  function formatCad(val) {
    if (val === null || val === undefined || isNaN(Number(val))) return "—";
    return "$" + Math.round(Number(val)).toLocaleString("en-CA");
  }

  function initGlobalSearch() {
    var input = document.getElementById("home-q");
    var resultsBox = document.getElementById("global-search-results");
    if (!input || !resultsBox) return;

    var timer = null;
    function loadIndex() {
      if (!searchIndexPromise) {
        searchIndexPromise = window
          .fetch(API_ORIGIN + "/v1/catalog/search-index.json", { method: "GET" })
          .then(function (r) { return r.ok ? r.json() : null; })
          .catch(function () { return null; });
      }
      return searchIndexPromise;
    }

    var kindLabels = {
      dataset: ["Dataset", "Jeu"],
      mp: ["MP / Riding", "Député / Circ."],
      bill: ["Bill", "Projet de loi"],
      lmia_employer: ["LMIA Employer", "Employeur EIMT"],
      recipient: ["Recipient", "Bénéficiaire"],
      charity: ["Charity", "Organisme"]
    };

    function runSearch() {
      var q = (input.value || "").trim().toLowerCase();
      if (q.length < 2) {
        resultsBox.hidden = true;
        clearNode(resultsBox);
        return;
      }
      loadIndex().then(function (data) {
        if (!data || !Array.isArray(data.items)) return;
        var matches = [];
        for (var i = 0; i < data.items.length; i += 1) {
          var it = data.items[i];
          var hay = ((it.title || "") + " " + (it.subtitle || "") + " " + (it.jur || "")).toLowerCase();
          if (hay.indexOf(q) !== -1) {
            matches.push(it);
            if (matches.length >= 12) break;
          }
        }
        clearNode(resultsBox);
        var header = document.createElement("p");
        header.className = "hint-line";
        var isFr = currentLang() === "fr";
        header.textContent = matches.length
          ? (isFr ? matches.length + " résultat(s) instantané(s) parmi " + data.count + " entrées indexées :" : "Showing " + matches.length + " instant match(es) across " + data.count + " indexed entities:")
          : (isFr ? "Aucun résultat instantané pour « " + q + " »." : "No instant matches for \"" + q + "\".");
        resultsBox.appendChild(header);
        if (matches.length) {
          var list = document.createElement("ul");
          list.className = "global-search-list";
          for (var m = 0; m < matches.length; m += 1) {
            var item = matches[m];
            var li = document.createElement("li");
            var a = document.createElement("a");
            a.className = "global-search-item";
            var href = String(item.href || "/explore/");
            a.href = href.charAt(0) === "/" ? href : "/explore/";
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
      });
    }

    input.addEventListener("input", function () {
      if (timer) window.clearTimeout(timer);
      timer = window.setTimeout(runSearch, 150);
    });
    langListeners.push(runSearch);
  }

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

    var params = new URLSearchParams(window.location.search);
    if (params.get("q") && qInput) qInput.value = params.get("q");

    var allMembers = [];
    var partyAvg = {};
    var nationalMedian = 0;

    function openDossier(mp) {
      if (!dossierPanel || !mp) return;
      var badges = document.getElementById("mp-dossier-badges");
      var nm = document.getElementById("mp-dossier-name");
      var sub = document.getElementById("mp-dossier-sub");
      var kpis = document.getElementById("mp-dossier-kpis");
      var note = document.getElementById("mp-dossier-note");
      if (badges) {
        clearNode(badges);
        var bp = document.createElement("span");
        bp.className = "badge badge-tier";
        bp.textContent = mp.party || "Independent";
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
      if (nm) nm.textContent = mp.name || "MP";
      if (sub) sub.textContent = (mp.constituency || "") + " · Term start: " + (mp.start_date || "—");
      if (kpis) {
        clearNode(kpis);
        var cards = [
          ["Salaries", formatCad(mp.salaries_cad)],
          ["Travel", formatCad(mp.travel_cad)],
          ["Hospitality", formatCad(mp.hospitality_cad)],
          ["Contracts", formatCad(mp.contracts_cad)],
          ["Total Spend", formatCad(mp.total_cad)],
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
          parts.push((vsMed >= 0 ? "+" : "") + vsMed + "% vs. national median (" + formatCad(nationalMedian) + ")");
        }
        if (caucus) parts.push("Caucus average: " + formatCad(caucus));
        note.textContent = parts.join(" · ") || "No quarterly expense row published for this seat yet.";
      }
      dossierPanel.hidden = false;
      dossierPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    function renderMembers() {
      var q = (qInput ? qInput.value : "").trim().toLowerCase();
      var party = partySel ? partySel.value : "";
      var prov = provSel ? provSel.value : "";
      var sortKey = sortSel ? sortSel.value : "total_desc";
      var filtered = allMembers.filter(function (m) {
        if (party && m.party !== party) return false;
        if (prov && m.province !== prov) return false;
        if (q) {
          var hay = ((m.name || "") + " " + (m.constituency || "") + " " + (m.province || "") + " " + (m.party || "")).toLowerCase();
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
          tr.tabIndex = 0;
          var vals = [
            mp.name || "—",
            mp.constituency || "—",
            mp.province || "—",
            mp.party || "—",
            formatCad(mp.salaries_cad),
            formatCad(mp.travel_cad),
            formatCad(mp.total_cad),
          ];
          for (var c = 0; c < vals.length; c += 1) {
            var td = document.createElement("td");
            td.textContent = vals[c];
            tr.appendChild(td);
          }
          tr.addEventListener("click", function () { openDossier(mp); });
          tr.addEventListener("keydown", function (ev) {
            if (ev.key === "Enter" || ev.key === " ") {
              ev.preventDefault();
              openDossier(mp);
            }
          });
          tbody.appendChild(tr);
        })(filtered[i]);
      }
      if (statusEl) {
        var isFr = currentLang() === "fr";
        statusEl.textContent = isFr
          ? filtered.length + " sur " + allMembers.length + " députés affichés. Cliquez sur une ligne pour ouvrir le dossier."
          : "Showing " + filtered.length + " of " + allMembers.length + " sitting MPs. Click any row to open the dossier.";
      }
    }

    if (dossierClose) dossierClose.addEventListener("click", function () { dossierPanel.hidden = true; });
    var controls = [qInput, partySel, provSel, sortSel];
    for (var i = 0; i < controls.length; i += 1) {
      if (controls[i]) { controls[i].addEventListener("input", renderMembers); controls[i].addEventListener("change", renderMembers); }
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        if (qInput) qInput.value = "";
        if (partySel) partySel.value = "";
        if (provSel) provSel.value = "";
        if (sortSel) sortSel.value = "total_desc";
        renderMembers();
      });
    }
    var form = document.getElementById("mp-filter-form");
    if (form) form.addEventListener("submit", function (ev) { ev.preventDefault(); renderMembers(); });

    window.fetch(API_ORIGIN + "/v1/catalog/parliament-dossiers.json", { method: "GET" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) return;
        var sum = data.summary || {};
        nationalMedian = Number(sum.median_mp_spend_cad || 0);
        var setTxt = function (id, txt) { var el = document.getElementById(id); if (el) el.textContent = txt; };
        setTxt("parl-kpi-mps", String(sum.total_mps || "—"));
        setTxt("parl-kpi-spend", sum.total_quarterly_spend_cad ? "$" + (Number(sum.total_quarterly_spend_cad) / 1e6).toFixed(1) + "M" : "—");
        setTxt("parl-kpi-period", sum.expense_period ? sum.expense_period + " CAD total" : "CAD total");
        setTxt("parl-kpi-median", sum.median_mp_spend_cad ? formatCad(sum.median_mp_spend_cad) : "—");
        setTxt("parl-kpi-bills", String(sum.active_bills_count || "—"));
        setTxt("parl-kpi-votes", String(sum.recorded_votes_count || "—"));

        var partySeats = data.party_seats || [];
        var partyPairs = [];
        for (var p = 0; p < partySeats.length; p += 1) {
          partyAvg[partySeats[p].party] = partySeats[p].avg_spend_cad;
          var seatCount = Number(partySeats[p].seats || 0);
          partyPairs.push({
            label: partySeats[p].party,
            value: seatCount,
            display: seatCount + (seatCount === 1 ? " seat" : " seats") + " · avg " + formatCad(partySeats[p].avg_spend_cad),
          });
          if (partySel) {
            var opt = document.createElement("option");
            opt.value = partySeats[p].party;
            opt.textContent = partySeats[p].party + " (" + partySeats[p].seats + ")";
            partySel.appendChild(opt);
          }
        }
        renderSvgBarChart(document.getElementById("parl-party-chart"), partyPairs, 28);

        var provSeats = data.province_seats || [];
        if (provSel) {
          var sortedProvs = provSeats.map(function (x) { return x.province; }).sort();
          for (var pr = 0; pr < sortedProvs.length; pr += 1) {
            var popt = document.createElement("option");
            popt.value = sortedProvs[pr];
            popt.textContent = sortedProvs[pr];
            provSel.appendChild(popt);
          }
        }

        allMembers = Array.isArray(data.members) ? data.members : [];
        langListeners.push(renderMembers);
        renderMembers();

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
              String(vt.subject || "—"),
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
        if (statusEl) statusEl.textContent = "Parliament dossiers endpoint is temporarily unavailable.";
      });
  }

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

    var lmiaRows = [];
    function renderLmia() {
      var q = (qInput ? qInput.value : "").trim().toLowerCase();
      var prov = provSel ? provSel.value : "";
      var strm = streamSel ? streamSel.value : "";
      var filtered = lmiaRows.filter(function (r) {
        if (prov && r.province !== prov) return false;
        if (strm && r.program_stream !== strm) return false;
        if (q) {
          var hay = ((r.employer || "") + " " + (r.occupation || "") + " " + (r.province || "") + " " + (r.program_stream || "")).toLowerCase();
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
          String(r.approved_lmias !== null && r.approved_lmias !== undefined ? r.approved_lmias : "—"),
          String(r.approved_positions !== null && r.approved_positions !== undefined ? r.approved_positions : "—"),
        ];
        for (var c = 0; c < vals.length; c += 1) {
          var td = document.createElement("td");
          td.textContent = vals[c];
          tr.appendChild(td);
        }
        lmiaBody.appendChild(tr);
      }
      if (statusEl) {
        var isFr = currentLang() === "fr";
        statusEl.textContent = isFr
          ? filtered.length + " sur " + lmiaRows.length + " employeurs EIMT affichés."
          : "Showing " + filtered.length + " of " + lmiaRows.length + " top LMIA employer disclosures.";
      }
    }

    var controls = [qInput, provSel, streamSel];
    for (var i = 0; i < controls.length; i += 1) {
      if (controls[i]) { controls[i].addEventListener("input", renderLmia); controls[i].addEventListener("change", renderLmia); }
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        if (qInput) qInput.value = "";
        if (provSel) provSel.value = "";
        if (streamSel) streamSel.value = "";
        renderLmia();
      });
    }
    var form = document.getElementById("lmia-filter-form");
    if (form) form.addEventListener("submit", function (ev) { ev.preventDefault(); renderLmia(); });

    window.fetch(API_ORIGIN + "/v1/catalog/immigration-summary.json", { method: "GET" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) return;
        var ly = data.latest_year || {};
        var setTxt = function (id, txt) { var el = document.getElementById(id); if (el) el.textContent = txt; };
        setTxt("imm-kpi-pr", ly.pr_total ? Number(ly.pr_total).toLocaleString("en-CA") : "—");
        setTxt("imm-kpi-pr-yr", ly.pr_year ? "Year " + ly.pr_year + " (IRCC)" : "IRCC");
        setTxt("imm-kpi-study", ly.study_permits_total ? Number(ly.study_permits_total).toLocaleString("en-CA") : "—");
        setTxt("imm-kpi-study-yr", ly.study_year ? "Year " + ly.study_year + " (IRCC)" : "IRCC");
        setTxt("imm-kpi-work", ly.work_permits_total ? Number(ly.work_permits_total).toLocaleString("en-CA") : "—");
        setTxt("imm-kpi-work-yr", ly.work_year ? "Year " + ly.work_year + " (IRCC)" : "IRCC");
        setTxt("imm-kpi-asylum", ly.asylum_claims_total ? Number(ly.asylum_claims_total).toLocaleString("en-CA") : "—");
        setTxt("imm-kpi-asylum-yr", ly.asylum_year ? "Year " + ly.asylum_year + " (IRCC)" : "IRCC");
        setTxt("imm-kpi-lmia", ly.lmia_approved_positions_sum ? Number(ly.lmia_approved_positions_sum).toLocaleString("en-CA") : "—");
        setTxt("imm-kpi-lmia-sub", ly.lmia_top_employers_count ? ly.lmia_top_employers_count + " top rows" : "ESDC TFWP");

        var series = Array.isArray(data.annual_series) ? data.annual_series : [];
        var trendHost = document.getElementById("imm-trend-chart");
        if (trendHost && series.length >= 2) {
          var chartRows = series.map(function (s) {
            return {
              date: String(s.year),
              pr: s.pr_total,
              study: s.study_permits_total,
              work_imp: s.work_permits_total,
              asylum: s.asylum_claims_total,
            };
          });
          var chartFields = [
            { name: "date", type: "string" },
            { name: "pr", type: "number" },
            { name: "study", type: "number" },
            { name: "work_imp", type: "number" },
            { name: "asylum", type: "number" },
          ];
          renderChart(trendHost.parentElement, trendHost, document.getElementById("imm-trend-h"), chartRows, chartFields, "");
        }

        renderSvgBarChart(
          document.getElementById("imm-countries-chart"),
          (data.top_pr_countries || []).slice(0, 12).map(function (x) {
            return { label: x.label, value: x.total, display: Number(x.total).toLocaleString("en-CA") };
          }),
          30
        );
        renderSvgBarChart(
          document.getElementById("imm-prov-chart"),
          (data.pr_by_province || []).slice(0, 12).map(function (x) {
            return { label: x.label, value: x.total, display: Number(x.total).toLocaleString("en-CA") };
          }),
          30
        );

        var asylumGrid = document.getElementById("imm-asylum-chips");
        if (asylumGrid && Array.isArray(data.asylum_by_office)) {
          clearNode(asylumGrid);
          for (var a = 0; a < data.asylum_by_office.length; a += 1) {
            var item = data.asylum_by_office[a];
            var chip = document.createElement("span");
            chip.className = "portal-chip";
            var b = document.createElement("span");
            b.className = "badge badge-jur";
            b.textContent = Number(item.total || 0).toLocaleString("en-CA");
            var sp = document.createElement("span");
            sp.textContent = " " + item.label;
            chip.appendChild(b);
            chip.appendChild(sp);
            asylumGrid.appendChild(chip);
          }
        }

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
        }
        if (streamSel) {
          Object.keys(streams).sort().forEach(function (sk) {
            var o = document.createElement("option");
            o.value = sk;
            o.textContent = sk;
            streamSel.appendChild(o);
          });
        }
        langListeners.push(renderLmia);
        renderLmia();
      })
      .catch(function () {
        if (statusEl) statusEl.textContent = "Immigration summary endpoint is temporarily unavailable.";
      });
  }

  function hydrateCompareScorecard() {
    var grid = document.getElementById("heatmap-grid");
    var metricSel = document.getElementById("heatmap-metric");
    var tbody = document.getElementById("scorecard-tbody");
    var statusEl = document.getElementById("heatmap-status");
    if (!grid || !tbody) return;

    var jurRows = [];
    var fmtMetric = {
      population: function (v) { return v >= 1e6 ? (v / 1e6).toFixed(2) + "M" : Math.round(v / 1e3) + "k"; },
      csi_overall: function (v) { return Number(v).toFixed(1); },
      pr_per_1k: function (v) { return Number(v).toFixed(1); },
      housing_starts: function (v) { return v >= 1e3 ? (v / 1e3).toFixed(1) + "k" : String(Math.round(v)); },
      avg_rent_2br_cad: function (v) { return "$" + Math.round(v).toLocaleString("en-CA"); },
      mp_seats: function (v) { return String(Math.round(v)); },
      lmia_positions: function (v) { return Number(v).toLocaleString("en-CA"); }
    };

    function paintHeatmap() {
      if (!jurRows.length) return;
      var key = metricSel ? metricSel.value : "population";
      var byCode = {};
      var vals = [];
      for (var i = 0; i < jurRows.length; i += 1) {
        var row = jurRows[i];
        byCode[row.code] = row;
        var v = row[key];
        if (row.code !== "CA" && v !== null && v !== undefined && !isNaN(Number(v))) vals.push(Number(v));
      }
      vals.sort(function (a, b) { return a - b; });
      var minV = vals.length ? vals[0] : 0;
      var maxV = vals.length ? vals[vals.length - 1] : 1;
      var span = maxV - minV || 1;
      var tiles = grid.querySelectorAll("[data-heat-jur]");
      for (var t = 0; t < tiles.length; t += 1) {
        var tile = tiles[t];
        var code = tile.getAttribute("data-heat-jur");
        var rec = byCode[code];
        for (var h = 1; h <= 5; h += 1) tile.classList.remove("heat-" + h);
        var valSpan = tile.querySelector(".heat-val");
        if (!rec || rec[key] === null || rec[key] === undefined || isNaN(Number(rec[key]))) {
          if (valSpan) valSpan.textContent = "—";
          continue;
        }
        var num = Number(rec[key]);
        if (valSpan) valSpan.textContent = (fmtMetric[key] ? fmtMetric[key](num) : String(num));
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
        statusEl.textContent = "Showing " + optLabel + " across Canada + 13 provinces/territories.";
      }
    }

    if (metricSel) metricSel.addEventListener("change", paintHeatmap);

    window.fetch(API_ORIGIN + "/v1/catalog/provincial-scorecard.json", { method: "GET" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data || !Array.isArray(data.jurisdictions)) return;
        jurRows = data.jurisdictions;
        clearNode(tbody);
        for (var i = 0; i < jurRows.length; i += 1) {
          var j = jurRows[i];
          var tr = document.createElement("tr");
          var tdJur = document.createElement("td");
          var a = document.createElement("a");
          a.href = "/jurisdictions/" + String(j.code || "").toLowerCase() + "/";
          a.textContent = j.code + " — " + (currentLang() === "fr" ? (j.name_fr || j.name_en) : j.name_en);
          tdJur.appendChild(a);
          tr.appendChild(tdJur);
          var popStr = j.population ? Number(j.population).toLocaleString("en-CA") + (j.pop_yoy_pct !== null && j.pop_yoy_pct !== undefined ? " (" + (j.pop_yoy_pct >= 0 ? "+" : "") + j.pop_yoy_pct + "%)" : "") : "—";
          var vals = [
            popStr,
            j.csi_overall !== null && j.csi_overall !== undefined ? String(j.csi_overall) : "—",
            j.housing_starts !== null && j.housing_starts !== undefined ? Number(j.housing_starts).toLocaleString("en-CA") : "—",
            j.avg_rent_2br_cad !== null && j.avg_rent_2br_cad !== undefined ? "$" + Number(j.avg_rent_2br_cad).toLocaleString("en-CA") : "—",
            j.pr_per_1k !== null && j.pr_per_1k !== undefined ? String(j.pr_per_1k) : "—",
            String(j.lmia_positions || 0),
            String(j.mp_seats || 0),
          ];
          for (var c = 0; c < vals.length; c += 1) {
            var td = document.createElement("td");
            td.textContent = vals[c];
            tr.appendChild(td);
          }
          tbody.appendChild(tr);
        }
        paintHeatmap();
      })
      .catch(function () {
        if (statusEl) statusEl.textContent = "Provincial scorecard endpoint is temporarily unavailable.";
      });
  }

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

    function renderDeleted() {
      var q = (qInput ? qInput.value : "").trim().toLowerCase();
      var ds = dsSel ? dsSel.value : "";
      var filtered = allDeleted.filter(function (r) {
        if (ds && r.dataset_id !== ds) return false;
        if (q) {
          var hay = ((r.dataset_id || "") + " " + (r.label || "") + " " + (r.detail || "")).toLowerCase();
          if (hay.indexOf(q) === -1) return false;
        }
        return true;
      });
      clearNode(delBody);
      if (!filtered.length) {
        var trE = document.createElement("tr");
        var tdE = document.createElement("td");
        tdE.colSpan = 5;
        tdE.className = "hint-line";
        tdE.textContent = allDeleted.length
          ? "No archived records match the current filter."
          : "Baseline initialized — zero upstream records have been removed since tracking began. Any record removed from a monitored dataset in future sync runs will be preserved here automatically.";
        trE.appendChild(tdE);
        delBody.appendChild(trE);
      } else {
        for (var i = 0; i < filtered.length; i += 1) {
          var rec = filtered[i];
          var tr = document.createElement("tr");
          var vals = [rec.dataset_id || "—", rec.label || "—", rec.detail || "—", (rec.last_seen_at || "—").slice(0, 10), (rec.detected_at || "—").slice(0, 10)];
          for (var c = 0; c < vals.length; c += 1) {
            var td = document.createElement("td");
            td.textContent = vals[c];
            tr.appendChild(td);
          }
          delBody.appendChild(tr);
        }
      }
      if (delStatus) delStatus.textContent = "Showing " + filtered.length + " of " + allDeleted.length + " archived removed record(s).";
    }

    var ctrls = [qInput, dsSel];
    for (var k = 0; k < ctrls.length; k += 1) {
      if (ctrls[k]) { ctrls[k].addEventListener("input", renderDeleted); ctrls[k].addEventListener("change", renderDeleted); }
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

    Promise.all([
      window.fetch(API_ORIGIN + "/v1/catalog/change-history.json").then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }),
      window.fetch(API_ORIGIN + "/v1/catalog/deleted-records.json").then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }),
    ]).then(function (pair) {
      var hist = pair[0];
      var del = pair[1];
      var setTxt = function (id, txt) { var el = document.getElementById(id); if (el) el.textContent = txt; };
      if (hist && hist.summary) {
        setTxt("chg-kpi-datasets", String(hist.summary.monitored_datasets || 0));
        setTxt("chg-kpi-rows", Number(hist.summary.fingerprinted_rows || 0).toLocaleString("en-CA"));
        setTxt("chg-kpi-added", String(hist.summary.added_this_run || 0));
        setTxt("chg-kpi-modified", String(hist.summary.modified_this_run || 0));
        setTxt("chg-kpi-deleted", String(hist.summary.total_archived_deleted || 0));
      }
      if (hist && Array.isArray(hist.monitored)) {
        clearNode(monBody);
        for (var i = 0; i < hist.monitored.length; i += 1) {
          var m = hist.monitored[i];
          var tr = document.createElement("tr");
          var vals = [
            m.dataset_id,
            Array.isArray(m.key_fields) ? m.key_fields.join(", ") : "—",
            String(m.rows || 0),
            String(m.added || 0),
            String(m.modified || 0),
            String(m.removed || 0),
            (m.checked_at || "—").slice(0, 19).replace("T", " "),
          ];
          for (var c = 0; c < vals.length; c += 1) {
            var td = document.createElement("td");
            td.textContent = vals[c];
            tr.appendChild(td);
          }
          monBody.appendChild(tr);
          if (dsSel) {
            var o = document.createElement("option");
            o.value = m.dataset_id;
            o.textContent = m.dataset_id;
            dsSel.appendChild(o);
          }
        }
      }
      if (runsBody && hist && Array.isArray(hist.runs)) {
        clearNode(runsBody);
        for (var ri = 0; ri < hist.runs.length; ri += 1) {
          var rn = hist.runs[ri];
          var rtr = document.createElement("tr");
          var rvals = [(rn.run_at || "—").slice(0, 19).replace("T", " "), String(rn.monitored_datasets || 0), String(rn.fingerprinted_rows || 0), String(rn.added || 0), String(rn.modified || 0), String(rn.removed || 0)];
          for (var rc = 0; rc < rvals.length; rc += 1) {
            var rtd = document.createElement("td");
            rtd.textContent = rvals[rc];
            rtr.appendChild(rtd);
          }
          runsBody.appendChild(rtr);
        }
      }
      allDeleted = del && Array.isArray(del.records) ? del.records : [];
      renderDeleted();
    });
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
      var slice = d.records.slice().sort(function (a, b) {
        return String(b.published || "").localeCompare(String(a.published || ""));
      }).slice(0, 8);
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

    window.fetch(API_ORIGIN + "/v1/catalog/audit-flags.json", { method: "GET" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d) return;
        var sumEl = document.getElementById("ins-audit-summary");
        var s = d.summary || {};
        if (sumEl) {
          sumEl.textContent =
            "Detected " + (s.changes_detected || 0) + " dataset changes, " +
            (s.mp_spending_outliers || 0) + " MP spending outliers (>2x median), " +
            (s.high_gov_charities || 0) + " top government-funded charities, and " +
            (s.freshness_flags || 0) + " freshness checks.";
        }
        var outList = document.getElementById("ins-audit-outliers");
        if (outList) {
          clearNode(outList);
          var outs = Array.isArray(d.mp_outliers) ? d.mp_outliers.slice(0, 8) : [];
          if (!outs.length) {
            var emptyO = document.createElement("li");
            emptyO.textContent = "No sitting MPs exceeded 2x the national median in the latest quarter.";
            outList.appendChild(emptyO);
          } else {
            for (var i = 0; i < outs.length; i += 1) {
              var o = outs[i];
              var li = document.createElement("li");
              var a = document.createElement("a");
              a.href = "/parliament/?q=" + encodeURIComponent(o.constituency || o.name || "");
              a.textContent = o.name + " (" + o.constituency + ")";
              li.appendChild(a);
              li.appendChild(document.createTextNode(" — " + formatCad(o.total_cad) + " (+" + o.vs_median_pct + "% vs. median)"));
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
            cli.textContent = "BN " + ch.bn + " — " + formatCad(ch.total_gov_cad) + " gov (" + ch.gov_share_pct + "% of " + formatCad(ch.total_rev_cad) + " rev)";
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
      })
      .catch(function () { /* ignore offline */ });

    window.fetch(API_ORIGIN + "/v1/catalog/provincial-scorecard.json", { method: "GET" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || !Array.isArray(d.jurisdictions)) return;
        var ca = null;
        for (var i = 0; i < d.jurisdictions.length; i += 1) {
          if (d.jurisdictions[i].code === "CA") { ca = d.jurisdictions[i]; break; }
        }
        var setTxt = function (id, txt) { var el = document.getElementById(id); if (el) el.textContent = txt; };
        if (ca) {
          if (ca.population) setTxt("ins-pop", Number(ca.population).toLocaleString("en-CA"));
          if (ca.pop_date) setTxt("ins-pop-d", "As of " + ca.pop_date + (ca.pop_yoy_pct !== null ? " (" + (ca.pop_yoy_pct >= 0 ? "+" : "") + ca.pop_yoy_pct + "% YoY)" : ""));
          if (ca.csi_overall !== null && ca.csi_overall !== undefined) setTxt("ins-csi", String(ca.csi_overall));
          if (ca.csi_year) setTxt("ins-csi-d", "Year " + ca.csi_year + " (StatCan)");
          if (ca.housing_starts !== null && ca.housing_starts !== undefined) setTxt("ins-hs", Number(ca.housing_starts).toLocaleString("en-CA"));
          if (ca.housing_starts_date) setTxt("ins-hs-d", "As of " + ca.housing_starts_date + " SAAR");
          if (ca.nhpi_index !== null && ca.nhpi_index !== undefined) setTxt("ins-nhpi", String(ca.nhpi_index));
          if (ca.nhpi_date) setTxt("ins-nhpi-d", "As of " + ca.nhpi_date + " (2016-12=100)");
        }
        var rentCities = Array.isArray(d.top_rent_cities) ? d.top_rent_cities.slice(0, 12) : [];
        renderSvgBarChart(
          document.getElementById("ins-rent-chart"),
          rentCities.map(function (c) {
            return { label: shortenCityLabel(c.city), value: Number(c.rent_cad || 0), display: "$" + Number(c.rent_cad || 0).toLocaleString("en-CA") + "/mo" };
          }),
          30
        );
      })
      .catch(function () { /* ignore offline */ });
  }

  function hydrateShardsDirectory() {
    var tbody = document.getElementById("shards-tbody");
    var sumEl = document.getElementById("shards-summary");
    if (!tbody) return;
    fetchShardsIndex().then(function (data) {
      if (!data || !Array.isArray(data.datasets)) return;
      var s = data.summary || {};
      if (sumEl) {
        sumEl.textContent =
          (s.sharded_datasets || 0) + " sharded datasets · " +
          (s.total_shards || 0) + " total partitions (" +
          (s.immutable_shards || 0) + " immutable closed years).";
      }
      clearNode(tbody);
      for (var i = 0; i < data.datasets.length; i += 1) {
        var ds = data.datasets[i];
        var list = Array.isArray(ds.shards) ? ds.shards : [];
        for (var j = 0; j < list.length; j += 1) {
          var sh = list[j];
          var tr = document.createElement("tr");
          var tdDs = document.createElement("td");
          var aDs = document.createElement("a");
          aDs.href = "/explore/?dataset=" + ds.dataset_id;
          aDs.textContent = ds.dataset_id;
          tdDs.appendChild(aDs);
          var tdP = document.createElement("td");
          tdP.textContent = sh.partition;
          var tdR = document.createElement("td");
          tdR.textContent = String(sh.record_count || 0);
          var tdC = document.createElement("td");
          var badge = document.createElement("span");
          badge.className = sh.immutable ? "badge badge-live" : "badge badge-tier";
          badge.textContent = sh.immutable ? "immutable (1y)" : "mutable (5m)";
          tdC.appendChild(badge);
          var tdDl = document.createElement("td");
          var aj = document.createElement("a");
          aj.href = sh.json_url;
          aj.rel = "noopener noreferrer";
          aj.textContent = "JSON";
          var ac = document.createElement("a");
          ac.href = sh.csv_url;
          ac.rel = "noopener noreferrer";
          ac.textContent = "CSV";
          tdDl.appendChild(aj);
          tdDl.appendChild(document.createTextNode(" · "));
          tdDl.appendChild(ac);
          tr.appendChild(tdDs);
          tr.appendChild(tdP);
          tr.appendChild(tdR);
          tr.appendChild(tdC);
          tr.appendChild(tdDl);
          tbody.appendChild(tr);
        }
      }
    });
  }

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
