#!/usr/bin/env node

import { createRequire } from 'node:module';
import { stat } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

function showHelp() {
  console.log(`Usage: node scripts/measure_resume_html.mjs <resume.html> [options]

Options:
  --page-selector <selector>  Page selector (default: .resume-page)
  --expected-pages <count>    Expected number of page elements (default: 1)
  --min-occupancy <percent>   Minimum meaningful-content occupancy
  --max-occupancy <percent>   Maximum meaningful-content occupancy
  -h, --help                  Show this help

The command blocks HTTP(S) requests, emulates print CSS, reports geometry for
every selected page, and exits non-zero on remote requests, overflow, page-count
mismatch, or a supplied occupancy-range violation.`);
}

function numeric(value, label) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) throw new Error(`${label} must be numeric`);
  return parsed;
}

function parseArguments(argv) {
  const options = {
    input: null,
    pageSelector: '.resume-page',
    expectedPages: 1,
    minOccupancy: null,
    maxOccupancy: null,
    help: false,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const argument = argv[index];
    if (argument === '-h' || argument === '--help') {
      options.help = true;
    } else if (argument === '--page-selector') {
      options.pageSelector = argv[++index];
    } else if (argument === '--expected-pages') {
      options.expectedPages = numeric(argv[++index], '--expected-pages');
    } else if (argument === '--min-occupancy') {
      options.minOccupancy = numeric(argv[++index], '--min-occupancy');
    } else if (argument === '--max-occupancy') {
      options.maxOccupancy = numeric(argv[++index], '--max-occupancy');
    } else if (argument.startsWith('-')) {
      throw new Error(`Unknown option: ${argument}`);
    } else if (options.input === null) {
      options.input = argument;
    } else {
      throw new Error(`Unexpected argument: ${argument}`);
    }
  }

  if (options.help) return options;
  if (!options.input) throw new Error('A resume HTML path is required');
  if (!options.pageSelector) throw new Error('--page-selector must be non-empty');
  if (!Number.isInteger(options.expectedPages) || options.expectedPages < 1) {
    throw new Error('--expected-pages must be a positive integer');
  }
  for (const [label, value] of [
    ['--min-occupancy', options.minOccupancy],
    ['--max-occupancy', options.maxOccupancy],
  ]) {
    if (value !== null && (value < 0 || value >= 100)) {
      throw new Error(`${label} must be in the range [0, 100)`);
    }
  }
  if (
    options.minOccupancy !== null &&
    options.maxOccupancy !== null &&
    options.minOccupancy > options.maxOccupancy
  ) {
    throw new Error('--min-occupancy cannot exceed --max-occupancy');
  }
  return options;
}

async function loadPlaywright() {
  try {
    return await import('playwright');
  } catch (importError) {
    try {
      return createRequire(import.meta.url)('playwright');
    } catch {
      throw new Error(
        `Playwright is required. Run "npm ci --ignore-scripts" first.\n${importError.message}`,
      );
    }
  }
}

async function launchBrowser(chromium) {
  try {
    return { browser: await chromium.launch({ headless: true }), source: 'Playwright Chromium' };
  } catch (bundledError) {
    try {
      return {
        browser: await chromium.launch({ channel: 'chrome', headless: true }),
        source: 'system Chrome via Playwright',
      };
    } catch (channelError) {
      throw new Error(
        `Unable to launch Chromium. Run "npx playwright install chromium".\n` +
          `Bundled browser: ${bundledError.message}\nChrome channel: ${channelError.message}`,
      );
    }
  }
}

async function measure(page, pageSelector) {
  return page.evaluate((selector) => {
    const pages = [...document.querySelectorAll(selector)];
    const probe = document.createElement('div');
    Object.assign(probe.style, {
      position: 'fixed',
      left: '-10000px',
      top: '0',
      width: '100mm',
      height: '1px',
    });
    document.body.append(probe);
    const pixelsPerMillimetre = probe.getBoundingClientRect().width / 100;
    probe.remove();

    return pages.map((resumePage, pageIndex) => {
      const pageRect = resumePage.getBoundingClientRect();
      let meaningfulBottom = pageRect.top;
      let meaningfulCharacters = 0;
      let minimumFontPx = Number.POSITIVE_INFINITY;
      const walker = document.createTreeWalker(resumePage, NodeFilter.SHOW_TEXT);

      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const text = node.textContent.replace(/\s+/gu, ' ').trim();
        if (!text) continue;
        const element = node.parentElement;
        if (!element || element.closest('[aria-hidden="true"]')) continue;

        let visible = true;
        for (let ancestor = element; ancestor; ancestor = ancestor.parentElement) {
          const style = getComputedStyle(ancestor);
          if (
            style.display === 'none' ||
            style.visibility === 'hidden' ||
            Number.parseFloat(style.opacity) === 0
          ) {
            visible = false;
            break;
          }
          if (ancestor === resumePage) break;
        }
        if (!visible) continue;

        const range = document.createRange();
        range.selectNodeContents(node);
        const rects = [...range.getClientRects()].filter(
          (rect) => rect.width > 0 && rect.height > 0,
        );
        if (!rects.length) continue;

        meaningfulCharacters += text.replace(/\s/gu, '').length;
        minimumFontPx = Math.min(
          minimumFontPx,
          Number.parseFloat(getComputedStyle(element).fontSize),
        );
        for (const rect of rects) meaningfulBottom = Math.max(meaningfulBottom, rect.bottom);
      }

      const occupancy = (meaningfulBottom - pageRect.top) / pageRect.height;
      return {
        page_index: pageIndex + 1,
        width_mm: Number((pageRect.width / pixelsPerMillimetre).toFixed(2)),
        height_mm: Number((pageRect.height / pixelsPerMillimetre).toFixed(2)),
        client_width_px: resumePage.clientWidth,
        client_height_px: resumePage.clientHeight,
        scroll_width_px: resumePage.scrollWidth,
        scroll_height_px: resumePage.scrollHeight,
        overflow_x: resumePage.scrollWidth > resumePage.clientWidth + 1,
        overflow_y: resumePage.scrollHeight > resumePage.clientHeight + 1,
        meaningful_characters: meaningfulCharacters,
        occupancy_percent: Number((occupancy * 100).toFixed(2)),
        bottom_clearance_px: Number((pageRect.bottom - meaningfulBottom).toFixed(2)),
        minimum_visible_font_pt: Number(
          ((Number.isFinite(minimumFontPx) ? minimumFontPx : 0) * 0.75).toFixed(2),
        ),
      };
    });
  }, pageSelector);
}

async function main() {
  const options = parseArguments(process.argv.slice(2));
  if (options.help) {
    showHelp();
    return;
  }

  const input = resolve(options.input);
  const inputStats = await stat(input);
  if (!inputStats.isFile()) throw new Error(`Not a file: ${input}`);

  const { chromium } = await loadPlaywright();
  const { browser, source } = await launchBrowser(chromium);
  const context = await browser.newContext({ viewport: { width: 1280, height: 1600 } });
  const page = await context.newPage();
  const remoteRequests = new Set();
  const issues = [];

  await page.route(/^https?:\/\//iu, async (route) => {
    remoteRequests.add(route.request().url());
    await route.abort('blockedbyclient');
  });

  try {
    await page.emulateMedia({ media: 'print' });
    await page.goto(pathToFileURL(input).href, { waitUntil: 'networkidle' });
    await page.evaluate(async () => {
      if (document.fonts?.ready) await document.fonts.ready;
      await Promise.all(
        [...document.images].map((image) =>
          image.complete
            ? Promise.resolve()
            : new Promise((resolveImage) => {
                image.addEventListener('load', resolveImage, { once: true });
                image.addEventListener('error', resolveImage, { once: true });
              }),
        ),
      );
    });

    const pages = await measure(page, options.pageSelector);
    if (pages.length !== options.expectedPages) {
      issues.push(`found ${pages.length} page elements; expected ${options.expectedPages}`);
    }
    if (remoteRequests.size) {
      issues.push(`attempted remote requests: ${[...remoteRequests].join(', ')}`);
    }
    for (const result of pages) {
      if (result.overflow_x || result.overflow_y) {
        issues.push(
          `page ${result.page_index} scroll size ${result.scroll_width_px} x ` +
            `${result.scroll_height_px} exceeds client size ${result.client_width_px} x ` +
            `${result.client_height_px}`,
        );
      }
      if (!result.meaningful_characters) {
        issues.push(`page ${result.page_index} has no measurable visible text`);
      }
      if (
        options.minOccupancy !== null &&
        result.occupancy_percent < options.minOccupancy
      ) {
        issues.push(
          `page ${result.page_index} occupancy ${result.occupancy_percent}% is below ` +
            `${options.minOccupancy}%`,
        );
      }
      if (
        options.maxOccupancy !== null &&
        result.occupancy_percent > options.maxOccupancy
      ) {
        issues.push(
          `page ${result.page_index} occupancy ${result.occupancy_percent}% exceeds ` +
            `${options.maxOccupancy}%`,
        );
      }
    }

    console.log(
      JSON.stringify(
        {
          file: input,
          browser: source,
          page_selector: options.pageSelector,
          expected_pages: options.expectedPages,
          occupancy_contract_percent: {
            min: options.minOccupancy,
            max: options.maxOccupancy,
          },
          remote_requests: [...remoteRequests],
          pages,
        },
        null,
        2,
      ),
    );
    if (issues.length) {
      for (const issue of issues) console.error(`ERROR ${issue}`);
      process.exitCode = 1;
    } else {
      console.log('RESULT PASS');
    }
  } finally {
    await context.close();
    await browser.close();
  }
}

main().catch((error) => {
  console.error(`RESULT FAIL: ${error.message}`);
  process.exitCode = 1;
});
