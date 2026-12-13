// A disconnected click must not be replayed after leaving the selected
// card, message or subscription. Normal online writes keep their own errors.
export const offlineWrite = new Error('当前离线，操作未提交。请联网后重试。');
export const immediateWrite = {
  networkMode: 'always',
  retry: false,
  onMutate() {
    if (!navigator.onLine) throw offlineWrite;
  },
} as const;
