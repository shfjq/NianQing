// A transaction compares the read revision and replaces one participant's draft atomically.
import {pack} from './contract.js';

export function openStore() {
  return new Promise((resolve, reject) => {
    const directory = new URL('./', location.href).pathname;
    const request = indexedDB.open('nianqing-mobile-v3:' + directory + ':' + pack.case_sha256, 1);
    request.onupgradeneeded = () => request.result.createObjectStore('drafts');
    request.onerror = () => reject(request.error);
    request.onblocked = () => reject(Error('请关掉其他试用页面后重开。'));
    request.onsuccess = () => {
      const db = request.result;
      db.onversionchange = () => db.close();
      resolve(db);
    };
  });
}

export function readDraft(db, id) {
  return new Promise((resolve, reject) => {
    const request = db.transaction('drafts').objectStore('drafts').get(id);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export function commitDraft(db, draft, expected) {
  // Take the snapshot before any asynchronous reads. IDB serializes write transactions.
  const snapshot = JSON.parse(JSON.stringify(draft));
  return new Promise((resolve, reject) => {
    const tx = db.transaction('drafts', 'readwrite');
    const store = tx.objectStore('drafts');
    const old = store.get(snapshot.participant);
    let conflict = false;
    old.onsuccess = () => {
      if ((old.result ? old.result.revision : 0) !== expected) {
        conflict = true;
        tx.abort();
        return;
      }
      store.put({draft: snapshot, revision: expected + 1}, snapshot.participant);
    };
    tx.oncomplete = resolve;
    tx.onabort = () => reject(Error(conflict
      ? '同一编号已在另一页更新。请先备份本页，再重新打开核对。'
      : '手机未能保存。请先下载备份，再重新打开。'));
  });
}
