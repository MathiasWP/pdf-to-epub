import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
const output=resolve('../.build/browser-tests');
async function ready(page){await expect(page.locator('#result-section')).toBeVisible();await expect(page.locator('#failure-section')).toBeHidden();}
async function select(page,name){await page.locator('#pdf-file').setInputFiles(resolve('tests/fixtures',name));}
async function download(page,name){await mkdir(output,{recursive:true});const pending=page.waitForEvent('download');await page.locator('#download-link').click();await(await pending).saveAs(`${output}/${name}.epub`);}
test('convert, preview and download without a backend or external requests',async({page},info)=>{
  const unexpected=[];page.on('request',r=>{if(r.url().startsWith('http')&&(!r.url().startsWith('http://127.0.0.1:62768/')||r.method()!=='GET'))unexpected.push(r.url());});
  await page.goto('/');await page.locator('#sample-button').click();await ready(page);
  await expect(page.locator('#result-stats')).toContainText('2chapters');
  await page.locator('#preview-button').click();
  await expect(page.frameLocator('#book-preview').locator('body')).toContainText('blue lantern by the harbour');
  await expect.poll(()=>page.frameLocator('#book-preview').locator('img').evaluate(img=>img.naturalWidth)).toBeGreaterThan(0);
  await page.locator('#close-preview').click();await download(page,`${info.project.name}-native`);
  await page.locator('.review-details > summary').click();await page.locator('#delete-button').click();await expect(page.locator('#convert-form')).toBeVisible();
  expect(unexpected).toEqual([]);
});
test('scans and repeated OCR for fragmented initials work in real workers',async({page},info)=>{
  await page.goto('/');await select(page,'sample-scan.pdf');await page.locator('#convert-button').click();await ready(page);
  await expect(page.locator('#result-stats')).toContainText('1images');await download(page,`${info.project.name}-scan`);
  for(const [letter,word] of [['W','What'],['M','Mornings']]){
    await page.locator('#another-button').click();await select(page,`initial-${letter}.pdf`);await page.locator('#convert-button').click();await ready(page);
    await page.locator('#preview-button').click();await expect(page.frameLocator('#book-preview').locator('body')).toContainText(`${word} makes a reader pause`);
    await page.locator('#close-preview').click();await download(page,`${info.project.name}-initial-${letter}`);
  }
});
test('cancel releases workers and permits a subsequent conversion',async({page})=>{
  await page.goto('/');await select(page,'sample-scan.pdf');await page.locator('#convert-button').click();
  await page.locator('#cancel-button').click();await expect(page.locator('#convert-form')).toBeVisible();
  await page.locator('#convert-button').click();await ready(page);
});
test('password and OCR settings surface errors and allow retry',async({page})=>{
  await page.goto('/');await select(page,'password.pdf');await page.locator('#convert-button').click();
  await expect(page.locator('#failure-message')).toContainText('password');await page.locator('#retry-button').click();
  await page.locator('#settings').evaluate(el=>el.open=true);await page.locator('#password').fill('reader');await page.locator('#convert-button').click();await ready(page);
  await page.locator('#another-button').click();await select(page,'sample-scan.pdf');await page.locator('#settings').evaluate(el=>el.open=true);await page.locator('#ocr').selectOption('off');await page.locator('#convert-button').click();await expect(page.locator('#failure-message')).toContainText('needs OCR');
});
test('small screens keep conversion controls in the viewport',async({page})=>{
  await page.setViewportSize({width:390,height:844});await page.goto('/');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.locator('#sample-button').click();await ready(page);await expect(page.locator('#download-link')).toBeVisible();
});
