window.KakarotTransfers = (() => {
  const key = 'kakarot-pending-uploads-v1';
  const active = new Map();
  const threshold = 8 * 1024 * 1024;
  const supported = () => Boolean(window.crypto?.subtle);
  const load = () => {
    try {
      const items = JSON.parse(localStorage.getItem(key) || '[]');
      return Array.isArray(items) ? items.filter(item => item && /^[A-Za-z0-9_-]{24}$/.test(item.id) && Number(item.expires) * 1000 > Date.now()).slice(-20) : [];
    } catch { return []; }
  };
  const store = items => { try { localStorage.setItem(key, JSON.stringify(items.slice(-20))); } catch {} };
  const forget = files => {
    const ids = files.map(file => active.get(file)?.id).filter(Boolean);
    files.forEach(file => active.delete(file));
    store(load().filter(item => !ids.includes(item.id)));
  };
  const digest = async blob => {
    const bytes = await window.crypto.subtle.digest('SHA-256', await blob.arrayBuffer());
    return Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('');
  };
  const fingerprint = async file => digest(new Blob([String(file.size), ':', String(file.lastModified), ':', file.name, ':', file.slice(0, 262144), file.slice(Math.max(0, file.size - 262144))]));
  const request = async (url, options, controls) => {
    if (!controls.active()) throw new Error('Upload paused');
    const response = await window.KakarotUI.apiFetch(url, options, {active: controls.active, onWait: seconds => controls.message(`API limit reached. Upload continues in ${seconds} seconds…`)});
    const result = await response.json();
    if (!response.ok) {
      const error = new Error(result.error?.message || 'Upload failed');
      error.status = response.status;
      throw error;
    }
    return result;
  };
  const prepare = async (files, controls) => {
    const total = files.reduce((sum, file) => sum + file.size, 0);
    let previous = 0;
    const ids = [];
    for (const file of files) {
      controls.message(`Preparing ${file.name}…`);
      const identity = await fingerprint(file);
      let record = active.get(file) || load().find(item => item.fingerprint === identity);
      let session;
      if (record) {
        try {
          session = await request(`/api/v1/uploads/${record.id}`, {}, controls);
        } catch (error) {
          if (![404, 410].includes(error.status)) throw error;
          forget([file]);
          store(load().filter(item => item.id !== record.id));
        }
      }
      if (session?.job_id) {
        store(load().filter(item => item.id !== session.id));
        session = null;
      }
      if (!session) {
        session = await request('/api/v1/uploads', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({name: file.name, size: file.size})}, controls);
        record = {id: session.id, fingerprint: identity, expires: session.expires};
        store([...load().filter(item => item.fingerprint !== identity), record]);
      }
      active.set(file, record);
      if (session.size !== file.size) throw new Error('The selected file does not match the saved upload');
      let confirmed = 0;
      for (const chunk of session.chunks) {
        if (!controls.active()) throw new Error('Upload paused');
        controls.message(`Verifying received bytes for ${file.name}…`);
        if (chunk.offset !== confirmed || chunk.size < 1 || chunk.size > session.chunk_bytes || chunk.offset + chunk.size > file.size || await digest(file.slice(chunk.offset, chunk.offset + chunk.size)) !== chunk.sha256) {
          throw new Error('This file differs from the saved upload. Discard the upload before choosing a replacement.');
        }
        confirmed += chunk.size;
      }
      if (confirmed !== session.offset) throw new Error('The server returned an invalid upload offset');
      controls.progress(previous + confirmed, total);
      while (session.offset < file.size) {
        if (!controls.active()) throw new Error('Upload paused');
        const offset = session.offset;
        const body = file.slice(offset, Math.min(file.size, offset + session.chunk_bytes));
        const checksum = await digest(body);
        controls.message(`Uploading ${file.name}…`);
        session = await request(`/api/v1/uploads/${session.id}`, {method: 'PATCH', headers: {'Content-Type': 'application/octet-stream', 'Upload-Offset': String(offset), 'Upload-Checksum': checksum}, body}, controls);
        if (session.offset <= offset || session.offset > file.size) throw new Error('The server returned an invalid upload offset');
        controls.progress(previous + session.offset, total);
      }
      previous += file.size;
      ids.push(session.id);
    }
    return ids;
  };
  const inspect = (id, controls) => request(`/api/v1/uploads/${id}/inspect`, {method: 'POST'}, controls);
  const discard = async (files, controls) => {
    for (const file of files) {
      const identity = await fingerprint(file);
      const record = active.get(file) || load().find(item => item.fingerprint === identity);
      if (!record) continue;
      try { await request(`/api/v1/uploads/${record.id}`, {method: 'DELETE'}, controls); }
      catch (error) { if (![404, 409, 410].includes(error.status)) throw error; }
      active.delete(file);
      store(load().filter(item => item.id !== record.id));
    }
  };
  return {supported, needed: files => supported() && files.some(file => file.size >= threshold), prepare, inspect, discard, forget};
})();
