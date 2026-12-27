const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('nexusAPI', {
  platform: process.platform,
  versions: process.versions,
  setTitleBarTheme: (theme) => ipcRenderer.invoke('nexus:set-title-bar-theme', theme),
});
