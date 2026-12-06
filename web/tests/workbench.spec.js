import { expect, test } from '@playwright/test';

test('operator reviews held identities, applies, reconciles and rolls back', async ({page}) => {
  await page.goto('/');
  await expect(page.getByRole('heading', {name:'B2B Sales'})).toBeVisible();
  await page.getByRole('button', {name:'Mappings'}).click();
  await expect(page.getByRole('cell', {name:'legacy_id'})).toBeVisible();
  await page.getByRole('button', {name:'Prepare dry run'}).click();
  await expect(page.getByRole('row', {name:/Maya Chen.*Needs review/})).toBeVisible();
  await expect(page.getByRole('row', {name:/Avery Reed.*Rejected/})).toBeVisible();
  if (process.env.DEPLOYBRIDGE_PREVIEW) {
    await page.screenshot({path:process.env.DEPLOYBRIDGE_PREVIEW, fullPage:true});
  }
  const approve = page.getByRole('button', {name:'Approve migration'});
  await expect(approve).toBeDisabled();
  await page.getByRole('checkbox', {name:/Keep 1 unresolved record/}).check();
  await approve.click();
  await page.getByRole('button', {name:'Apply migration'}).click();
  await page.getByRole('button', {name:'Reconcile run'}).click({timeout:65_000});
  await expect(page.getByRole('status')).toContainText('2 target records verified.');
  await expect(page.getByRole('link', {name:'Download support bundle'})).toBeVisible();
  page.once('dialog', dialog => dialog.accept());
  await page.getByRole('button', {name:'Roll back', exact:true}).click();
  await expect(page.getByRole('status')).toContainText('2 restored');
});

test('the mobile workbench exposes discovery without page overflow', async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await page.goto('/');
  await page.getByRole('button', {name:'Healthcare'}).click();
  await page.getByRole('button', {name:'Discover source'}).click();
  await expect(page.getByRole('heading', {name:'Source validation'})).toBeVisible();
  await expect(page.getByRole('cell', {name:'appointment_id'})).toBeVisible();
  const scroll = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(scroll).toBeLessThanOrEqual(390);
});

test('an operator can resolve a held identity into a separate approvable dry run', async ({page}) => {
  await page.goto('/');
  await page.getByRole('button', {name:'Prepare dry run'}).click();
  await page.getByRole('button', {name:'Issues'}).click();
  await page.getByRole('button', {name:'Use account-maya'}).click();
  await expect(page.getByRole('status')).toContainText('Identity resolved in a new dry run.');
  await expect(page.getByRole('row', {name:/Maya Chen.*Ready/})).toBeVisible();
  await expect(page.getByRole('button', {name:'Approve migration'})).toBeEnabled();
});
