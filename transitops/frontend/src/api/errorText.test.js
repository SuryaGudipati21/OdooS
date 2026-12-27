import { test } from "node:test";
import assert from "node:assert/strict";
import { errorText } from "./errorText.js";

test("a broken rule already comes as text", () => {
    assert.equal(errorText("Only Draft trips can be dispatched"), "Only Draft trips can be dispatched");
});

test("wrong input names the field and says what is wrong", () => {
    const detail = [{ type: "greater_than", loc: ["body", "cargo_weight"], msg: "Input should be greater than 0", input: -5 }];
    assert.equal(errorText(detail), "Cargo weight: Input should be greater than 0");
});

test("two wrong fields become two sentences", () => {
    const detail = [
        { loc: ["body", "cargo_weight"], msg: "Input should be greater than 0" },
        { loc: ["body", "planned_distance"], msg: "Input should be a valid number" },
    ];
    assert.equal(errorText(detail),
        "Cargo weight: Input should be greater than 0. Planned distance: Input should be a valid number");
});

test("an answer without an explanation stays empty, so the page shows its own message", () => {
    assert.equal(errorText(undefined), undefined);
});
