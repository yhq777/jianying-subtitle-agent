const text = document.getElementById('prompt'),
  statusLine = document.getElementById('status');
document.getElementById('copy').onclick = async () => {
  text.focus();
  text.select();
  try {
    await navigator.clipboard.writeText(text.value);
    statusLine.textContent = '已复制，可以粘贴到 Agent。';
  } catch {
    statusLine.textContent = '文字已选中，请按 Ctrl+C 或 ⌘C。';
  }
};
