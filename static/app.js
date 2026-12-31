document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-dismiss-notice]');
  if (button) button.closest('.notice')?.remove();
});
