import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir:'./tests/browser',timeout:120000,expect:{timeout:60000},workers:1,
  use:{baseURL:'http://127.0.0.1:62768',trace:'retain-on-failure'},
  projects:[{name:'chromium',use:{browserName:'chromium'}},{name:'firefox',use:{browserName:'firefox'}},{name:'webkit',use:{browserName:'webkit'}}],
  webServer:{command:'npm run preview',url:'http://127.0.0.1:62768',reuseExistingServer:!process.env.CI},
});
