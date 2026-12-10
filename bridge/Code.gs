/**
 * جسر صور: يقرأ مجلد درايف خاص ويعرضه للموقع بمفتاح سري.
 * النشر: Deploy > New deployment > Web app
 *   Execute as: Me
 *   Who has access: Anyone
 */
var TOKEN = "PUT-YOUR-LONG-RANDOM-SECRET-HERE";

function doGet(e) {
  var p = (e && e.parameter) ? e.parameter : {};
  if (p.token !== TOKEN) return json({ok: false, error: 'forbidden'});
  var action = p.action || 'list';
  var folderId = p.folder || '';
  try {
    if (action === 'list') {
      if (!folderId) return json({ok: false, error: 'no_folder'});
      var out = [];
      collect(DriveApp.getFolderById(folderId), out, 0);
      return json({ok: true, files: out});
    }
    if (action === 'get') {
      if (!p.id) return json({ok: false, error: 'no_id'});
      var f = DriveApp.getFileById(p.id);
      var bytes = f.getBlob().getBytes();
      return json({ok: true, name: f.getName(), size: bytes.length,
                   data: Utilities.base64Encode(bytes)});
    }
    return json({ok: false, error: 'bad_action'});
  } catch (err) {
    return json({ok: false, error: String(err)});
  }
}

function collect(folder, out, depth) {
  if (depth > 2) return;
  var files = folder.getFiles();
  while (files.hasNext()) {
    var f = files.next();
    var name = f.getName();
    if (/\.(jpe?g|png|webp|bmp|tiff?)$/i.test(name)) {
      out.push({id: f.getId(), name: name, size: f.getSize()});
    }
  }
  var subs = folder.getFolders();
  while (subs.hasNext()) collect(subs.next(), out, depth + 1);
}

function json(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
