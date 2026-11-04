#!/usr/bin/env node
/**
 * HTML to PDF converter using Playwright Chromium.
 *
 * Usage: node html2pdf.js <input.html> <output.pdf>
 *
 * Browser resolution order:
 *   1. Playwright-managed Chromium
 *   2. Installed Google Chrome / Microsoft Edge / Chromium
 *   3. Prompt for `npx playwright install chromium`
 *
 * Produces searchable, selectable-text PDFs with full CSS support.
 * The HTML source remains the editable master; the PDF is fixed-layout.
 */

const path = require('path');
const fs = require('fs');
const { pathToFileURL } = require('url');

function loadPlaywright() {
  try {
    return require('playwright');
  } catch (primaryError) {
    const bundledNodeModules = process.env.CODEX_NODE_MODULES ||
      path.join(process.env.HOME || '', '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules');

    try {
      return require(path.join(bundledNodeModules, 'playwright'));
    } catch (fallbackError) {
      primaryError.message += `\nFallback also failed from ${bundledNodeModules}: ${fallbackError.message}`;
      throw primaryError;
    }
  }
}

const { chromium } = loadPlaywright();

async function launchBrowser() {
  const errors = [];

  try {
    return await chromium.launch({ headless: true });
  } catch (error) {
    errors.push(error);
  }

  const candidates = process.platform === 'darwin'
    ? [
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
        '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
        '/Applications/Chromium.app/Contents/MacOS/Chromium',
      ]
    : process.platform === 'win32'
      ? [
          path.join(process.env.PROGRAMFILES || '', 'Google/Chrome/Application/chrome.exe'),
          path.join(process.env['PROGRAMFILES(X86)'] || '', 'Google/Chrome/Application/chrome.exe'),
          path.join(process.env.LOCALAPPDATA || '', 'Google/Chrome/Application/chrome.exe'),
          path.join(process.env.PROGRAMFILES || '', 'Microsoft/Edge/Application/msedge.exe'),
          path.join(process.env['PROGRAMFILES(X86)'] || '', 'Microsoft/Edge/Application/msedge.exe'),
        ]
      : [
          '/usr/bin/google-chrome',
          '/usr/bin/google-chrome-stable',
          '/usr/bin/microsoft-edge',
          '/usr/bin/chromium',
          '/usr/bin/chromium-browser',
        ];

  for (const executablePath of candidates.filter(Boolean)) {
    if (!fs.existsSync(executablePath)) continue;
    try {
      console.log(`Using installed browser: ${executablePath}`);
      return await chromium.launch({ headless: true, executablePath });
    } catch (error) {
      errors.push(error);
    }
  }

  const finalError = new Error('No usable Chromium-based browser was found. Run: npx playwright install chromium');
  finalError.cause = errors.at(-1);
  throw finalError;
}

async function main() {
  const args = process.argv.slice(2);

  if (args.length < 2) {
    console.error('Usage: node html2pdf.js <input.html> <output.pdf>');
    console.error('Example: node html2pdf.js resume.html resume.pdf');
    process.exit(1);
  }

  const inputPath = path.resolve(args[0]);
  const outputPath = path.resolve(args[1]);

  if (!fs.existsSync(inputPath)) {
    console.error(`Error: input file not found: ${inputPath}`);
    process.exit(1);
  }

  const html = fs.readFileSync(inputPath, 'utf8');
  const unresolved = html.match(/{{{?[\s\S]*?}?}}/g) || [];
  if (unresolved.length > 0) {
    const preview = [...new Set(unresolved)].slice(0, 8).join(', ');
    console.error(`Error: unresolved template placeholders remain: ${preview}`);
    process.exit(1);
  }

  fs.mkdirSync(path.dirname(outputPath), { recursive: true });

  console.log(`Converting: ${inputPath}`);
  console.log(`Output:     ${outputPath}`);

  let browser;
  try {
    browser = await launchBrowser();

    const page = await browser.newPage();

    // pathToFileURL handles spaces and Windows drive letters safely.
    await page.goto(pathToFileURL(inputPath).href, {
      waitUntil: 'load',
      timeout: 30000,
    });

    await page.evaluate(async () => {
      if (document.fonts && document.fonts.ready) {
        await document.fonts.ready;
      }
    });

    const preflight = await page.evaluate(() => {
      const bodyText = document.body.innerText.trim();
      const rootWidth = document.documentElement.clientWidth;
      const overflow = [...document.querySelectorAll('body *')]
        .filter((element) => element.getBoundingClientRect().right > rootWidth + 2)
        .slice(0, 8)
        .map((element) => element.tagName.toLowerCase() + (element.className ? `.${String(element.className).trim().replace(/\s+/g, '.')}` : ''));

      return { bodyTextLength: bodyText.length, overflow };
    });

    if (preflight.bodyTextLength < 20) {
      throw new Error('HTML contains too little selectable text; refusing to export an empty or image-only resume.');
    }
    if (preflight.overflow.length > 0) {
      throw new Error(`Horizontal overflow detected in: ${preflight.overflow.join(', ')}`);
    }

    // Emulate print media so @media print and @page CSS rules take effect
    await page.emulateMedia({ media: 'print' });

    // Generate PDF with print backgrounds enabled
    await page.pdf({
      path: outputPath,
      format: 'A4',
      printBackground: true,
      margin: {
        top: '0',
        bottom: '0',
        left: '0',
        right: '0',
      },
      // Prefer CSS @page size if defined, fallback to A4
      preferCSSPageSize: true,
    });

    console.log(`Done: ${outputPath}`);
    console.log(`Size:  ${(fs.statSync(outputPath).size / 1024).toFixed(1)} KB`);
  } catch (err) {
    if (err.message && (err.message.includes('Executable doesn\'t exist') || err.message.includes('No usable Chromium'))) {
      console.error('');
      console.error('Chromium is not installed for Playwright yet.');
      console.error('Run this one-time setup:');
      console.error('  npx playwright install chromium');
      console.error('');
    }
    console.error('Error:', err.message || err);
    process.exit(1);
  } finally {
    if (browser) {
      await browser.close();
    }
  }
}

main();
