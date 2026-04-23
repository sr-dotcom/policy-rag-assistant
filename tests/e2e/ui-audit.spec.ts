/**
 * UI Audit Suite — captures screenshots of PolicyBot across all major UI states.
 * Target: https://policy.gnsr.dev
 *
 * Audit-only: never asserts on visual content, always produces a screenshot.
 * Tests may fail only if the page fails to load or navigation times out.
 */

import { test, Page } from '@playwright/test';
import path from 'path';
import fs from 'fs';

const BASE_URL = process.env.BASE_URL ?? 'https://policy.gnsr.dev';
const SCREENSHOTS_DIR = path.join(__dirname, 'screenshots');
const FIXTURE_PDF = path.join(__dirname, 'fixtures', 'test-policy.pdf');

fs.mkdirSync(SCREENSHOTS_DIR, { recursive: true });

const ss = (name: string) => path.join(SCREENSHOTS_DIR, name);

// Covers every response type the pipeline can emit:
//   .feedback-row  → appended for all streaming done events (answer / not_found / greeting)
//   .redirect-card → appended for scope-gate refusals via the complete-event path
const TERMINAL_SELECTOR = '.feedback-row, .redirect-card';

async function loadPage(page: Page, width = 1440, height = 900) {
  await page.setViewportSize({ width, height });
  await page.goto(BASE_URL);
  await page.waitForSelector('#question-input', { state: 'visible', timeout: 30_000 });
}

async function setTheme(page: Page, theme: 'light' | 'dark') {
  const current = await page.evaluate(
    () => (document.documentElement as HTMLElement).dataset.theme ?? 'light'
  );
  if (current !== theme) {
    await page.click('#theme-btn');
    await page.waitForTimeout(300);
  }
}

// Submits a question and waits for any terminal UI state (answer, not-found, or refusal).
async function submitAndWaitComplete(page: Page, question: string) {
  await page.fill('#question-input', question);
  await page.click('#send-btn');
  await page.waitForSelector(TERMINAL_SELECTOR, { timeout: 85_000 });
}

// ─── Empty state ───────────────────────────────────────────────────────────────

test('01-empty-light-desktop', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await setTheme(page, 'light');
  await page.waitForTimeout(500);
  await page.screenshot({ path: ss('01-empty-light-desktop.png'), fullPage: true });
});

test('02-empty-dark-desktop', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await setTheme(page, 'dark');
  await page.waitForTimeout(500);
  await page.screenshot({ path: ss('02-empty-dark-desktop.png'), fullPage: true });
});

test('03-empty-light-mobile', async ({ page }) => {
  await loadPage(page, 390, 844);
  await setTheme(page, 'light');
  await page.waitForTimeout(500);
  await page.screenshot({ path: ss('03-empty-light-mobile.png'), fullPage: true });
});

test('04-empty-dark-mobile', async ({ page }) => {
  await loadPage(page, 390, 844);
  await setTheme(page, 'dark');
  await page.waitForTimeout(500);
  await page.screenshot({ path: ss('04-empty-dark-mobile.png'), fullPage: true });
});

// ─── Typeahead ─────────────────────────────────────────────────────────────────

test('05-typeahead-match', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await page.fill('#question-input', 'gpa');
  await page.waitForTimeout(300);
  await page.screenshot({ path: ss('05-typeahead-match.png'), fullPage: true });
});

test('06-typeahead-no-match', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await page.fill('#question-input', 'xyz123qqq');
  await page.waitForTimeout(300);
  await page.screenshot({ path: ss('06-typeahead-no-match.png'), fullPage: true });
});

// ─── Answer states ─────────────────────────────────────────────────────────────

test('07-answer-high-confidence', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await page.locator('.category-pill', { hasText: 'Grade Appeals' }).first().click();
  await page.waitForSelector(TERMINAL_SELECTOR, { timeout: 85_000 });
  await page.screenshot({ path: ss('07-answer-high-confidence.png'), fullPage: true });
});

test('08-answer-medium-confidence', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await submitAndWaitComplete(page, 'What happens if I withdraw late in the semester?');
  await page.screenshot({ path: ss('08-answer-medium-confidence.png'), fullPage: true });
});

test('09-answer-not-found', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await page.fill('#question-input', 'Where is the library?');
  await page.click('#send-btn');
  await page.waitForSelector(TERMINAL_SELECTOR, { timeout: 85_000 });
  await page.screenshot({ path: ss('09-answer-not-found.png'), fullPage: true });
});

test('10-answer-oos-refusal', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await page.fill('#question-input', "What's the weather today?");
  await page.click('#send-btn');
  try {
    await page.waitForSelector(TERMINAL_SELECTOR, { timeout: 85_000 });
  } catch {
    // response did not render within timeout — take screenshot of current state
  }
  await page.screenshot({ path: ss('10-answer-oos-refusal.png'), fullPage: true });
});

test('11-answer-streaming-mid', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await page.fill('#question-input', 'Explain the grade appeal process');
  await page.click('#send-btn');
  try {
    await page.waitForSelector('.streaming-cursor', { timeout: 30_000 });
    await page.waitForTimeout(2000);
  } catch {
    // streaming completed before mid-state could be captured
  }
  await page.screenshot({ path: ss('11-answer-streaming-mid.png'), fullPage: true });
});

test('12-multi-turn', async ({ page }) => {
  await loadPage(page, 1440, 900);
  try {
    await submitAndWaitComplete(page, 'What is the grade appeal process?');
  } catch {
    // first turn timed out; take screenshot with whatever is rendered
  }
  try {
    await submitAndWaitComplete(page, "What's the deadline for that?");
  } catch {
    // follow-up timed out
  }
  await page.screenshot({ path: ss('12-multi-turn.png'), fullPage: true });
});

// ─── Audience toggle ───────────────────────────────────────────────────────────

test('13-audience-toggle-grad', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await page.click('[data-audience="graduate"]');
  await submitAndWaitComplete(page, 'What are the graduation requirements?');
  await page.screenshot({ path: ss('13-audience-toggle-grad.png'), fullPage: true });
});

// ─── Sources & citations ────────────────────────────────────────────────────────

test('14-sources-expanded', async ({ page }) => {
  test.setTimeout(300_000);
  await loadPage(page, 1440, 900);
  // Use category pill — same path as test 07, known to complete quickly with citations.
  await page.locator('.category-pill', { hasText: 'Grade Appeals' }).first().click();
  try {
    await page.waitForSelector(TERMINAL_SELECTOR, { timeout: 85_000 });
    await page.locator('.sources-toggle').first().click();
    await page.waitForTimeout(400);
  } catch {
    // answer had no sources-toggle, or terminal state did not appear
  }
  await page.screenshot({ path: ss('14-sources-expanded.png'), fullPage: true });
});

test('15-citation-hover', async ({ page }) => {
  test.setTimeout(300_000);
  await loadPage(page, 1440, 900);
  // Use category pill — same path as test 07, known to return inline citation refs.
  await page.locator('.category-pill', { hasText: 'Grade Appeals' }).first().click();
  try {
    await page.waitForSelector(TERMINAL_SELECTOR, { timeout: 85_000 });
    await page.locator('.cit-ref').first().hover();
    await page.waitForSelector('#cit-popover:not([hidden])', { timeout: 5_000 });
  } catch {
    // no .cit-ref elements present or popover did not appear
  }
  await page.screenshot({ path: ss('15-citation-hover.png'), fullPage: true });
});

// ─── Upload flow ────────────────────────────────────────────────────────────────

test('16-upload-panel-open', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await page.click('[data-mode="upload"]');
  await page.waitForTimeout(200);
  await page.screenshot({ path: ss('16-upload-panel-open.png'), fullPage: true });
});

test('17-upload-attached', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await page.click('[data-mode="upload"]');
  await page.waitForTimeout(200);
  await page.locator('#file-input').setInputFiles(FIXTURE_PDF);
  try {
    await page.waitForSelector('.upload-badge, .attachment-error', { timeout: 30_000 });
  } catch {
    // badge or error state did not render within timeout
  }
  await page.screenshot({ path: ss('17-upload-attached.png'), fullPage: true });
});

// ─── Hover states ──────────────────────────────────────────────────────────────

test('18-hover-states', async ({ page }) => {
  await loadPage(page, 1440, 900);
  await page.locator('#empty-state').scrollIntoViewIfNeeded();
  await page.locator('.category-pill').first().hover();
  await page.waitForTimeout(300);
  await page.screenshot({ path: ss('18-hover-states.png'), fullPage: true });
});
