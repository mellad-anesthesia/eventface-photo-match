/**
 * جسر صور: يقرأ مجلد درايف خاص ويعرضه للموقع بمفتاح سري.
 * النشر: Deploy > New deployment > Web app
 *   Execute as: Me
 *   Who has access: Anyone
 */
var TOKEN = "PUT-YOUR-LONG-RANDOM-SECRET-HERE";

// مجلد واحد فقط يُقرأ منه. أي طلب لملف خارج هذا المجلد (أو مجلداته الفرعية) يُرفض.
var READ_FOLDER = "PUT-YOUR-DRIVE-FOLDER-ID";
// الرفع مسموح لهذا المجلد فقط، زائد جذر درايف لملف كلمة السر.
var WRITE_ROOTS = ["PUT-YOUR-DRIVE-FOLDER-ID", "root"];

// هل الملف داخل مجلد مسموح؟ نصعد في الآباء حتى نلقى أحد الجذور.
function underRoot_(file, roots) {
  var node = file;
  for (var guard = 0; guard < 12; guard++) {
    var parents = node.getParents();
    if (!parents.hasNext()) return false;
    node = parents.next();
    var id = node.getId();
    for (var i = 0; i < roots.length; i++) {
      if (id === roots[i]) return true;
      if (roots[i] === 'root' && id === DriveApp.getRootFolder().getId()) return true;
    }
  }
  return false;
}

function allowedFile_(id, roots) {
  var f = DriveApp.getFileById(id);
  if (!underRoot_(f, roots)) throw new Error('outside_folder');
  return f;
}

function doGet(e) {
  var p = (e && e.parameter) ? e.parameter : {};
  if (p.token !== TOKEN) return json({ok: false, error: 'forbidden'});
  var action = p.action || 'list';
  var folderId = p.folder || '';
  try {
    if (action === 'list') {
      if (!folderId) return json({ok: false, error: 'no_folder'});
      if (folderId !== READ_FOLDER) return json({ok: false, error: 'outside_folder'});
      var out = [];
      collect(DriveApp.getFolderById(folderId), out, 0);
      return json({ok: true, files: out});
    }
    if (action === 'trash') {
      if (!p.id) return json({ok: false, error: 'no_id'});
      allowedFile_(p.id, [READ_FOLDER]).setTrashed(true);
      return json({ok: true, trashed: p.id});
    }
    if (action === 'get') {
      if (!p.id) return json({ok: false, error: 'no_id'});
      var f = allowedFile_(p.id, [READ_FOLDER]);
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
    if (/\.(jpe?g|png|webp|bmp|tiff?|hei[cf])$/i.test(name)) {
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

/**
 * رفع صورة إلى نفس المجلد (يستقبل JSON في body الطلب).
 * {token, action:'put', folder, name, mime, data(base64)}
 */
function doPost(e) {
  try {
    var body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    if (body.token !== TOKEN) return json({ok: false, error: 'forbidden'});
    if ((body.action || 'put') !== 'put') return json({ok: false, error: 'bad_action'});
    if (!body.folder || !body.data) return json({ok: false, error: 'no_folder_or_data'});
    var allowed = false;
    for (var wi = 0; wi < WRITE_ROOTS.length; wi++) if (body.folder === WRITE_ROOTS[wi]) allowed = true;
    if (!allowed) return json({ok: false, error: 'outside_folder'});
    var folder = DriveApp.getFolderById(body.folder);
    var bytes = Utilities.base64Decode(body.data);
    var blob = Utilities.newBlob(bytes, body.mime || 'image/jpeg', body.name || 'photo.jpg');
    var wanted = body.name || 'photo.jpg';
    // نفس الاسم؟ نحدّث الملف الموجود بدل إنشاء نسخة ثانية
    var existing = folder.getFilesByName(wanted);
    if (existing.hasNext()) {
      var f0 = existing.next();
      f0.setContent(bytes);
      return json({ok: true, id: f0.getId(), name: f0.getName(), size: f0.getSize(), updated: true});
    }
    var f = folder.createFile(blob);
    return json({ok: true, id: f.getId(), name: f.getName(), size: f.getSize()});
  } catch (err) {
    return json({ok: false, error: String(err)});
  }
}


// مؤقت: يستدعي صلاحية الكتابة على درايف مرة واحدة (يمكن حذفه بعد ذلك)
function authorizeDrive() {
  var f = DriveApp.createFile(Utilities.newBlob('perm-check', 'text/plain', 'perm-check.txt'));
  f.setTrashed(true);
  return 'ok';
}

// إبقاء الاستضافة المجانية مستيقظة: زيارة خفيفة لفحص الصحة كل ١٠ دقائق.
var KEEPALIVE_URL = 'https://eventface.onrender.com/healthz';

function keepAwake() {
  try {
    UrlFetchApp.fetch(KEEPALIVE_URL, { muteHttpExceptions: true });
    return 'ok';
  } catch (e) {
    return 'error: ' + e;
  }
}

function installKeepAwake() {
  var old = ScriptApp.getProjectTriggers();
  for (var i = 0; i < old.length; i++) {
    if (old[i].getHandlerFunction() === 'keepAwake') ScriptApp.deleteTrigger(old[i]);
  }
  ScriptApp.newTrigger('keepAwake').timeBased().everyMinutes(10).create();
  return 'installed';
}
