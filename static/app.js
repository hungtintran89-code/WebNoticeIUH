(() => {
  'use strict';
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const monitor = document.querySelector('[data-monitor]');
  let snapshot = monitor?.dataset.snapshotVersion || '';
  let statusBusy = false;
  let pairingBusy = false;
  let pairingStopped = false;
  let accountDirty = false;

  const account = document.querySelector('[data-account-form]');
  if (account) {
    const username = account.querySelector('[name="username"]');
    const password = account.querySelector('[name="password"]');
    const initialUsername = username.value;
    const initiallyRequired = password.required;
    account.addEventListener('input', () => {
      accountDirty = true;
      document.querySelector('[data-verify-action]')?.classList.remove('hidden');
      document.querySelectorAll('[data-auth-only]').forEach(element => element.classList.add('hidden'));
      document.querySelector('[data-notification-controls]')?.classList.add('hidden');
      const verifiedLabel = document.querySelector('[data-verification-label]');
      if (verifiedLabel) verifiedLabel.textContent = 'Xác nhận lại tài khoản sau khi chỉnh sửa';
      const button = account.querySelector('[data-enable-button]');
      if (button) button.disabled = false;
      password.required = initiallyRequired || username.value !== initialUsername;
    });
  }

  document.addEventListener('click', (event) => {
    const toggle = event.target.closest('[data-password]');
    if (toggle) {
      const input = document.getElementById(toggle.dataset.password);
      const visible = input.type === 'password';
      input.type = visible ? 'text' : 'password';
      toggle.setAttribute('aria-pressed', String(visible));
      toggle.setAttribute('aria-label', `${visible ? 'Ẩn' : 'Hiện'} ${document.querySelector(`label[for="${input.id}"]`)?.textContent.toLowerCase() || 'mật khẩu'}`);
      toggle.querySelectorAll('.icon').forEach((icon) => icon.classList.toggle('hidden'));
    }
    event.target.closest('[data-dismiss-notice]')?.closest('.notice')?.remove();
  });

  document.querySelectorAll('form[data-loading]').forEach((form) => {
    form.addEventListener('submit', () => {
      form.setAttribute('aria-busy', 'true');
      form.querySelectorAll('button[type="submit"]').forEach((button) => {
        button.disabled = true;
        button.classList.add('is-loading');
        if (form.dataset.loadingText) {
          const text = button.querySelector('span');
          if (text) text.textContent = form.dataset.loadingText;
        }
      });
    });
  });
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) location.reload();
  });

  const text = (selector, value) => {
    const element = document.querySelector(selector);
    if (element) element.textContent = value;
  };

  async function pollStatus() {
    if (!monitor || statusBusy || document.hidden) return;
    statusBusy = true;
    try {
      const response = await fetch('/api/status', {headers: {'Accept': 'application/json'}, cache: 'no-store'});
      if (response.status === 401) { location.assign('/login'); return; }
      if (!response.ok) return;
      const state = await response.json();
      if (!state.checking) document.querySelectorAll('.notice-verify').forEach(element => element.remove());
      const enable = document.querySelector('[data-enable-button]');
      const disable = document.querySelector('[data-disable-button]');
      const check = document.querySelector('[data-check-button]');
      document.querySelector('[data-verify-action]')?.classList.toggle('hidden', state.verified && !accountDirty);
      document.querySelectorAll('[data-auth-only]').forEach(element => element.classList.toggle('hidden', !state.verified || accountDirty));
      document.querySelector('[data-notification-controls]')?.classList.toggle('hidden', !state.verified || accountDirty);
      if (!accountDirty) text('[data-verification-label]', state.checking ? 'Đang đăng nhập IUH…' : '');
      enable?.classList.toggle('hidden', state.enabled);
      disable?.classList.toggle('hidden', !state.enabled);
      if (enable && !enable.form?.hasAttribute('aria-busy')) enable.disabled = state.enabled && !accountDirty;
      if (disable && !disable.form?.hasAttribute('aria-busy')) disable.disabled = !state.enabled;
      if (check && !check.form?.hasAttribute('aria-busy')) check.disabled = !state.account_ready || state.checking;
      text('[data-status-label]', state.status);
      const indicator = document.querySelector('[data-monitor-status]');
      if (indicator) indicator.className = `monitor-status status-${state.status_kind}${!state.verified || accountDirty ? ' hidden' : ''}`;
      text('[data-last-check]', state.last_check);
      text('[data-event-count]', state.count);
      text('[data-sent-count]', state.sent);
      text('[data-pending-count]', state.pending);
      const error = document.querySelector('[data-check-error]');
      if (error) {
        error.classList.toggle('hidden', !state.last_error);
        error.querySelector('span').textContent = state.last_error;
      }
      if ((state.snapshot_version || '') !== snapshot && !document.querySelector('.event-details[open]')) {
        document.querySelector('[data-events]').innerHTML = state.activities_html;
        snapshot = state.snapshot_version || '';
      }
    } catch (_) {
      // A short network interruption must not replace the saved list with an error page.
    } finally { statusBusy = false; }
  }

  async function pollPairing() {
    if (!document.querySelector('[data-pairing]') || pairingBusy || pairingStopped || document.hidden) return;
    pairingBusy = true;
    try {
      const response = await fetch('/telegram/link/check', {method: 'POST', headers: {'X-CSRF-Token': csrf, 'Accept': 'application/json'}});
      if (response.status === 401) { location.assign('/login'); return; }
      const result = await response.json();
      if (result.state === 'linked') { location.assign('/#telegram'); location.reload(); return; }
      if (result.state === 'expired') {
        pairingStopped = true;
        text('[data-pairing-status]', 'Liên kết đã hết hạn. Anh tạo liên kết mới ở bên dưới nhé.');
      } else if (result.state === 'error') {
        text('[data-pairing-status]', result.message || 'Chưa kiểm tra được Telegram. Đang thử lại…');
      }
    } catch (_) { text('[data-pairing-status]', 'Kết nối chậm. Đang thử xác nhận lại…'); }
    finally { pairingBusy = false; }
  }

  if (monitor) {
    window.setInterval(pollStatus, 4000);
    window.setInterval(pollPairing, 4500);
    pollPairing();
    document.addEventListener('visibilitychange', () => { if (!document.hidden) { pollStatus(); pollPairing(); } });
  }
})();
