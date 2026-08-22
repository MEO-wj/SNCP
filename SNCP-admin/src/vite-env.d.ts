/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 可选：部署在非同源环境时填后端根地址（含 /api），默认走同源 /api。 */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
