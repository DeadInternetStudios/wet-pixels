#!/usr/bin/env node
// Optional offline Chrome test for the first-room stage exported by the CLI.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const {join, resolve} = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright-core");

async function verify(file, output) {
    await fs.mkdir(output);
    const browser = await chromium.launch({
        ...(process.env.CHROME ? {executablePath: process.env.CHROME} : {channel: "chrome"}),
        headless: true,
        args: ["--enable-gpu", "--disable-background-networking"],
    });
    try {
        const page = await browser.newPage({offline: true, viewport: {width: 800, height: 480}});
        const errors = [];
        const target = pathToFileURL(resolve(file)).href;
        page.on("pageerror", error => errors.push(error.message));
        page.on("console", event => {
            if (event.type() === "error" || /SCRIPT ERROR|SHADER ERROR|^ERROR:/i.test(event.text())) {
                errors.push(event.text());
            }
        });
        page.on("request", request => {
            if (request.url() !== target && !/^(blob|data):/.test(request.url())) {
                errors.push("Unexpected request " + request.url().slice(0, 100));
            }
        });
        await page.goto(target);
        await page.waitForFunction(() => document.getElementById("loading").hidden ||
            document.getElementById("progress").hidden);
        assert.equal(await page.locator("#loading").isVisible(), false, await page.locator("#status").textContent());
        const canvas = page.locator("#canvas");
        assert.deepEqual(await canvas.evaluate(c => [c.width, c.height]), [160, 96]);
        assert.deepEqual(await canvas.boundingBox(), {x: 0, y: 0, width: 800, height: 480});
        const draw = async () => {
            await page.evaluate(async () => {
                for (let i = 0; i < 5; i++) await new Promise(requestAnimationFrame);
            });
        };
        async function shot(name) {
            await draw();
            return canvas.screenshot({path: join(output, name + ".png")});
        }
        await draw();
        await page.keyboard.press("Space");
        await page.keyboard.press("d");
        await page.keyboard.press("s");
        const snow = await shot("snow");
        assert(snow.equals(await shot("held")), "Pause did not freeze the stage");
        for (const [name, x, y] of [["wick", 445, 335], ["wall", 150, 240], ["empty", 367, 45]]) {
            await page.mouse.move(x, y);
            await page.mouse.down();
            await page.mouse.move(650, 100, {steps: 3});
            await page.mouse.up();
            assert(snow.equals(await shot(name)), "Drag moved a fixed light at " + name);
        }
        await page.keyboard.down("Shift");
        await page.mouse.click(555, 422);
        const print = await shot("print");
        assert(!snow.equals(print), "No snow print after a step");
        // At 5× scale, the eave ends after native row 69. The street below it takes a print.
        await page.mouse.click(105, 69 * 5);
        assert(print.equals(await shot("shelter")), "A roofed step changed the ground");
        await page.mouse.click(105, 373);
        assert(!print.equals(await shot("street")), "No snow print on the pavement in front of the eave");
        await page.keyboard.up("Shift");
        await page.keyboard.press("r");
        const rain = await shot("rain");
        await page.keyboard.down("Shift");
        await page.mouse.move(260, 440);
        await page.mouse.down();
        await page.mouse.move(680, 443, {steps: 6});
        await page.mouse.up();
        await page.keyboard.up("Shift");
        const wake = await shot("wake");
        assert(!rain.equals(wake), "No water displacement after a sweep");
        await page.keyboard.press("n");
        assert(!wake.equals(await shot("night")), "Hour override did not reach the renderer");
        await page.keyboard.press("Space");
        assert(!(await shot("live-a")).equals(await shot("live-b")), "Playback failed to resume");
        await page.keyboard.press("Shift+?");
        assert(await page.locator("#help").isVisible(), "Help did not open");
        const notices = await page.locator("#help pre").textContent();
        assert.match(notices, /Godot Engine 4\.8-stable/);
        assert.match(notices, /Permission is hereby granted/);
        await page.keyboard.press("Escape");
        await page.setViewportSize({width: 657, height: 420});
        await draw();
        assert.deepEqual(await canvas.boundingBox(), {x: 8.5, y: 18, width: 640, height: 384});
        assert.deepEqual(errors, []);
        const result = {passed: true, chrome: browser.version(), bytes: (await fs.stat(file)).size};
        await fs.writeFile(join(output, "result.json"), JSON.stringify(result, null, 2) + "\n");
        console.log("Offline stage, controls, shelter, notices and resize passed in", output);
    } finally {
        await browser.close();
    }
}

if (process.argv.length !== 4) {
    console.error("Usage: node tools/verify_web.cjs room.html NEW_EVIDENCE_DIRECTORY");
    process.exitCode = 2;
} else {
    verify(process.argv[2], process.argv[3]).catch(error => {
        console.error(error);
        process.exitCode = 1;
    });
}
