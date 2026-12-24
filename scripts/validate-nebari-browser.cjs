#!/usr/bin/env node

const fs = require("fs");
const path = require("path");
const { chromium, request } = require("playwright");

const baseDomain = process.env.NEBARI_BASE_DOMAIN || "";
if (!baseDomain && !(process.env.NEBARI_BASE_URL && process.env.AIRFLOW_URL && process.env.MARQUEZ_URL)) {
  console.error("Set NEBARI_BASE_DOMAIN, or set NEBARI_BASE_URL, AIRFLOW_URL, and MARQUEZ_URL.");
  process.exit(2);
}
const baseUrl = process.env.NEBARI_BASE_URL || `https://${baseDomain}/`;
const airflowUrl = process.env.AIRFLOW_URL || `https://airflow.${baseDomain}/`;
const marquezUrl = process.env.MARQUEZ_URL || `https://lineage.${baseDomain}/`;
const expectedMarquezText = process.env.EXPECT_MARQUEZ_TEXT || "";
const expectLandingHealthy = process.env.EXPECT_LANDING_HEALTHY === "true";
const skipLanding = process.env.SKIP_LANDING === "true";
const expectedMarquezAuthUrl = process.env.EXPECT_MARQUEZ_AUTH_URL || "";
const landingHealthTimeoutSeconds = Number(process.env.LANDING_HEALTH_TIMEOUT_SECONDS || "120");
const airflowUsername = process.env.AIRFLOW_USERNAME || "";
const airflowPassword = process.env.AIRFLOW_PASSWORD || "";
const artifactDir =
  process.env.ARTIFACT_DIR ||
  path.join("/tmp", "nebari-pack-validation", new Date().toISOString().replace(/[:.]/g, "-"));
const storageStatePath = process.env.STORAGE_STATE || "";

function credentials() {
  const username = process.env.KEYCLOAK_USERNAME || process.env.KEYCLOAK_USER || "";
  const password = process.env.KEYCLOAK_PASSWORD || process.env.KEYCLOAK_PASS || "";
  if (!username || !password) {
    console.error("Set KEYCLOAK_USERNAME and KEYCLOAK_PASSWORD for browser validation.");
    process.exit(2);
  }

  return {
    username,
    password,
  };
}

async function bodyText(page) {
  return page.locator("body").innerText({ timeout: 5000 }).catch(() => "");
}

async function fillKeycloakLogin(page, creds) {
  const username = page.locator('input[name="username"], input#username').first();
  const password = page.locator('input[name="password"], input#password').first();
  if (!(await username.count()) || !(await password.count())) {
    return false;
  }

  await username.fill(creds.username);
  await password.fill(creds.password);
  await page.locator('input[type="submit"], button[type="submit"], button:has-text("Sign In")').first().click();
  await page.waitForLoadState("domcontentloaded", { timeout: 30000 }).catch(() => {});
  return true;
}

async function completeKeycloakIfPresent(page, creds) {
  for (let i = 0; i < 6; i += 1) {
    await page.waitForTimeout(1000);
    const title = await page.title().catch(() => "");
    const looksLikeKeycloak = page.url().includes("/realms/") || page.url().includes("keycloak.") || /Keycloak/i.test(title);
    if (!looksLikeKeycloak) {
      return;
    }
    const filled = await fillKeycloakLogin(page, creds);
    if (!filled) {
      return;
    }
  }
}

async function completeAirflowLocalLoginIfConfigured(page) {
  if (!airflowUsername || !airflowPassword) {
    return false;
  }

  const username = page.locator('input[name="username"], input#username').first();
  const password = page.locator('input[name="password"], input#password').first();
  if (!(await username.count()) || !(await password.count())) {
    return false;
  }

  await username.fill(airflowUsername);
  await password.fill(airflowPassword);
  await page.locator('input[type="submit"], button[type="submit"], button:has-text("Sign In")').first().click();
  await page.waitForLoadState("domcontentloaded", { timeout: 30000 }).catch(() => {});
  return true;
}

async function capture(page, name, logs) {
  const screenshot = path.join(artifactDir, `${name}.png`);
  await page.screenshot({ path: screenshot, fullPage: true });
  return {
    name,
    title: await page.title().catch(() => ""),
    url: page.url(),
    text: (await bodyText(page)).replace(/\s+/g, " ").trim(),
    screenshot,
    logs: [...logs],
  };
}

function attachLogging(page, logs) {
  page.on("console", (msg) => {
    if (["error", "warning"].includes(msg.type())) {
      logs.push({ type: msg.type(), text: msg.text().slice(0, 600) });
    }
  });
  page.on("pageerror", (err) => logs.push({ type: "pageerror", text: String(err.message || err).slice(0, 600) }));
  page.on("response", (resp) => {
    if (resp.status() >= 400) {
      logs.push({ type: "http", text: `${resp.status()} ${resp.url()}`.slice(0, 600) });
    }
  });
}

async function waitPastRateLimit(page, url, creds, authenticate) {
  for (let attempt = 0; attempt < 3; attempt += 1) {
    const text = await bodyText(page);
    if (!/Too Many Requests|rate limit|5 per 40 second/i.test(text)) {
      return;
    }

    await page.waitForTimeout(45000);
    await page.goto(url, { waitUntil: "domcontentloaded", timeout: 60000 });
    await completeKeycloakIfPresent(page, creds);
    if (authenticate) {
      await authenticate();
    }
  }
}

function assertIncludes(result, patterns) {
  const haystack = `${result.title}\n${result.url}\n${result.text}`;
  const missing = patterns.filter((pattern) => !pattern.test(haystack));
  if (missing.length > 0) {
    throw new Error(`${result.name} did not include expected text: ${missing.map(String).join(", ")}`);
  }
}

async function waitForLandingHealth(page) {
  const deadline = Date.now() + landingHealthTimeoutSeconds * 1000;
  const healthyPatterns = [/Airflow[\s\S]{0,200}Healthy/i, /Marquez[\s\S]{0,200}Healthy/i];

  while (Date.now() < deadline) {
    const text = await bodyText(page);
    if (healthyPatterns.every((pattern) => pattern.test(text))) {
      return;
    }

    await page.waitForTimeout(10000);
    await page.reload({ waitUntil: "domcontentloaded", timeout: 60000 }).catch(() => {});
  }

  const text = (await bodyText(page)).replace(/\s+/g, " ").trim();
  throw new Error(`Landing page did not show Airflow and Marquez as Healthy within ${landingHealthTimeoutSeconds}s: ${text}`);
}

async function validateLanding(context, creds) {
  const page = await context.newPage();
  const logs = [];
  attachLogging(page, logs);
  await page.goto(baseUrl, { waitUntil: "domcontentloaded", timeout: 60000 });
  await completeKeycloakIfPresent(page, creds);
  await page.waitForTimeout(5000);
  if (expectLandingHealthy) {
    await waitForLandingHealth(page);
  }
  const result = await capture(page, "landing", logs);
  assertIncludes(result, [/Nebari|Launchpad/i, /Airflow/i, /Marquez/i]);
  await page.close();
  return result;
}

async function validateAirflow(context, creds) {
  const page = await context.newPage();
  const logs = [];
  attachLogging(page, logs);
  await page.goto(airflowUrl, { waitUntil: "domcontentloaded", timeout: 60000 });
  await completeKeycloakIfPresent(page, creds);

  const authenticate = async () => {
    await completeKeycloakIfPresent(page, creds);
    const text = await bodyText(page);
    if (/Sign In with keycloak/i.test(text)) {
      await page.getByText("Sign In with keycloak", { exact: false }).first().click();
      await page.waitForLoadState("domcontentloaded", { timeout: 30000 }).catch(() => {});
      await completeKeycloakIfPresent(page, creds);
    }
    await completeAirflowLocalLoginIfConfigured(page);
  };

  await authenticate();
  await waitPastRateLimit(page, airflowUrl, creds, authenticate);
  let result;
  try {
    await page.locator('a[data-testid="nav-dags-link"]').waitFor({ timeout: 30000 });
  } finally {
    result = await capture(page, "airflow", logs);
    await page.close();
  }
  return result;
}

async function assertSignInRequired(url, authUrl) {
  const api = await request.newContext({ ignoreHTTPSErrors: true });
  try {
    const response = await api.get(url, { maxRedirects: 0 });
    const status = response.status();
    const location = response.headers().location?.split(/[?#]/, 1)[0];
    const redirectsToKeycloak = [301, 302, 303, 307, 308].includes(status) && location === authUrl;
    if (status !== 401 && !redirectsToKeycloak) {
      throw new Error(
        `Anonymous ${url} returned ${status} ${location || "without Location"}, expected 401 or redirect to ${authUrl}`,
      );
    }
  } finally {
    await api.dispose();
  }
}

async function validateMarquez(context, creds) {
  const page = await context.newPage();
  const logs = [];
  attachLogging(page, logs);
  await page.goto(marquezUrl, { waitUntil: "domcontentloaded", timeout: 60000 });
  await completeKeycloakIfPresent(page, creds);
  await page.waitForTimeout(10000);
  const result = await capture(page, "marquez", logs);
  assertIncludes(result, [/Marquez|DataOps/i, /Jobs/i, /Datasets/i]);
  if (expectedMarquezText) {
    assertIncludes(result, [new RegExp(expectedMarquezText.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "i")]);
  }
  await page.close();
  return result;
}

(async () => {
  fs.mkdirSync(artifactDir, { recursive: true });
  const results = [];
  const reportPath = path.join(artifactDir, "report.json");
  let browser;

  const writeReport = (status, err) => {
    const report = {
      status,
      baseUrl,
      airflowUrl,
      marquezUrl,
      artifactDir,
      results: results.map((result) => ({
        ...result,
        text: result.text.slice(0, 1000),
      })),
    };
    if (err) {
      report.error = {
        message: err.message || String(err),
        stack: err.stack || "",
      };
    }
    fs.writeFileSync(reportPath, `${JSON.stringify(report, null, 2)}\n`);
  };

  try {
    const creds = credentials();
    browser = await chromium.launch({ headless: true });
    const context = await browser.newContext({
      ignoreHTTPSErrors: true,
      timezoneId: process.env.PLAYWRIGHT_TIMEZONE || "America/New_York",
      viewport: { width: 1440, height: 900 },
    });

    if (!skipLanding) {
      results.push(await validateLanding(context, creds));
      if (storageStatePath) await context.storageState({ path: storageStatePath });
    }
    results.push(await validateAirflow(context, creds));
    if (storageStatePath) await context.storageState({ path: storageStatePath });
    if (expectedMarquezAuthUrl) await assertSignInRequired(marquezUrl, expectedMarquezAuthUrl);
    results.push(await validateMarquez(context, creds));

    await browser.close();
    browser = undefined;
    writeReport("ok");
    console.log(JSON.stringify({ status: "ok", artifactDir, reportPath }, null, 2));
  } catch (err) {
    writeReport("failed", err);
    throw err;
  } finally {
    if (browser) {
      await browser.close().catch(() => {});
    }
  }
})().catch((err) => {
  console.error(err.stack || err.message || String(err));
  process.exit(1);
});
