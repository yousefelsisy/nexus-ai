const { contextBridge } = require('electron');
contextBridge.exposeInMainWorld('nexusAPI', { platform: process.platform, versions: process.versions });
