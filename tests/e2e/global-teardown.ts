import fs from 'fs';
import path from 'path';

const EXPECTED: string[] = [
  '01-empty-light-desktop.png',
  '02-empty-dark-desktop.png',
  '03-empty-light-mobile.png',
  '04-empty-dark-mobile.png',
  '05-typeahead-match.png',
  '06-typeahead-no-match.png',
  '07-answer-high-confidence.png',
  '08-answer-medium-confidence.png',
  '09-answer-not-found.png',
  '10-answer-oos-refusal.png',
  '11-answer-streaming-mid.png',
  '12-multi-turn.png',
  '13-audience-toggle-grad.png',
  '14-sources-expanded.png',
  '15-citation-hover.png',
  '16-upload-panel-open.png',
  '17-upload-attached.png',
  '18-hover-states.png',
];

export default async function globalTeardown() {
  const screenshotsDir = path.join(__dirname, 'screenshots');
  const existing = fs.existsSync(screenshotsDir)
    ? fs.readdirSync(screenshotsDir).filter(f => f.endsWith('.png'))
    : [];

  const missing = EXPECTED.filter(f => !existing.includes(f));

  console.log('\n══════════════════════════════════════════');
  console.log('        UI Audit — Screenshot Summary     ');
  console.log('══════════════════════════════════════════');
  console.log(`  Captured : ${existing.length} / ${EXPECTED.length}`);
  console.log(`  Output   : ${screenshotsDir}`);

  if (missing.length === 0) {
    console.log('  Status   : All screenshots captured');
  } else {
    console.log(`  Missing  : ${missing.length} screenshot(s) (test failed or timed out)`);
    for (const f of missing) {
      console.log(`             - ${f}`);
    }
  }

  console.log('══════════════════════════════════════════\n');
}
