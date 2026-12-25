/**
 * Lets the JAGS Combat Viewer read this spreadsheet and add ship designs to its Ships tab.
 * It can only reach the spreadsheet it is added to, and it only changes rows that the viewer made.
 *
 * To set it up, once, by the owner of the spreadsheet:
 *  1. In the spreadsheet choose Extensions > Apps Script. Replace what is there with all of this text and save.
 *  2. Choose Deploy > New deployment. Click the gear next to "Select type" and choose Web app.
 *  3. Set "Execute as" to Me and "Who has access" to Anyone. Click Deploy and allow access when Google asks.
 *  4. Copy the web app URL, which ends in /exec, and give it to your group. Each person pastes it into the viewer once.
 * Anyone who has that URL can read this spreadsheet and add designs, so share it like a password.
 *
 * @OnlyCurrentDoc
 */
var MARK = /Designed in the viewer( from .*)?\.$/;
var FIRST = 3;                                  // the first ship's row; column names are in the row above

function doGet() { return answer(read); }

function doPost(e) {
  return answer(function () {
    var q = JSON.parse(e.postData.contents), lock = LockService.getScriptLock();
    lock.waitLock(20000);                       // two people saving at once take turns
    try {
      if (q.action === "save") save(String(q.name), q.values, q.replace === true);
      else if (q.action === "delete") remove(String(q.name));
      else if (q.action !== "read") throw new Error("The spreadsheet's script does not know that request. It may need updating.");
      SpreadsheetApp.flush();
      return read();
    } finally { lock.releaseLock(); }
  });
}

function answer(work) {
  var out;
  try { out = work(); } catch (err) { out = { error: String(err.message || err) }; }
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

function read() {
  var book = SpreadsheetApp.getActiveSpreadsheet(), tabs = {};
  book.getSheets().forEach(function (s) { tabs[s.getName()] = s.getDataRange().getValues(); });
  return { url: book.getUrl(), tabs: tabs };
}

function ships() { return SpreadsheetApp.getActiveSpreadsheet().getSheetByName("Ships"); }

/* {column name: number}, with a repeated name numbered Qty, Qty#2, Qty#3 */
function columns(sheet) {
  var seen = {}, out = {};
  sheet.getRange(FIRST - 1, 1, 1, sheet.getLastColumn()).getValues()[0].forEach(function (v, i) {
    var h = String(v).trim(); if (!h) return;
    seen[h] = (seen[h] || 0) + 1; out[seen[h] > 1 ? h + "#" + seen[h] : h] = i + 1;
  });
  return out;
}

function names(sheet) {
  return sheet.getRange(FIRST, 1, Math.max(1, sheet.getMaxRows() - FIRST + 1), 1).getValues().map(function (r) { return String(r[0]).trim(); });
}

function mine(sheet, cols, row) {
  if (!MARK.test(String(sheet.getRange(row, cols.Notes).getValue()))) throw new Error("That ship was not made in the viewer, so the viewer leaves it alone. Change it in the spreadsheet.");
}

function save(name, values, replace) {
  if (!name.trim()) throw new Error("The ship needs a name.");
  for (var k in values) if (/^[=+]/.test(String(values[k]))) throw new Error("A ship's text cannot start with = or +.");
  var sheet = ships(), cols = columns(sheet), list = names(sheet), at = list.indexOf(name);
  if (at >= 0 && !replace) throw new Error('The shared list already has a ship called "' + name + '". Get the latest ships, or pick another name.');
  if (!MARK.test(String(values.Notes))) throw new Error("Only designs from the viewer can be saved.");
  if (at < 0) at = list.indexOf("");
  if (at < 0) { sheet.appendRow([" "]); at = list.length; }
  var row = at + FIRST; if (list[at]) mine(sheet, cols, row);
  var model = sheet.getRange(FIRST, 1, 1, sheet.getLastColumn()).getFormulas()[0];
  var have = sheet.getRange(row, 1, 1, sheet.getLastColumn()).getFormulas()[0];
  model.forEach(function (f, i) { if (f && !have[i]) sheet.getRange(FIRST, i + 1).copyTo(sheet.getRange(row, i + 1)); });
  values.Ship = name;
  for (var h in values) if (cols[h] && !model[cols[h] - 1]) sheet.getRange(row, cols[h]).setValue(values[h] === null ? "" : values[h]);
}

function remove(name) {
  var sheet = ships(), cols = columns(sheet), at = names(sheet).indexOf(name);
  if (at < 0) return;
  mine(sheet, cols, at + FIRST);
  sheet.getRange(at + FIRST, 1, 1, sheet.getLastColumn()).getFormulas()[0].forEach(function (f, i) { if (!f) sheet.getRange(at + FIRST, i + 1).clearContent(); });
}
