#!/usr/bin/env node

import { createRequire } from 'node:module';
import { createHash } from 'node:crypto';
import { mkdtemp, mkdir, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { spawnSync } from 'node:child_process';

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url));
const SKILL_ROOT = resolve(SCRIPT_DIR, '..');
const TEMPLATE_DIR = join(SKILL_ROOT, 'assets', 'html-templates');
const MANIFEST_PATH = join(TEMPLATE_DIR, 'manifest.json');
const PREVIEW_DIR = join(SKILL_ROOT, 'assets', 'html-template-previews');
const PREVIEW_STATE_PATH = join(PREVIEW_DIR, 'manifest.json');
const GALLERY_PATH = join(SKILL_ROOT, 'assets', 'html-template-gallery.html');

const A4_MM = Object.freeze({ width: 210, height: 297 });
const PHOTO_MM = Object.freeze({ width: 25, height: 33 });
const COMMON_PLACEHOLDERS = Object.freeze([
  '[Candidate Name]',
  'candidate@example.invalid',
  'University Name',
  'Organization Alpha',
  '20XX',
]);

const manifest = JSON.parse(await readFile(MANIFEST_PATH, 'utf8'));
const TEMPLATE_CONFIGS = Object.freeze(
  manifest.templates.map((entry) => ({
    id: entry.id,
    file: entry.file,
    compact: entry.density === 'compact',
    occupancy: { min: entry.occupancy_min, max: entry.occupancy_max },
    photoSelector: entry.photo_selector,
    photoRemovalGridSelector: entry.photo_removal_grid_selector,
    glyphProbe: entry.glyph_probe,
    pageCount: entry.page_count,
    pageSize: entry.page_size,
  })),
);

function parseArguments(argv) {
  let updatePreviews = false;

  for (const argument of argv) {
    if (argument === '--update-previews') {
      updatePreviews = true;
    } else if (argument === '--help' || argument === '-h') {
      return { help: true, updatePreviews: false };
    } else {
      throw new Error(`Unknown argument: ${argument}`);
    }
  }

  return { help: false, updatePreviews };
}

function showHelp() {
  console.log(`Usage: node scripts/validate_templates.mjs [--update-previews]

Validates all five bundled resume templates. With --update-previews, rewrites
the five individual PNG previews and then opens and captures the gallery.`);
}

async function loadPlaywright() {
  try {
    return await import('playwright');
  } catch (importError) {
    // NODE_PATH is useful in hermetic runners that provide Playwright globally.
    try {
      return createRequire(import.meta.url)('playwright');
    } catch {
      throw new Error(
        `Playwright is required. Install this skill's dev dependencies before validation.\n${importError.message}`,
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
        `Unable to launch Chromium. Install it with "npx playwright install chromium".\n` +
          `Bundled browser: ${bundledError.message}\nChrome channel: ${channelError.message}`,
      );
    }
  }
}

function executableAvailable(command) {
  const probe = spawnSync(command, ['-v'], { encoding: 'utf8' });
  if (probe.error?.code === 'ENOENT') return false;
  if (probe.error) throw probe.error;
  return true;
}

function pythonWithPypdf() {
  const candidates = [process.env.PYTHON_EXECUTABLE, 'python3'].filter(Boolean);
  for (const candidate of candidates) {
    const probe = spawnSync(candidate, ['-c', 'import pypdf'], { encoding: 'utf8' });
    if (!probe.error && probe.status === 0) return candidate;
  }
  return null;
}

function pushCheck(issues, condition, message) {
  if (!condition) issues.push(message);
}

function closeTo(actual, expected, tolerance) {
  return Number.isFinite(actual) && Math.abs(actual - expected) <= tolerance;
}

function formatNumber(value, digits = 1) {
  return Number.isFinite(value) ? value.toFixed(digits) : 'n/a';
}

async function sha256(path) {
  const content = await readFile(path);
  return createHash('sha256').update(content).digest('hex');
}

async function expectedPreviewState() {
  const templates = {};
  for (const config of TEMPLATE_CONFIGS) {
    templates[config.id] = await sha256(join(TEMPLATE_DIR, config.file));
  }
  return {
    schema_version: 1,
    source_sha256: {
      templates,
      gallery: await sha256(GALLERY_PATH),
    },
  };
}

async function validatePreviewState() {
  try {
    const actual = JSON.parse(await readFile(PREVIEW_STATE_PATH, 'utf8'));
    const expected = await expectedPreviewState();
    return JSON.stringify(actual) === JSON.stringify(expected)
      ? []
      : ['preview manifest is stale; run npm run update:previews'];
  } catch (error) {
    return [`preview manifest is missing or invalid: ${error.message}`];
  }
}

async function blockRemoteRequests(page, remoteRequests) {
  await page.route(/^https?:\/\//i, async (route) => {
    remoteRequests.add(route.request().url());
    await route.abort('blockedbyclient');
  });
}

async function waitForFonts(page) {
  await page.evaluate(async () => {
    if (document.fonts?.ready) await document.fonts.ready;
  });
}

async function measureTemplate(page, config) {
  return page.evaluate(
    ({ photoSelector, requiredPlaceholders }) => {
      const pages = [...document.querySelectorAll('.resume-page')];
      const resumePage = pages[0] ?? null;
      if (!resumePage) return { pageCount: 0 };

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

      const pageRect = resumePage.getBoundingClientRect();
      const photoElements = [...resumePage.querySelectorAll(photoSelector)];
      const photoRect = photoElements[0]?.getBoundingClientRect() ?? null;
      const visibleText = resumePage.innerText;
      const placeholderPresence = Object.fromEntries(
        requiredPlaceholders.map((placeholder) => [placeholder, visibleText.includes(placeholder)]),
      );

      let meaningfulBottom = pageRect.top;
      let meaningfulCharacters = 0;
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
        const textRects = [...range.getClientRects()].filter(
          (rect) =>
            rect.width > 0 &&
            rect.height > 0 &&
            rect.right > pageRect.left &&
            rect.left < pageRect.right &&
            rect.bottom > pageRect.top &&
            rect.top < pageRect.bottom,
        );
        if (!textRects.length) continue;

        meaningfulCharacters += text.replace(/\s/gu, '').length;
        for (const rect of textRects) meaningfulBottom = Math.max(meaningfulBottom, rect.bottom);
      }

      return {
        pageCount: pages.length,
        templateId: resumePage.dataset.templateId ?? '',
        pixelsPerMillimetre,
        page: {
          widthMm: pageRect.width / pixelsPerMillimetre,
          heightMm: pageRect.height / pixelsPerMillimetre,
          clientWidth: resumePage.clientWidth,
          clientHeight: resumePage.clientHeight,
          scrollWidth: resumePage.scrollWidth,
          scrollHeight: resumePage.scrollHeight,
        },
        photoCount: photoElements.length,
        photo: photoRect
          ? {
              widthMm: photoRect.width / pixelsPerMillimetre,
              heightMm: photoRect.height / pixelsPerMillimetre,
            }
          : null,
        occupancy: (meaningfulBottom - pageRect.top) / pageRect.height,
        meaningfulCharacters,
        placeholderPresence,
      };
    },
    { photoSelector: config.photoSelector, requiredPlaceholders: COMMON_PLACEHOLDERS },
  );
}

function inspectPdfWithPdfinfo(pdfPath, issues) {
  const result = spawnSync('pdfinfo', [pdfPath], { encoding: 'utf8', maxBuffer: 4 * 1024 * 1024 });
  if (result.error) {
    issues.push(`pdfinfo failed to start: ${result.error.message}`);
    return null;
  }
  if (result.status !== 0) {
    issues.push(`pdfinfo exited with status ${result.status}: ${(result.stderr || '').trim()}`);
    return null;
  }

  const pagesMatch = result.stdout.match(/^Pages:\s+(\d+)\s*$/mi);
  const sizeMatch = result.stdout.match(
    /^Page size:\s+([\d.]+)\s+x\s+([\d.]+)\s+pts(?:\s+\([^)]*\))?\s*$/mi,
  );
  const pages = pagesMatch ? Number.parseInt(pagesMatch[1], 10) : Number.NaN;
  const widthPoints = sizeMatch ? Number.parseFloat(sizeMatch[1]) : Number.NaN;
  const heightPoints = sizeMatch ? Number.parseFloat(sizeMatch[2]) : Number.NaN;
  const expectedWidthPoints = (A4_MM.width / 25.4) * 72;
  const expectedHeightPoints = (A4_MM.height / 25.4) * 72;

  pushCheck(issues, pages === 1, `PDF has ${Number.isFinite(pages) ? pages : 'unknown'} pages, expected 1`);
  pushCheck(
    issues,
    closeTo(widthPoints, expectedWidthPoints, 3) && closeTo(heightPoints, expectedHeightPoints, 3),
    `PDF page is ${formatNumber(widthPoints)} x ${formatNumber(heightPoints)} pt, expected portrait A4`,
  );

  return { pages, widthPoints, heightPoints };
}

function inspectPdfWithQpdf(pdfPath, issues) {
  const result = spawnSync('qpdf', ['--check', pdfPath], {
    encoding: 'utf8',
    maxBuffer: 4 * 1024 * 1024,
  });
  if (result.error) {
    issues.push(`qpdf failed to start: ${result.error.message}`);
    return false;
  }
  if (result.status !== 0) {
    issues.push(`qpdf structure check exited with status ${result.status}`);
    return false;
  }
  return true;
}

function validateExtractedPdfText(extracted, issues, config) {
  const normalized = extracted.replace(/\s/gu, '');
  const nonWhitespaceCharacters = normalized.length;
  pushCheck(
    issues,
    nonWhitespaceCharacters >= 200,
    `PDF text layer has only ${nonWhitespaceCharacters} non-whitespace characters`,
  );
  pushCheck(
    issues,
    normalized.includes(config.glyphProbe.replace(/\s/gu, '')),
    `PDF text layer is missing the declared locale glyph probe (${config.glyphProbe.length} characters)`,
  );
  pushCheck(
    issues,
    normalized.includes('CandidateName') && normalized.includes('candidate@example.invalid'),
    'PDF text layer is missing expected fictional identity placeholders',
  );
  return { nonWhitespaceCharacters };
}

function inspectPdfText(pdfPath, issues, config) {
  const result = spawnSync('pdftotext', ['-layout', pdfPath, '-'], {
    encoding: 'utf8',
    maxBuffer: 16 * 1024 * 1024,
  });
  if (result.error) {
    issues.push(`pdftotext failed to start: ${result.error.message}`);
    return null;
  }
  if (result.status !== 0) {
    issues.push(`pdftotext exited with status ${result.status}: ${(result.stderr || '').trim()}`);
    return null;
  }

  return validateExtractedPdfText(result.stdout, issues, config);
}

function inspectPdfTextWithPypdf(pdfPath, issues, config, pythonExecutable) {
  const program = [
    'import sys',
    'from pypdf import PdfReader',
    'reader = PdfReader(sys.argv[1])',
    'print("\\n".join((page.extract_text() or "") for page in reader.pages))',
  ].join('; ');
  const result = spawnSync(pythonExecutable, ['-c', program, pdfPath], {
    encoding: 'utf8',
    maxBuffer: 16 * 1024 * 1024,
  });
  if (result.error) {
    issues.push(`pypdf extraction failed to start: ${result.error.message}`);
    return null;
  }
  if (result.status !== 0) {
    issues.push(`pypdf extraction exited with status ${result.status}`);
    return null;
  }
  return validateExtractedPdfText(result.stdout, issues, config);
}

async function validateTemplate(browser, config, temporaryDirectory, optionalTools) {
  const issues = [];
  const templatePath = join(TEMPLATE_DIR, config.file);
  const templateUrl = pathToFileURL(templatePath).href;
  const source = await readFile(templatePath, 'utf8');
  const context = await browser.newContext({
    viewport: { width: 1200, height: 1400 },
    deviceScaleFactor: 1,
  });
  const page = await context.newPage();
  const allRequests = [];
  const remoteRequests = new Set();
  let measurements = null;
  let pdfinfo = null;
  let pdfText = null;

  page.on('request', (request) => allRequests.push(request.url()));
  page.on('pageerror', (error) => issues.push(`browser error: ${error.message}`));
  await blockRemoteRequests(page, remoteRequests);

  try {
    await page.emulateMedia({ media: 'screen' });
    await page.goto(templateUrl, { waitUntil: 'networkidle' });
    await waitForFonts(page);

    const subresourceRequests = allRequests.filter(
      (url) => url !== templateUrl && !/^(?:data|blob|about):/i.test(url),
    );
    pushCheck(
      issues,
      remoteRequests.size === 0,
      `attempted HTTP(S) requests: ${[...remoteRequests].join(', ')}`,
    );
    pushCheck(
      issues,
      subresourceRequests.length === 0,
      `not self-contained; requested subresources: ${[...new Set(subresourceRequests)].join(', ')}`,
    );
    pushCheck(
      issues,
      !/(?:@import\s+|url\(\s*["']?)https?:\/\//iu.test(source),
      'contains a remote CSS import or URL',
    );

    measurements = await measureTemplate(page, config);
    pushCheck(issues, measurements.pageCount === 1, `found ${measurements.pageCount} .resume-page elements`);

    if (measurements.pageCount > 0) {
      pushCheck(
        issues,
        measurements.templateId === config.id,
        `.resume-page data-template-id is "${measurements.templateId}", expected "${config.id}"`,
      );
      pushCheck(
        issues,
        closeTo(measurements.page.widthMm, A4_MM.width, 1) &&
          closeTo(measurements.page.heightMm, A4_MM.height, 1),
        `.resume-page is ${formatNumber(measurements.page.widthMm)} x ${formatNumber(
          measurements.page.heightMm,
        )} mm, expected approximately 210 x 297 mm`,
      );
      pushCheck(
        issues,
        measurements.page.scrollWidth <= measurements.page.clientWidth + 1 &&
          measurements.page.scrollHeight <= measurements.page.clientHeight + 1,
        `.resume-page scroll size ${measurements.page.scrollWidth} x ${measurements.page.scrollHeight} px ` +
          `exceeds client size ${measurements.page.clientWidth} x ${measurements.page.clientHeight} px`,
      );
      pushCheck(issues, measurements.photoCount === 1, `found ${measurements.photoCount} photo slots`);

      if (measurements.photo) {
        pushCheck(
          issues,
          closeTo(measurements.photo.widthMm, PHOTO_MM.width, 1) &&
            closeTo(measurements.photo.heightMm, PHOTO_MM.height, 1),
          `photo slot is ${formatNumber(measurements.photo.widthMm)} x ${formatNumber(
            measurements.photo.heightMm,
          )} mm, expected approximately 25 x 33 mm`,
        );
      }

      pushCheck(
        issues,
        measurements.meaningfulCharacters >= 200,
        `only ${measurements.meaningfulCharacters} meaningful visible characters were found`,
      );
      for (const [placeholder, present] of Object.entries(measurements.placeholderPresence)) {
        pushCheck(issues, present, `missing visible fictional placeholder: ${placeholder}`);
      }

      if (config.compact) {
        pushCheck(
          issues,
          measurements.occupancy >= config.occupancy.min &&
            measurements.occupancy <= config.occupancy.max,
          `meaningful content occupancy is ${formatNumber(measurements.occupancy * 100)}%, ` +
            `expected ${formatNumber(config.occupancy.min * 100, 0)}%-${formatNumber(
              config.occupancy.max * 100,
              0,
            )}%`,
        );
      }
    }

    await page.emulateMedia({ media: 'print' });
    const pdfPath = join(temporaryDirectory, `${config.id}.pdf`);
    await page.pdf({
      path: pdfPath,
      format: 'A4',
      preferCSSPageSize: true,
      printBackground: true,
      displayHeaderFooter: false,
      margin: { top: '0mm', right: '0mm', bottom: '0mm', left: '0mm' },
    });

    const pdfStats = await stat(pdfPath);
    const pdfHeader = (await readFile(pdfPath)).subarray(0, 5).toString('ascii');
    pushCheck(issues, pdfStats.size > 1024 && pdfHeader === '%PDF-', 'Playwright did not create a valid PDF');

    if (optionalTools.pdfinfo) pdfinfo = inspectPdfWithPdfinfo(pdfPath, issues);
    if (optionalTools.qpdf) inspectPdfWithQpdf(pdfPath, issues);
    if (optionalTools.pdftotext) {
      pdfText = inspectPdfText(pdfPath, issues, config);
    } else if (optionalTools.pypdfPython) {
      pdfText = inspectPdfTextWithPypdf(
        pdfPath,
        issues,
        config,
        optionalTools.pypdfPython,
      );
    }
  } catch (error) {
    issues.push(error.message);
  } finally {
    await context.close();
  }

  return { config, issues, measurements, pdfinfo, pdfText };
}

async function validatePhotoRemoval(browser, config, temporaryDirectory, pythonExecutable) {
  const issues = [];
  const outputPath = join(temporaryDirectory, `${config.id}-no-photo.html`);
  const command = spawnSync(
    pythonExecutable,
    [
      join(SCRIPT_DIR, 'new_resume.py'),
      '--template',
      config.id,
      '--output',
      outputPath,
      '--locale',
      config.id === 'classic-professional' || config.id === 'civic-slate' ? 'zh-CN' : 'en',
      '--photo',
      'remove',
    ],
    { encoding: 'utf8' },
  );
  if (command.error || command.status !== 0) {
    issues.push(`new_resume.py failed for no-photo derivative (status=${command.status ?? 'unknown'})`);
    return { config, issues, measurements: null };
  }

  const context = await browser.newContext({ viewport: { width: 1200, height: 1400 } });
  const page = await context.newPage();
  const remoteRequests = new Set();
  await blockRemoteRequests(page, remoteRequests);
  try {
    await page.goto(pathToFileURL(outputPath).href, { waitUntil: 'networkidle' });
    await waitForFonts(page);
    const measurements = await page.evaluate((gridSelector) => {
      const resumePage = document.querySelector('.resume-page');
      const grid = resumePage?.querySelector(gridSelector);
      const visibleChildren = grid
        ? [...grid.children].filter((child) => getComputedStyle(child).display !== 'none').length
        : 0;
      const gridColumns = grid
        ? getComputedStyle(grid).gridTemplateColumns.split(/\s+/u).filter(Boolean).length
        : 0;
      return {
        photoPolicy: resumePage?.dataset.photo ?? '',
        photoSlots: resumePage?.querySelectorAll('.photo,.photo-slot').length ?? 0,
        containsPhotoText: resumePage?.innerText.includes('PHOTO') ?? false,
        overflow:
          !resumePage ||
          resumePage.scrollWidth > resumePage.clientWidth + 1 ||
          resumePage.scrollHeight > resumePage.clientHeight + 1,
        gridFound: Boolean(grid),
        visibleChildren,
        gridColumns,
      };
    }, config.photoRemovalGridSelector);

    pushCheck(issues, remoteRequests.size === 0, 'no-photo derivative attempted a remote request');
    pushCheck(issues, measurements.photoPolicy === 'removed', 'derived data-photo policy is not removed');
    pushCheck(issues, measurements.photoSlots === 0, 'photo element remains in no-photo derivative');
    pushCheck(issues, !measurements.containsPhotoText, 'PHOTO placeholder text remains after removal');
    pushCheck(issues, !measurements.overflow, 'no-photo derivative overflows its page');
    pushCheck(issues, measurements.gridFound, 'photo-removal grid selector was not found');
    pushCheck(
      issues,
      measurements.gridColumns === measurements.visibleChildren,
      `header grid has ${measurements.gridColumns} columns for ${measurements.visibleChildren} visible children`,
    );
    return { config, issues, measurements };
  } catch (error) {
    issues.push(error.message);
    return { config, issues, measurements: null };
  } finally {
    await context.close();
  }
}

async function updatePreviews(browser) {
  await mkdir(PREVIEW_DIR, { recursive: true });
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1400 },
    deviceScaleFactor: 1,
  });

  try {
    for (const config of TEMPLATE_CONFIGS) {
      const page = await context.newPage();
      const remoteRequests = new Set();
      await blockRemoteRequests(page, remoteRequests);
      await page.emulateMedia({ media: 'screen' });
      await page.goto(pathToFileURL(join(TEMPLATE_DIR, config.file)).href, { waitUntil: 'networkidle' });
      await waitForFonts(page);
      if (remoteRequests.size) {
        throw new Error(`${config.id} attempted HTTP(S) requests while updating its preview`);
      }
      await page.locator('.resume-page').screenshot({
        path: join(PREVIEW_DIR, `${config.id}.png`),
        animations: 'disabled',
      });
      await page.close();
    }

    const galleryPage = await context.newPage();
    const galleryRemoteRequests = new Set();
    await blockRemoteRequests(galleryPage, galleryRemoteRequests);
    await galleryPage.setViewportSize({ width: 1440, height: 1000 });
    await galleryPage.goto(pathToFileURL(GALLERY_PATH).href, { waitUntil: 'networkidle' });
    await waitForFonts(galleryPage);
    await galleryPage.waitForFunction(
      (expectedImages) =>
        document.querySelectorAll('img.preview').length === expectedImages &&
        [...document.querySelectorAll('img.preview')].every(
          (image) => image.complete && image.naturalWidth > 0 && image.naturalHeight > 0,
        ),
      TEMPLATE_CONFIGS.length,
    );
    if (galleryRemoteRequests.size) throw new Error('gallery attempted HTTP(S) requests');
    await galleryPage.screenshot({
      path: join(PREVIEW_DIR, 'gallery.png'),
      fullPage: true,
      animations: 'disabled',
    });
    await galleryPage.close();
    await writeFile(
      PREVIEW_STATE_PATH,
      `${JSON.stringify(await expectedPreviewState(), null, 2)}\n`,
      'utf8',
    );
  } finally {
    await context.close();
  }
}

function printResult(result, optionalTools) {
  if (result.issues.length) {
    console.error(`FAIL ${result.config.id}`);
    for (const issue of result.issues) console.error(`  - ${issue}`);
    return;
  }

  const measurements = result.measurements;
  const details = [
    `${formatNumber(measurements.page.widthMm)}x${formatNumber(measurements.page.heightMm)} mm`,
    `occupancy ${formatNumber(measurements.occupancy * 100)}%`,
    `photo ${formatNumber(measurements.photo.widthMm)}x${formatNumber(measurements.photo.heightMm)} mm`,
    'temporary PDF generated',
  ];
  if (optionalTools.pdfinfo) details.push('pdfinfo: one-page A4');
  if (optionalTools.qpdf) details.push('qpdf: valid structure');
  if (optionalTools.pdftotext || optionalTools.pypdfPython) {
    details.push(`text extraction: ${result.pdfText.nonWhitespaceCharacters} selectable characters`);
  }
  console.log(`PASS ${result.config.id} (${details.join('; ')})`);
}

async function main() {
  const options = parseArguments(process.argv.slice(2));
  if (options.help) {
    showHelp();
    return;
  }

  const optionalTools = {
    pdfinfo: executableAvailable('pdfinfo'),
    qpdf: executableAvailable('qpdf'),
    pdftotext: executableAvailable('pdftotext'),
    pypdfPython: null,
  };
  if (!optionalTools.pdftotext) optionalTools.pypdfPython = pythonWithPypdf();
  if (!optionalTools.pdfinfo) console.log('SKIP pdfinfo unavailable: PDF page-count/A4 metadata check');
  if (!optionalTools.qpdf) console.log('SKIP qpdf unavailable: PDF structure check');
  if (!optionalTools.pdftotext && !optionalTools.pypdfPython) {
    console.log('SKIP pdftotext and pypdf unavailable: selectable-text check');
  } else if (!optionalTools.pdftotext && optionalTools.pypdfPython) {
    console.log('INFO pdftotext unavailable: using local pypdf for selectable-text checks');
  }

  const { chromium } = await loadPlaywright();
  const { browser, source } = await launchBrowser(chromium);
  const temporaryDirectory = await mkdtemp(join(tmpdir(), 'resume-template-validator-'));
  console.log(`INFO browser: ${source}`);

  try {
    const previewIssues = options.updatePreviews ? [] : await validatePreviewState();
    const results = [];
    const noPhotoResults = [];
    for (const config of TEMPLATE_CONFIGS) {
      results.push(await validateTemplate(browser, config, temporaryDirectory, optionalTools));
      noPhotoResults.push(
        await validatePhotoRemoval(
          browser,
          config,
          temporaryDirectory,
          process.env.PYTHON_EXECUTABLE || 'python3',
        ),
      );
    }
    for (const result of results) printResult(result, optionalTools);
    for (const result of noPhotoResults) {
      if (result.issues.length) {
        console.error(`FAIL ${result.config.id} no-photo derivative`);
        for (const issue of result.issues) console.error(`  - ${issue}`);
      } else {
        console.log(`PASS ${result.config.id} no-photo derivative (slot removed; header rebalanced)`);
      }
    }

    for (const issue of previewIssues) console.error(`FAIL previews\n  - ${issue}`);
    if (!previewIssues.length && !options.updatePreviews) {
      console.log('PASS preview manifest matches template and gallery sources');
    }

    const failures = results.filter((result) => result.issues.length > 0);
    const noPhotoFailures = noPhotoResults.filter((result) => result.issues.length > 0);
    if (failures.length || noPhotoFailures.length || previewIssues.length) {
      process.exitCode = 1;
      return;
    }

    if (options.updatePreviews) {
      await updatePreviews(browser);
      console.log(`PASS updated ${TEMPLATE_CONFIGS.length} template previews and gallery.png`);
    }
  } finally {
    await browser.close();
    await rm(temporaryDirectory, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error(`FAIL ${error.message}`);
  process.exitCode = 1;
});
