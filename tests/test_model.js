const assert = require("assert")
const Model = require("../Model.js")

assert.deepStrictEqual(Model.splitCounts(2), [5, 5])
assert.deepStrictEqual(Model.splitCounts(3), [4, 3, 3])
assert.deepStrictEqual(Model.splitCounts(9), [2, 1, 1, 1, 1, 1, 1, 1, 1])
assert.deepStrictEqual(Model.splitCounts(1), [10])
assert.strictEqual(Model.splitCounts(3).reduce((a, b) => a + b, 0), 10)

const left = { name: "DP-4", identity: "desc:HYC", enabled: true, x: 0, y: 0, label: "HYC", mirror: "" }
const right = { name: "HDMI-A-1", identity: "desc:LG", enabled: true, x: 2560, y: 0, label: "LG", mirror: "" }
const plan = Model.workspacePlan([left, right], "desc:LG")
assert.strictEqual(plan[0].name, "HDMI-A-1")
assert.deepStrictEqual(plan[0].ids, [1, 2, 3, 4, 5])
assert.deepStrictEqual(plan[1].ids, [6, 7, 8, 9, 10])
assert.strictEqual(Model.workspaceRangeLabel(1, 5), "1–5")
assert.strictEqual(Model.workspaceId("3"), 3)
assert.strictEqual(Model.workspaceId("10"), 10)
assert.strictEqual(Model.workspaceId("11"), 11)
assert.strictEqual(Model.workspaceId("20"), 20)
assert.strictEqual(Model.workspaceId("99"), 99)
assert.strictEqual(Model.workspaceId("100"), 100)
assert.strictEqual(Model.workspaceId("500"), 500)
assert.strictEqual(Model.workspaceId("501"), 0)
assert.strictEqual(Model.workspaceId("0"), 0)
assert.strictEqual(Model.workspaceSlot(1), 1)
assert.strictEqual(Model.workspaceSlot(10), 10)
assert.strictEqual(Model.workspaceSlot(13), 3)
assert.strictEqual(Model.workspaceBlock(13), 1)
assert.strictEqual(Model.workspaceBarText({ labels: {} }, 13, false), "3")
assert.strictEqual(Model.workspaceBarText({ labels: {} }, 20, true), "0")
assert.strictEqual(Model.workspaceBarText({ labels: { "13": { name: "Code", icon: "\uF120" } } }, 13, true), "\uF120")
assert.strictEqual(Model.normalizeWorkspaceLabels({ labels: { "13": { name: "  Code  ", icon: "nope" }, "bad": { name: "x" } } }).labels["13"].name, "Code")
assert.strictEqual(Model.normalizeWorkspaceLabels({ labels: { "13": { name: "  Code  ", icon: "nope" } } }).labels["13"].icon, "")
assert.deepStrictEqual(Model.normalizeWorkspaceLabels({ labels: { length: 1e15 } }).labels, {})
assert.strictEqual(Model.monitorBlocks("1\tDP-3\tLG Electronics\n0\teDP-1\tSharp\n")["DP-3"], 1)
assert.strictEqual(Model.monitorBlocks("0\teDP-1\tSharp\n")["eDP-1"], 0)
assert.strictEqual(Model.workspaceId('1"; hl.dispatch(1)'), 0)
assert.strictEqual(Model.workspaceId("nope"), 0)
assert.strictEqual(Model.workspaceDigit(10), "0")
assert.strictEqual(Model.workspaceDigit(11), "11")
assert.strictEqual(Model.workspaceDigit(20), "20")
assert.strictEqual(Model.workspaceDigit("nope"), "")
assert.strictEqual(Model.workspaceRangeLabel(11, 20), "11–20")
assert.strictEqual(Model.clampWorkspaceTotal(20), 20)
assert.strictEqual(Model.clampWorkspaceTotal(0), 1)
assert.strictEqual(Model.clampWorkspaceTotal(999), 99)
assert.strictEqual(Model.defaultWorkspaceTotal(2), 20)
assert.strictEqual(Model.defaultWorkspaceTotal(3), 30)
assert.deepStrictEqual(Model.splitCounts(2, 20), [10, 10])
assert.deepStrictEqual(Model.workspacePlan([left, right], "desc:LG", 20)[0].ids, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
assert.deepStrictEqual(Model.workspacePlan([left, right], "desc:LG", 20)[1].ids, [11, 12, 13, 14, 15, 16, 17, 18, 19, 20])
assert.strictEqual(Model.layoutLabel("scroll"), "Scroll")
assert.strictEqual(Model.planForMonitor(plan, left).first, 6)

const careOff = Model.normalizeBarCare(null)
assert.strictEqual(careOff.enabled, false)
assert.strictEqual(careOff.dim, 45)
assert.strictEqual(Model.barOpacityFor(careOff, {}), 1)
assert.ok(Model.barOpacityFor({ enabled: true, dim: 40 }, {}) < 0.7)
assert.ok(Model.barOpacityFor({ enabled: true, dim: 40 }, { hovered: true }) === 1)
assert.ok(Model.barOpacityFor({ enabled: true, dim: 40, hoverLift: false }, { hovered: true }) < 1)
assert.strictEqual(Model.barOpacityFor({ enabled: true, dim: 100 }, {}), 0)
assert.strictEqual(Model.clampBarDim(140), 100)
assert.strictEqual(Model.clampNightlight(4000), 4000)
assert.strictEqual(Model.clampNightlight(80), 1500)
assert.strictEqual(Model.clampNightlight(9000), 6500)
assert.ok(Model.nightlightIsOn(4000))
assert.ok(!Model.nightlightIsOn(6500))
assert.ok(!Model.nightlightIsOn(6000))

const leaf = { parent: { parent: { moduleSlots: [{ opacity: 1 }, { opacity: 1 }], barHovered: false, barHidden: false, parent: null } } }
assert.strictEqual(Model.findHostBar(leaf).moduleSlots.length, 2)
assert.strictEqual(Model.findHostBar({ parent: null }), null)
assert.strictEqual(Model.findHostBar(null), null)
const slots = [{ opacity: 1 }, { opacity: 1 }]
assert.ok(Model.applyBarCare({ moduleSlots: slots, barHovered: false }, { enabled: true, dim: 40, hoverLift: true }))
assert.ok(slots[0].opacity < 0.7)
assert.ok(Model.applyBarCare({ moduleSlots: slots, barHovered: true }, { enabled: true, dim: 40, hoverLift: true }))
assert.strictEqual(slots[0].opacity, 1)
assert.ok(!Model.applyBarCare({ barHovered: false }, { enabled: true, dim: 40 }))
assert.ok(!Model.applyBarCare(null, { enabled: true, dim: 40 }))

const content = { opacity: 1, data: [] }
assert.ok(Model.applyBarCareToWindow({ contentItem: content }, { enabled: true, dim: 85, hoverLift: true }))
assert.ok(content.opacity < 0.2)
content.data = [{ hovered: true }]
assert.ok(Model.applyBarCareToWindow({ contentItem: content }, { enabled: true, dim: 85, hoverLift: true }))
assert.strictEqual(content.opacity, 1)
assert.ok(!Model.applyBarCareToWindow(null, { enabled: true, dim: 85 }))
assert.ok(!Model.applyBarCareToWindow({}, { enabled: true, dim: 85 }))
const held = { opacity: 0.15, data: [] }
assert.ok(Model.applyBarCareToWindow({ contentItem: held }, { enabled: true, dim: 85, hoverLift: true }, { hovered: false }))
assert.strictEqual(held.opacity, 0.15)
assert.ok(Model.opacityUnchanged({ opacity: 1 }, 1))
assert.ok(!Model.opacityUnchanged({ opacity: 1 }, 0.2))
const idleSlot = { opacity: 1 }
assert.ok(Model.applyBarCare({ moduleSlots: [idleSlot], barHovered: false }, { enabled: false, dim: 40 }))
assert.strictEqual(idleSlot.opacity, 1)
assert.strictEqual(Model.monitorTopologyKey(null), "")
assert.strictEqual(Model.monitorTopologyKey([]), "")
assert.strictEqual(Model.monitorTopologyKey([{ name: "DP-1" }, { name: "eDP-1" }]), "DP-1\neDP-1")
assert.strictEqual(Model.monitorTopologyKey({ values: [{ name: "HDMI-A-1" }, { name: "eDP-1" }] }), "HDMI-A-1\neDP-1")
assert.strictEqual(Model.monitorTopologyKey([{ name: "B" }, { name: "A" }]), "A\nB")
assert.strictEqual(Model.monitorTopologyKey([{ name: "" }, { name: "eDP-1" }]), "eDP-1")
assert.strictEqual(Model.formatScale(1.33), "1.33")
assert.strictEqual(Model.formatScale(1.5), "1.5")
assert.ok(Model.scaleIsSharp({ width: 3840, height: 2160 }, 1.25))
assert.ok(!Model.scaleIsSharp({ width: 1920, height: 1080 }, 1.4))
assert.ok(Model.hdrDescription({ hdrMode: 2, bitdepth: 10, cm: "hdr" }).indexOf("10-bit") >= 0)
assert.notStrictEqual(Model.defaultSdrPeak({ maxLuminance: 604, maxAvgLuminance: 604 }), 200)
assert.ok(Model.defaultSdrPeak({ maxLuminance: 604, maxAvgLuminance: 604 }) >= 400)
assert.strictEqual(Model.defaultSdrPeak({ maxAvgLuminance: 250 }), 250)
assert.ok(Model.scanoutLabel({ format: "XBGR2101010" }).indexOf("10-bit") >= 0)
assert.ok(Model.scanoutLabel({ format: "XBGR16161616F" }).indexOf("16-bit float") >= 0)

const row = [
  { name: "left", enabled: true, mode: "1920x1080", width: 1920, height: 1080, scale: 1, transform: 0, x: 0, y: 0, logicalW: 1920, logicalH: 1080 },
  { name: "right", enabled: true, mode: "1920x1080", width: 1920, height: 1080, scale: 1, transform: 0, x: 1920, y: 0, logicalW: 1920, logicalH: 1080 },
]
row[0].scale = 2
Model.reflowAfterResize(row, 0, 1920, 1080)
assert.strictEqual(row[0].logicalW, 960)
assert.strictEqual(row[1].x, 960)

function mon(name, x, y, w, h) {
  return { name: name, enabled: true, x: x, y: y, logicalW: w, logicalH: h }
}

const desk = [
  mon("bottom", 0, 800, 1920, 1080),
  mon("top", 200, 0, 1280, 800),
]

const alreadyCentered = Model.snapMove(desk, 1, 320, 0, 96)
assert.strictEqual(alreadyCentered.x, 320)
const aBitOff = Model.snapMove(desk, 1, 340, 0, 96)
assert.strictEqual(aBitOff.x, 320)
assert.strictEqual(aBitOff.guideX, 960)

const stayOff = Model.snapMove(desk, 1, 500, 0, 96)
assert.strictEqual(stayOff.x, 500)

const pair = [
  mon("left", 0, 0, 1920, 1080),
  mon("right", 1920, 150, 1280, 800),
]
const beside = Model.snapMove(pair, 1, 1920, 150, 96)
assert.strictEqual(beside.x, 1920)
assert.strictEqual(beside.y, 150)

const fallback = "#theme"
assert.strictEqual(Model.paintedBarColor(null, fallback), fallback)
assert.strictEqual(Model.paintedBarColor(undefined, fallback), fallback)
assert.strictEqual(
  Model.paintedBarColor({ barForeground: "#painted", foreground: "#plain" }, fallback),
  "#painted"
)
assert.strictEqual(Model.paintedBarColor({ foreground: "#plain" }, fallback), "#plain")
assert.strictEqual(Model.paintedBarColor({ barForeground: null, foreground: "#plain" }, fallback), "#plain")
assert.strictEqual(Model.paintedBarColor({}, fallback), fallback)

assert.strictEqual(Model.paintedBarBackground(null, fallback), fallback)
assert.strictEqual(Model.paintedBarBackground({ background: "#bg" }, fallback), "#bg")
assert.strictEqual(Model.paintedBarBackground({}, fallback), fallback)

const cleanDraft = [
  { name: "DP-2", identity: "msi", enabled: true, mode: "1920x1080@60", x: 2560, y: 0,
    scale: 1, transform: 0, resolutions: [{ id: "1920x1080", refreshes: [{ id: "1920x1080@60" }] }] },
  { name: "DP-3", identity: "asus", enabled: true, mode: "2560x1080@120", x: 0, y: 0,
    scale: 1, transform: 0, resolutions: [{ id: "2560x1080", refreshes: [{ id: "2560x1080@120" }] }] },
]
const reorderedAndRefreshed = JSON.parse(JSON.stringify(cleanDraft)).reverse()
reorderedAndRefreshed[0].focused = true
reorderedAndRefreshed[0].availableModes = ["noise"]
assert.ok(Model.sameLayout(cleanDraft, reorderedAndRefreshed))
assert.ok(Model.validLayout(cleanDraft))
const changedThenRestored = JSON.parse(JSON.stringify(cleanDraft))
changedThenRestored[0].mode = "1920x1080@75"
assert.ok(!Model.sameLayout(cleanDraft, changedThenRestored))
changedThenRestored[0].mode = "1920x1080@60"
assert.ok(Model.sameLayout(cleanDraft, changedThenRestored))
changedThenRestored[0].mode = "1920x1080@75"
assert.ok(!Model.validLayout(changedThenRestored))

const draftBase = JSON.parse(JSON.stringify(cleanDraft))
draftBase[0].refresh = 60
draftBase[0].focused = false
draftBase[1].refresh = 120
draftBase[1].focused = true
let draftState = Model.confirmedDraft(draftBase)
let selected = "msi"
selected = "asus"
assert.ok(!draftState.dirty, "changing selection alone is not an edit")

function editDraft(key, field, value) {
  const item = draftState.draft.find((m) => m.identity === key)
  item[field] = value
  draftState.dirty = !Model.sameLayout(draftState.original, draftState.draft)
}

editDraft("msi", "mode", "1920x1080@75")
assert.ok(draftState.dirty, "an edit marks the draft pending")
selected = "asus"
editDraft("asus", "scale", 1.25)
selected = "msi"
assert.strictEqual(draftState.draft.find((m) => m.identity === "msi").mode, "1920x1080@75",
  "switching back restores this output's own draft")
assert.strictEqual(draftState.draft.find((m) => m.identity === "asus").scale, 1.25,
  "another output keeps its independent draft")

editDraft("msi", "mode", "1920x1080@60")
assert.ok(draftState.dirty, "restoring one output leaves another output's edit pending")
editDraft("asus", "scale", 1)
assert.ok(!draftState.dirty, "restoring all originals clears pending state")

editDraft("msi", "mode", "1920x1080@75")
const eventSnapshot = JSON.parse(JSON.stringify(draftState.original)).reverse()
eventSnapshot[0].focused = false
eventSnapshot[0].availableModes = ["changed by refresh"]
eventSnapshot.find((m) => m.identity === "msi").focused = true
draftState = Model.reconcileDraft(draftState.original, draftState.draft, eventSnapshot)
assert.ok(draftState.dirty, "Hyprland refresh keeps the real edit pending")
assert.strictEqual(draftState.draft.find((m) => m.identity === "msi").mode, "1920x1080@75",
  "Hyprland refresh does not overwrite the edited value")
assert.strictEqual(draftState.draft.find((m) => m.identity === "msi").focused, true,
  "Hyprland refresh still updates unedited live metadata")

const previewSent = JSON.parse(JSON.stringify(draftState.draft))
const keptState = Model.confirmedDraft(previewSent)
assert.ok(!keptState.dirty, "Keep makes the adopted preview the new confirmed baseline")
assert.ok(Model.sameLayout(keptState.original, keptState.draft))
const revertedState = Model.discardedDraft(draftState.original)
assert.ok(!revertedState.dirty, "Revert restores the confirmed baseline")
assert.ok(Model.sameLayout(revertedState.original, revertedState.draft))
const cancelledState = Model.discardedDraft(draftState.original)
assert.ok(!cancelledState.dirty, "canceling an edit discards the draft")

assert.strictEqual(Model.barFontFamily(null, "Omarchy"), "Omarchy")
assert.strictEqual(Model.barFontFamily({ fontFamily: null }, "Omarchy"), "Omarchy")
assert.strictEqual(Model.barFontFamily({ fontFamily: "" }, "Omarchy"), "Omarchy")
assert.strictEqual(Model.barFontFamily({}, "Omarchy"), "Omarchy")
assert.strictEqual(Model.barFontFamily({ fontFamily: "Inter" }, "Omarchy"), "Inter")

console.log("ok")
