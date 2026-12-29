import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..", "..");
const GOVDATA_JS_PATH = path.join(REPO_ROOT, "site", "assets", "js", "govdata.js");
const govdataSource = fs.readFileSync(GOVDATA_JS_PATH, "utf8");

function loadPureHelpers() {
  const sandbox = {
    URL,
    Math,
    Number,
    String,
    Array,
    Object,
    RegExp,
    isFinite,
    console,
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(govdataSource, sandbox, { filename: "govdata.js" });
  return sandbox.__EYEEH_GOVDATA_PURE__;
}

const PURE = loadPureHelpers();

describe("govdata.js pure helper exports", () => {
  it("exposes all pure helpers on globalThis.__EYEEH_GOVDATA_PURE__", () => {
    assert.ok(PURE && typeof PURE === "object");
    const expected = [
      "safeHttpsUrl",
      "safeInternalPath",
      "isValidDatasetId",
      "isValidJurCode",
      "foldText",
      "csvCell",
      "formatCadForLang",
      "formatNumberForLang",
      "formatFixedForLang",
      "sortRecordsByDate",
      "shortenCityLabel",
      "selectChartPlan",
    ];
    for (const name of expected) {
      assert.equal(typeof PURE[name], "function", `missing pure export ${name}`);
    }
  });
});

describe("URL & identifier security validators (G5)", () => {
  it("safeHttpsUrl rejects unsafe schemes, credentials, non-strings, and wrong origins", () => {
    assert.equal(PURE.safeHttpsUrl("javascript:alert(1)"), "");
    assert.equal(PURE.safeHttpsUrl("JAVASCRIPT:alert(1)"), "");
    assert.equal(PURE.safeHttpsUrl("data:text/html,<svg onload=alert(1)>"), "");
    assert.equal(PURE.safeHttpsUrl("vbscript:msgbox(1)"), "");
    assert.equal(PURE.safeHttpsUrl("http://open.canada.ca/en"), "");
    assert.equal(PURE.safeHttpsUrl("//govdata-api.eyeeh.ca/v1/catalog/index.json"), "");
    assert.equal(PURE.safeHttpsUrl("https://user:pass@open.canada.ca/en"), "");
    assert.equal(PURE.safeHttpsUrl("https://evil.example/v1/x.json", "https://govdata-api.eyeeh.ca"), "");
    assert.equal(PURE.safeHttpsUrl(""), "");
    assert.equal(PURE.safeHttpsUrl(null), "");
    assert.equal(PURE.safeHttpsUrl(12345), "");
  });

  it("safeHttpsUrl allows valid HTTPS URLs and matching origins", () => {
    assert.equal(
      PURE.safeHttpsUrl("https://govdata-api.eyeeh.ca/v1/datasets/ab-grant-payments/shards/2025-2026.json", "https://govdata-api.eyeeh.ca"),
      "https://govdata-api.eyeeh.ca/v1/datasets/ab-grant-payments/shards/2025-2026.json"
    );
    assert.equal(PURE.safeHttpsUrl("  https://open.canada.ca/en  "), "https://open.canada.ca/en");
  });

  it("safeInternalPath rejects protocol-relative, tab-stripping, backslash, external, and control-char paths", () => {
    assert.equal(PURE.safeInternalPath("//evil.example/phish"), null);
    assert.equal(PURE.safeInternalPath("/\\evil.example/phish"), null);
    assert.equal(PURE.safeInternalPath("/\t/evil.example/phish"), null);
    assert.equal(PURE.safeInternalPath("/\t\\evil.example/phish"), null);
    assert.equal(PURE.safeInternalPath("/\x1f/evil.example/phish"), null);
    assert.equal(PURE.safeInternalPath("javascript:alert(1)"), null);
    assert.equal(PURE.safeInternalPath("https://evil.example/"), null);
    assert.equal(PURE.safeInternalPath("http://evil.example/"), null);
    assert.equal(PURE.safeInternalPath("/explore/\r\nSet-Cookie: a=1"), null);
    assert.equal(PURE.safeInternalPath("/explore/\0bad"), null);
    assert.equal(PURE.safeInternalPath(""), null);
    assert.equal(PURE.safeInternalPath(null), null);
  });

  it("safeInternalPath allows safe site-relative paths including query and hash", () => {
    assert.equal(PURE.safeInternalPath("/explore/?dataset=foo#sec"), "/explore/?dataset=foo#sec");
    assert.equal(PURE.safeInternalPath("/explore/?dataset=ca-parl-bills"), "/explore/?dataset=ca-parl-bills");
    assert.equal(PURE.safeInternalPath("/parliament/?q=Ottawa"), "/parliament/?q=Ottawa");
    assert.equal(PURE.safeInternalPath("/"), "/");
  });

  it("isValidDatasetId and isValidJurCode reject injection payloads", () => {
    assert.equal(PURE.isValidDatasetId("ca-boc-valet-rates"), true);
    assert.equal(PURE.isValidDatasetId("ab-grant-payments"), true);
    assert.equal(PURE.isValidDatasetId('a"][onclick=x'), false);
    assert.equal(PURE.isValidDatasetId("../secrets"), false);
    assert.equal(PURE.isValidDatasetId("UPPERCASE"), false);
    assert.equal(PURE.isValidDatasetId(""), false);

    assert.equal(PURE.isValidJurCode("ca"), true);
    assert.equal(PURE.isValidJurCode("QC"), true);
    assert.equal(PURE.isValidJurCode("../on"), false);
    assert.equal(PURE.isValidJurCode("canada"), false);
    assert.equal(PURE.isValidJurCode("12"), false);
  });
});

describe("Bilingual text folding & formatting helpers (G6)", () => {
  it("foldText strips French diacritics and lowercases", () => {
    assert.equal(PURE.foldText("Montréal"), "montreal");
    assert.equal(PURE.foldText("Québec"), "quebec");
    assert.equal(PURE.foldText("Bloc Québécois"), "bloc quebecois");
    assert.equal(PURE.foldText("Île-du-Prince-Édouard"), "ile-du-prince-edouard");
    assert.equal(PURE.foldText(null), "");
  });

  it("formatCadForLang formats EN and FR currency including negatives and nulls", () => {
    assert.equal(PURE.formatCadForLang(1250, "en"), "$1,250");
    assert.equal(PURE.formatCadForLang(-500, "en"), "-$500");
    assert.equal(PURE.formatCadForLang(0, "en"), "$0");
    assert.equal(PURE.formatCadForLang(null, "en"), "—");
    assert.equal(PURE.formatCadForLang(Number.NaN, "en"), "—");

    const frPos = PURE.formatCadForLang(1250, "fr");
    assert.ok(frPos.endsWith(" $"), `expected FR CAD suffix in ${frPos}`);
    assert.ok(frPos.includes("1") && frPos.includes("250"));
    const frNeg = PURE.formatCadForLang(-500, "fr");
    assert.ok(frNeg.startsWith("-") && frNeg.endsWith(" $"), `unexpected FR negative CAD: ${frNeg}`);
    assert.equal(PURE.formatCadForLang(undefined, "fr"), "—");
  });

  it("formatNumberForLang and formatFixedForLang handle EN/FR decimals and empty/NaN values", () => {
    assert.equal(PURE.formatNumberForLang(42000, "en"), "42,000");
    const frNum = PURE.formatNumberForLang(42000, "fr");
    assert.ok(frNum.includes("42") && frNum.includes("000"));
    assert.equal(PURE.formatNumberForLang("", "en"), "—");
    assert.equal(PURE.formatNumberForLang(null, "fr"), "—");
    assert.equal(PURE.formatNumberForLang(Number.POSITIVE_INFINITY, "en"), "—");

    assert.equal(PURE.formatFixedForLang(2.75, 2, "en"), "2.75");
    assert.equal(PURE.formatFixedForLang(2.75, 2, "fr"), "2,75");
    assert.equal(PURE.formatFixedForLang(1.3642, 4, "fr"), "1,3642");
    assert.equal(PURE.formatFixedForLang(null, 2, "en"), "—");
    assert.equal(PURE.formatFixedForLang(Number.NaN, 1, "fr"), "—");
  });

  it("shortenCityLabel abbreviates provincial suffixes and Ottawa-Gatineau parts", () => {
    assert.equal(PURE.shortenCityLabel("Vancouver, British Columbia"), "Vancouver, BC");
    assert.equal(PURE.shortenCityLabel("Montréal, Québec"), "Montréal, QC");
    assert.equal(PURE.shortenCityLabel("Yellowknife, Northwest Territories"), "Yellowknife, NT");
    assert.equal(PURE.shortenCityLabel("Ottawa-Gatineau, Ontario part, Ontario/Quebec"), "Ottawa-Gatineau, ON");
    assert.equal(PURE.shortenCityLabel("Ottawa-Gatineau, Quebec part, Ontario/Quebec"), "Ottawa-Gatineau, QC");
  });
});

describe("CSV export hardening (CWE-1236 & RFC 4180)", () => {
  it("neutralizes formula prefixes while preserving plain negative numbers", () => {
    assert.equal(PURE.csvCell("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0");
    assert.equal(PURE.csvCell("+1+1"), "'+1+1");
    assert.equal(PURE.csvCell('-HYPERLINK("https://evil.example")'), "\"'-HYPERLINK(\"\"https://evil.example\"\")\"");
    assert.equal(PURE.csvCell("@SUM(1+1)"), "'@SUM(1+1)");
    assert.equal(PURE.csvCell("  =SUM(A1:A5)"), "'  =SUM(A1:A5)");
    assert.equal(PURE.csvCell("\t=1+1"), "'\t=1+1");
    assert.equal(PURE.csvCell("\r=1+1"), "\"'\r=1+1\"");

    // Plain numbers (including negative decimals) stay raw for Excel/DuckDB
    assert.equal(PURE.csvCell(-123.45), "-123.45");
    assert.equal(PURE.csvCell("-123.45"), "-123.45");
    assert.equal(PURE.csvCell(0), "0");
    assert.equal(PURE.csvCell(Number.NaN), "");
    assert.equal(PURE.csvCell(null), "");
  });

  it("quotes commas, double quotes, CR, and LF per RFC 4180", () => {
    assert.equal(PURE.csvCell("Toronto, ON"), '"Toronto, ON"');
    assert.equal(PURE.csvCell('Quote "inside"'), '"Quote ""inside"""');
    assert.equal(PURE.csvCell("line1\rline2"), '"line1\rline2"');
    assert.equal(PURE.csvCell("line1\nline2"), '"line1\nline2"');
  });
});

describe("Date sorting & chart selection plans", () => {
  it("sortRecordsByDate sorts descending dates ascending without mutating input", () => {
    const input = [
      { date: "2026-12-01", v: 3 },
      { date: "2024-01-01", v: 1 },
      { date: "2025-06-15", v: 2 },
    ];
    const sorted = PURE.sortRecordsByDate(input, "date");
    assert.deepEqual(sorted.map((r) => r.date), ["2024-01-01", "2025-06-15", "2026-12-01"]);
    assert.equal(input[0].date, "2026-12-01");
    assert.deepEqual(PURE.sortRecordsByDate(input, "__idx"), input);
  });

  it("selectChartPlan filters descending StatCan panel data to chronological Canada trend", () => {
    const fields = [
      { name: "ref_date", type: "string" },
      { name: "geo", type: "string" },
      { name: "value", type: "number" },
    ];
    const records = [
      { ref_date: "2026-10-01", geo: "Canada", value: 41859936 },
      { ref_date: "2026-10-01", geo: "Ontario", value: 16283081 },
      { ref_date: "2025-10-01", geo: "Canada", value: 41720000 },
      { ref_date: "2025-10-01", geo: "Ontario", value: 16250000 },
      { ref_date: "2024-10-01", geo: "Canada", value: 41200000 },
      { ref_date: "2024-10-01", geo: "Ontario", value: 16000000 },
    ];
    const plan = PURE.selectChartPlan(records, fields, "");
    assert.equal(plan.mode, "timeseries");
    assert.equal(plan.note, "Canada");
    assert.deepEqual(plan.records.map((r) => r.ref_date), ["2024-10-01", "2025-10-01", "2026-10-01"]);
    assert.ok(plan.records.every((r) => r.geo === "Canada"));
  });

  it("selectChartPlan switches multi-location non-Canada panel data (AQHI) to latest_bar", () => {
    const fields = [
      { name: "location_name_en", type: "string" },
      { name: "observation_datetime", type: "string" },
      { name: "aqhi", type: "number" },
    ];
    const records = [
      { location_name_en: "Toronto", observation_datetime: "2026-12-25T16:00:00Z", aqhi: 3.2 },
      { location_name_en: "Montreal", observation_datetime: "2026-12-25T16:00:00Z", aqhi: 2.8 },
      { location_name_en: "Vancouver", observation_datetime: "2026-12-25T16:00:00Z", aqhi: 1.9 },
      { location_name_en: "Toronto", observation_datetime: "2026-12-25T15:00:00Z", aqhi: 3.0 },
      { location_name_en: "Montreal", observation_datetime: "2026-12-25T15:00:00Z", aqhi: 2.5 },
    ];
    const plan = PURE.selectChartPlan(records, fields, "");
    assert.equal(plan.mode, "latest_bar");
    assert.equal(plan.latestDate, "2026-12-25T16:00:00Z");
    assert.equal(plan.pairs[0].label, "Toronto");
    assert.equal(plan.pairs.length, 3);
  });

  it("selectChartPlan excludes vote_number counter column and handles forced & empty states", () => {
    const voteFields = [
      { name: "date", type: "string" },
      { name: "vote_number", type: "number" },
      { name: "yeas", type: "number" },
      { name: "nays", type: "number" },
    ];
    const voteRows = [
      { date: "2026-12-08", vote_number: 250, yeas: 168, nays: 151 },
      { date: "2025-05-29", vote_number: 1, yeas: 337, nays: 0 },
    ];
    const planVotes = PURE.selectChartPlan(voteRows, voteFields, "");
    assert.equal(planVotes.mode, "timeseries");
    assert.deepEqual(Array.from(planVotes.numFields), ["yeas", "nays"]);
    assert.equal(planVotes.records[0].date, "2025-05-29");

    // Forced numeric column without a date column uses __idx
    const noDateFields = [
      { name: "entity", type: "string" },
      { name: "amount", type: "number" },
    ];
    const noDateRows = [
      { entity: "A", amount: 10 },
      { entity: "B", amount: 25 },
    ];
    const forcedNum = PURE.selectChartPlan(noDateRows, noDateFields, "amount");
    assert.equal(forcedNum.mode, "timeseries");
    assert.equal(forcedNum.dateField, "__idx");

    const forcedCat = PURE.selectChartPlan(noDateRows, noDateFields, "entity");
    assert.equal(forcedCat.mode, "category_bar");
    assert.equal(forcedCat.catField, "entity");

    assert.equal(PURE.selectChartPlan([], voteFields, "").mode, "none");
  });
});

describe("Static Zero-XSS source guard on site/assets/js/govdata.js (G5)", () => {
  it("contains zero forbidden DOM or code-execution sinks", () => {
    const forbiddenLiterals = [
      "innerHTML",
      "outerHTML",
      "insertAdjacentHTML",
      "document.write",
      "document.writeln",
      "DOMParser",
      "createContextualFragment",
    ];
    for (const sink of forbiddenLiterals) {
      assert.equal(govdataSource.includes(sink), false, `Forbidden sink ${sink} found in govdata.js`);
    }
    assert.equal(/\beval\s*\(/.test(govdataSource), false, "Forbidden eval() found in govdata.js");
    assert.equal(/\bnew\s+Function\b/.test(govdataSource), false, "Forbidden new Function found in govdata.js");
    assert.equal(/setAttribute(?:NS)?\s*\([^)]*["'](?:on[a-z]+|style)["']/i.test(govdataSource), false, "Forbidden setAttribute on*/style found in govdata.js");
  });
});
